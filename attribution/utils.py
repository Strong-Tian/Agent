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
def identify_instrument_type(ticker):
    ticker = str(ticker).upper().strip()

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


# 3. 执行策略映射逻辑
def apply_strategy_mapping(df_daily, df_xtrade):
    # 从 xtrade 提取唯一的 账号-品种-类型 映射关系
    # 注意：同一个品种在不同账户可能属于不同策略，所以需要保留 m_strAccountID
    xtrade_map = df_xtrade[['ticker', 'm_strAccountID', 'xtrade_name', 'm_nPosition']].drop_duplicates()

    # 识别品种类型
    xtrade_map['inst_type'] = xtrade_map['ticker'].apply(identify_instrument_type)

    #
    account_order = ['881863026', '8369938', '80017230']
    xtrade_map['m_strAccountID'] = pd.Categorical(xtrade_map['m_strAccountID'], categories=account_order, ordered=True)
    xtrade_map = xtrade_map.sort_values('m_strAccountID')
    xtrade_map = xtrade_map.drop_duplicates(subset='ticker')

    # 将 xtrade 的信息合并到每日持仓表
    # 使用 left join，因为有些公募基金可能不在 xtrade 表中
    df_merged = pd.merge(df_daily, xtrade_map, on='ticker', how='left')
    # df_merged = adjust_market_value(df_merged)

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
    base_date = datetime(2026, 3, 3)
    hengyi_daily_holdings = product_db.select_table(f"SELECT * FROM hengyi_daily_holdings WHERE date = '{base_date.strftime('%Y-%m-%d')}'")
    hengyi_xtrade_daily_holdings = product_db.select_table(f"SELECT * FROM hengyi_xtrade_daily_holdings WHERE m_strTradeDate = '{base_date.strftime('%Y%m%d')}'")
    df_holdings_pre, df_xtrade_pre = preprocess_data(hengyi_daily_holdings, hengyi_xtrade_daily_holdings)
    df_final = apply_strategy_mapping(df_holdings_pre, df_xtrade_pre)

    # 查看映射结果
    print("策略分组统计：")
    print(df_final.groupby('strategy')['market_value'].sum())


def run_strategy_attribution(trade_dates, nominal_csv_path):
    """
    trade_dates: 交易日列表 (datetime.date 格式的 list，需按时间正序排列)
    nominal_csv_path: 名义本金的 CSV 文件路径
    """
    # 1. 加载名义本金数据
    df_notional = pd.read_csv(nominal_csv_path)
    df_notional['date'] = pd.to_datetime(df_notional['date'])
    df_notional.set_index('date', inplace=True)

    # 2. 获取基金的宏观净值数据，用于计算产品整体收益率
    # 将 date 转为 datetime.date 对象以便后续索引匹配
    fund_stats_df = product_db.select_table("SELECT * FROM hengyi_fund_stats ORDER BY date ASC")
    fund_stats_df['date'] = pd.to_datetime(fund_stats_df['date']).dt.date
    fund_stats_df.set_index('date', inplace=True)

    daily_returns_list = []
    target_strategies = ['期权平价套利策略', '期权多空策略', '资产配置策略', '私募组合']
    # 新增：定义我们需要画图的所有列 (包含产品整体)
    plot_columns = target_strategies + ['衡益1号(整体产品)']

    # 3. 循环计算 T 日策略盈亏 (从第二天开始)
    for i, trade_date in enumerate(trade_dates):
        try:
            # --- 步骤 A: 获取 T 日数据并进行策略映射 ---
            daily_t = product_db.select_table(
                f"SELECT * FROM hengyi_daily_holdings WHERE date = '{trade_date.strftime('%Y-%m-%d')}'")
            xtrade_t = product_db.select_table(
                f"SELECT * FROM hengyi_xtrade_daily_holdings WHERE m_strTradeDate = '{trade_date.strftime('%Y%m%d')}'")

            if daily_t.empty:
                continue

            df_holdings_t, df_xtrade_t = preprocess_data(daily_t, xtrade_t)
            mapped_t = apply_strategy_mapping(df_holdings_t, df_xtrade_t)

            # --- 步骤 B: 构建映射字典 ---
            strategy_map = {}
            if not mapped_t.empty:
                valid_t = mapped_t[mapped_t['strategy'] != '不计入策略']
                strategy_map.update(valid_t.drop_duplicates(subset=['ticker']).set_index('ticker')['strategy'].to_dict())

            # --- 步骤 C: 将 T 日 PnL 匹配到策略进行汇总 ---
            df_holdings_t['strategy'] = df_holdings_t['ticker'].map(strategy_map).fillna('其他/未分类')
            pnl_t = df_holdings_t.groupby('strategy')['daily_pnl'].sum()
            total_product_pnl = df_holdings_t['daily_pnl'].sum()

            # --- 步骤 D: 计算收益率 ---
            nominals_t = df_notional.loc[pd.Timestamp(trade_date)] if trade_date in df_notional.index.date else pd.Series(dtype=float)
            ret_dict = {'date': trade_date}

            # 1. 计算各子策略的收益率
            for strat in target_strategies:
                pnl_val = pnl_t.get(strat, 0.0)
                notional_val = nominals_t.get(strat, np.nan)

                if pd.notna(notional_val) and notional_val > 0:
                    ret_dict[strat] = pnl_val / notional_val
                else:
                    ret_dict[strat] = 0.0

            # 2. 【新增逻辑】计算产品整体收益率 = T日总PnL / T-1日基金净资产
            if i > 0:
                t_minus_1_date = trade_dates[i - 1]
                # 尝试获取 T-1 日的净资产
                if t_minus_1_date in fund_stats_df.index:
                    t_minus_1_net_asset = fund_stats_df.loc[t_minus_1_date, 'net_asset']
                    if pd.notna(t_minus_1_net_asset) and t_minus_1_net_asset > 0:
                        ret_dict['衡益1号(整体产品)'] = total_product_pnl / t_minus_1_net_asset
                    else:
                        ret_dict['衡益1号(整体产品)'] = 0.0
                else:
                    ret_dict['衡益1号(整体产品)'] = 0.0  # 找不到 T-1 净资产则记为 0
            else:
                ret_dict['衡益1号(整体产品)'] = 0.0  # 第一天无法计算基于 T-1 的收益，记为 0

            daily_returns_list.append(ret_dict)

        except Exception as e:
            print(f"Error on date {trade_date}: {str(e)}")

    # 4. 数据整理与绘图
    df_returns = pd.DataFrame(daily_returns_list).set_index('date')
    df_cumulative = (1 + df_returns).cumprod()

    # 绘图逻辑
    plt.rcParams['font.sans-serif'] = ['Arial Unicode MS']  # Mac 环境中文字体
    plt.rcParams['axes.unicode_minus'] = False

    plt.figure(figsize=(12, 6))
    for col in plot_columns:
        # 为产品整体曲线设置特殊的样式以示区分（例如加粗、黑色虚线）
        if col == '衡益1号(整体产品)':
            plt.plot(df_cumulative.index, df_cumulative[col], label=col, linewidth=3, color='black', linestyle='-.')
        else:
            plt.plot(df_cumulative.index, df_cumulative[col], label=col, linewidth=2, alpha=0.8)

    plt.title('衡益1号 - 子策略与整体产品累计净值')
    plt.xlabel('Date')
    plt.ylabel('Cumulative Return')
    plt.legend(loc='upper left')
    plt.grid(True, linestyle='--', alpha=0.6)
    plt.tight_layout()
    plt.show()

    return df_returns, df_cumulative


# --- 执行示例 ---
# 我们要跑有盈亏数据的每一天
business_days = product_db.select_table("SELECT date FROM hengyi_daily_holdings")["date"].unique()
business_days = [datetime.strptime(d, "%Y-%m-%d").date() for d in business_days]
returns, cum_returns = run_strategy_attribution(business_days, 'notional_principal.csv')
cum_returns.to_excel("cum_returns.xlsx")
print(cum_returns.tail())
