import numpy as np
import pandas as pd
import re
from core.database import product_db
from datetime import datetime, date
from matplotlib import pyplot as plt


# 1. 数据预处理与日期对齐
def preprocess_data(df_daily, df_xtrade):
    # 统一日期格式为 datetime
    df_daily['date'] = pd.to_datetime(df_daily['date'])
    df_daily['ticker'] = df_daily['ticker'].apply(lambda x: x.split(' ')[0])

    df_xtrade['date'] = pd.to_datetime(df_xtrade['m_strTradeDate'], format='%Y%m%d')
    # 统一代码列名，方便后续合并
    df_xtrade = df_xtrade.rename(columns={'m_strInstrumentID': 'ticker', 'm_strInstrumentName': 'xtrade_name'})
    df_xtrade['ticker'] = df_xtrade['ticker'].apply(lambda x: x.upper())

    return df_daily, df_xtrade


# 2. 衍生品类型识别逻辑 (识别期权 vs 期货)
def identify_instrument_type(ticker, name):
    ticker = str(ticker).upper().strip()
    name = str(name)

    # 1. 期权识别逻辑 (基于您提供的结构)
    # 结构：期货代码 + (C, P, -C-, -P-) + 几位数字
    # 示例匹配：RU2605C15000, cu2605-P-70000, IO2406-C-4500
    option_pattern = r'^[A-Z]{1,2}\d{3,4}(-?C-?|-?P-?)\d+$'
    if re.match(option_pattern, ticker):
        return 'Option'

    # 2. 期货识别逻辑 (1-2位字母 + 3-4位数字)
    # 示例匹配：CU2605, IF2406, M2509
    future_pattern = r'^[A-Z]{1,2}\d{3,4}$'
    if re.match(future_pattern, ticker):
        return 'Future'

    return 'Other'


def adjust_market_value(df):
    # 计算每个 ticker 的总持仓量 sum(m_nPosition)
    # 使用 transform('sum') 会返回一个与原 df 长度相同的 Series，方便直接相除
    ticker_total_pos = df.groupby('ticker')['m_nPosition'].transform('sum')

    # 计算每个 ticker 出现的次数（行数）
    ticker_count = df.groupby('ticker')['ticker'].transform('count')

    # 定义掩码：仅处理行数 > 1 的情况
    # 并且为了防止除以 0，确保总持仓量不为 0
    mask = (ticker_count > 1) & (ticker_total_pos != 0)

    # 修改 market_value：原始值 * (当前行持仓 / 该 ticker 总持仓)
    df.loc[mask, 'market_value'] = (
            df.loc[mask, 'market_value'] * df.loc[mask, 'm_nPosition'] /
            ticker_total_pos[mask]
    )

    return df


# 3. 执行策略映射逻辑
def apply_strategy_mapping(df_daily, df_xtrade):
    # 从 xtrade 提取唯一的 账号-品种-类型 映射关系
    # 注意：同一个品种在不同账户可能属于不同策略，所以需要保留 m_strAccountID
    xtrade_map = df_xtrade[['ticker', 'm_strAccountID', 'xtrade_name', 'm_nPosition']].drop_duplicates()

    # 识别品种类型
    xtrade_map['inst_type'] = xtrade_map.apply(
        lambda x: identify_instrument_type(x['ticker'], x['xtrade_name']), axis=1
    )

    # 将 xtrade 的信息合并到每日持仓表
    # 使用 left join，因为有些公募基金可能不在 xtrade 表中
    df_merged = pd.merge(df_daily, xtrade_map, on='ticker', how='outer')
    df_merged = adjust_market_value(df_merged)

    # 定义策略分配函数
    def get_strategy(row):
        asset_type = str(row['asset_type'])
        acc_id = str(row['m_strAccountID'])
        inst_type = row['inst_type']

        # 规则 1: 如果是私募基金则不属于任何策略
        if '私募基金' in asset_type:
            return '私募组合'

        # 规则 2 (针对账户 881863026)
        # 出现过错误交易，881863026 和 80017230 有同样的头寸，优先分配给 881863026 计算盈亏
        if acc_id == '881863026':
            if inst_type == 'Option':
                return '期权多空策略'
            if inst_type == 'Future':
                return '资产配置策略'

        # 规则 3: 账户 80017230 -> 期权平价套利策略
        if acc_id == '80017230':
            return '期权平价套利策略'

        # 规则 4: 剩余的公募基金
        if ('公募基金' in asset_type) or ('回购' in asset_type):
            return '资产配置策略'

        return '其他/未分类'

    # 设置基准收益率 (Benchmark)
    benchmark_map = {
        '期权平价套利策略': 0.04,  # 年化 4%
        '期权多空策略': 0.10,  # 年化 10%
        '资产配置策略': 0.0,  # 暂未指定，可按需补充
        '私募组合': 0.04
    }

    df_merged['strategy'] = df_merged.apply(get_strategy, axis=1)
    df_merged['strategy_benchmark_annual'] = df_merged['strategy'].map(benchmark_map)

    return df_merged


def test_apply_strategy_mapping():
    base_date = datetime(2026, 2, 27)
    hengyi_daily_holdings = product_db.select_table(f"SELECT * FROM hengyi_daily_holdings WHERE date = '{base_date.strftime('%Y-%m-%d')}'")
    hengyi_xtrade_daily_holdings = product_db.select_table(f"SELECT * FROM hengyi_xtrade_daily_holdings WHERE m_strTradeDate = '{base_date.strftime('%Y%m%d')}'")
    df_holdings_pre, df_xtrade_pre = preprocess_data(hengyi_daily_holdings, hengyi_xtrade_daily_holdings)
    df_final = apply_strategy_mapping(df_holdings_pre, df_xtrade_pre)

    # 查看映射结果
    print("策略分组统计：")
    print(df_final.groupby('strategy')['market_value'].sum())


def run_strategy_attribution(trade_dates, nominal_csv_path):
    """
    trade_dates: 交易日列表 (datetime 格式的 list，需按时间正序排列)
    nominal_csv_path: 名义本金的 CSV 文件路径
    """
    # 1. 加载名义本金数据
    df_notional = pd.read_csv(nominal_csv_path)
    df_notional['date'] = pd.to_datetime(df_notional['date'])
    df_notional.set_index('date', inplace=True)

    daily_returns_list = []

    # 2. 初始化第一天 (T0) 的映射状态，为循环做准备
    t0 = trade_dates[0]
    daily_t0 = product_db.select_table(f"SELECT * FROM hengyi_daily_holdings WHERE date = '{t0.strftime('%Y-%m-%d')}'")
    xtrade_t0 = product_db.select_table(
        f"SELECT * FROM hengyi_xtrade_daily_holdings WHERE m_strTradeDate = '{t0.strftime('%Y%m%d')}'")

    if not daily_t0.empty:
        df_holdings_t0, df_xtrade_t0 = preprocess_data(daily_t0, xtrade_t0)
        mapped_prev = apply_strategy_mapping(df_holdings_t0, df_xtrade_t0)
    else:
        mapped_prev = pd.DataFrame()

    target_strategies = ['期权平价套利策略', '期权多空策略', '资产配置策略', '私募组合']

    # 3. 循环计算 T 日策略盈亏 (从第二天开始)
    for i in range(1, len(trade_dates)):
        try:
            t = trade_dates[i]

            # --- 步骤 A: 获取 T 日数据并进行策略映射 ---
            daily_t = product_db.select_table(
                f"SELECT * FROM hengyi_daily_holdings WHERE date = '{t.strftime('%Y-%m-%d')}'")
            xtrade_t = product_db.select_table(
                f"SELECT * FROM hengyi_xtrade_daily_holdings WHERE m_strTradeDate = '{t.strftime('%Y%m%d')}'")

            if daily_t.empty:
                mapped_prev = pd.DataFrame()  # 没数据则清空缓存状态
                continue

            df_holdings_t, df_xtrade_t = preprocess_data(daily_t, xtrade_t)
            mapped_t = apply_strategy_mapping(df_holdings_t, df_xtrade_t)

            # --- 步骤 B: 构建 T-1 与 T 日的联合映射字典 ---
            strategy_map = {}

            # 1) 先用 T-1 兜底：解决 T 日平仓，导致 xtrade_t 查不到品种策略的问题
            if not mapped_prev.empty:
                valid_prev = mapped_prev[mapped_prev['strategy'] != '不计入策略']
                strategy_map.update(valid_prev.drop_duplicates(subset=['ticker']).set_index('ticker')['strategy'].to_dict())

            # 2) 再用 T 日覆盖/新增：解决 T 日新开仓的品种问题
            if not mapped_t.empty:
                valid_t = mapped_t[mapped_t['strategy'] != '不计入策略']
                strategy_map.update(valid_t.drop_duplicates(subset=['ticker']).set_index('ticker')['strategy'].to_dict())

            # --- 步骤 C: 将 T 日 PnL 匹配到策略进行汇总 ---
            # 拿原始的 df_holdings_t (去除了空格的 ticker)，用联合字典匹配策略
            df_holdings_t['strategy'] = df_holdings_t['ticker'].map(strategy_map).fillna('其他/未分类')
            pnl_t = df_holdings_t.groupby('strategy')['daily_pnl'].sum()

            # --- 步骤 D: 计算收益率 ---
            nominals_t = df_notional.loc[pd.Timestamp(t)] if t in df_notional.index.date else pd.Series(dtype=float)
            ret_dict = {'date': t}

            for strat in target_strategies:
                pnl_val = pnl_t.get(strat, 0.0)
                notional_val = nominals_t.get(strat, np.nan)

                if pd.notna(notional_val) and notional_val > 0:
                    ret_dict[strat] = pnl_val / notional_val
                else:
                    ret_dict[strat] = 0.0

            daily_returns_list.append(ret_dict)

            # --- 步骤 E: 缓存 T 日映射，供下一个循环作为 T-1 使用 ---
            mapped_prev = mapped_t

        except Exception as e:
            print(t)
            print(str(e))

    # 4. 数据整理与绘图
    df_returns = pd.DataFrame(daily_returns_list).set_index('date')
    df_cumulative = (1 + df_returns).cumprod()

    # 绘图逻辑
    plt.rcParams['font.sans-serif'] = ['Arial Unicode MS']  # Mac 环境中文字体
    plt.rcParams['axes.unicode_minus'] = False

    plt.figure(figsize=(12, 6))
    for col in target_strategies:
        plt.plot(df_cumulative.index, df_cumulative[col], label=col, linewidth=2)

    plt.title('衡益1号 - 子策略累计净值')
    plt.xlabel('Date')
    plt.ylabel('Cumulative Return')
    plt.legend(loc='upper left')
    plt.grid(True, linestyle='--', alpha=0.6)
    plt.tight_layout()
    plt.show()

    return df_returns, df_cumulative


# --- 执行示例 ---
# 假设我们要跑 2026年2月 的每一天
business_days = product_db.select_table("SELECT date FROM hengyi_daily_holdings")["date"].unique()
business_days = [datetime.strptime(d, "%Y-%m-%d").date() for d in business_days]
returns, cum_returns = run_strategy_attribution(business_days, 'notional_principal.csv')
print(cum_returns.tail())