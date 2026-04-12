import sys
import os

# 添加项目根目录到Python路径
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import numpy as np
import pandas as pd
import re
from core.database import product_db
from datetime import datetime, date
from matplotlib import pyplot as plt
import platform
from benchmark import Benchmark
from core.database import product_db
from copy import deepcopy
os_name = platform.system()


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


def get_contract_code(ticker):
    """
    输入：期货 or 期权 ticker
    输出：合约品种代码（1-2位大写字母）
    例如：
    CU2605       → CU
    RU2605C15000 → RU
    cu2605-P-70000 → CU
    """
    ticker = str(ticker).upper().strip()

    # 匹配开头 1-2 位字母（期货/期权通用）
    match = re.match(r'^([A-Z]{1,2})', ticker)
    if match:
        return match.group(1)

    return 'UNKNOWN'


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

    df_merged['strategy'] = df_merged.apply(get_strategy, axis=1)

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


def run_strategy_attribution_with_brinson(trade_dates, nominal_excel_path, benchmark):
    """
    实现绝对业绩拆分和Brinson归因的一体化计算功能，提升效率（少读几次数据库）
    
    参数：
    - trade_dates: 交易日列表
    - nominal_excel_path: 名义本金Excel文件路径
    - benchmark: Benchmark对象，包含基准权重信息
    
    返回：
    - df_returns: 每日收益率
    - df_cumulative: 累计收益率
    - attribution_results: 每日Brinson归因结果列表
    """
    # 1. 加载名义本金数据
    df_notional = pd.read_excel(nominal_excel_path)
    df_notional['date'] = pd.to_datetime(df_notional['date'])
    df_notional.set_index('date', inplace=True)

    # 2. 获取基金的宏观净值数据，用于计算产品整体收益率
    # 将 date 转为 datetime.date 对象以便后续索引匹配
    fund_stats_df = product_db.select_table("SELECT * FROM hengyi_fund_stats ORDER BY date ASC")
    fund_stats_df['date'] = pd.to_datetime(fund_stats_df['date']).dt.date
    fund_stats_df.set_index('date', inplace=True)

    daily_returns_list = []
    target_strategies = ['期权平价套利策略', '期权多空策略', '资产配置策略', '私募组合']
    strategy_sd_dict = {
        strategy: pd.Timestamp(benchmark_map[strategy].start_date).date()
        for strategy in target_strategies
    }
    attribution_results = []
    strategy_records = []
    df_holdings_t_minus_1 = None

    daily_holding_dfs = []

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
            daily_holding_dfs.append(df_holdings_t)

            pnl_t = df_holdings_t.groupby('strategy')['daily_pnl'].sum()
            total_product_pnl = df_holdings_t['daily_pnl'].sum()

            # --- 步骤 D: 计算收益率 ---
            nominals_t = df_notional.loc[df_notional.index[df_notional.index <= pd.Timestamp(trade_date)].max()]
            ret_dict = {'date': trade_date}

            t_nav = fund_stats_df.loc[trade_date, 'nav']
            net_asset = fund_stats_df.loc[trade_date, 'net_asset']

            # 1. 计算各子策略的收益率
            for strat in target_strategies:
                if strategy_sd_dict[strat] <= trade_date:
                    pnl_val = pnl_t.get(strat, 0.0)
                    notional_val = nominals_t.get(strat, np.nan) if strat != "资产配置策略" else net_asset

                    if pd.notna(notional_val) and notional_val > 0:
                        ret_dict[strat] = pnl_val / notional_val
                    else:
                        ret_dict[strat] = 0.0

                    record = {
                        'date': trade_date,
                        'strategy_name': strat,
                        'strategy_notional': notional_val,
                        'pnl': pnl_val,
                        'daily_return': pnl_val / notional_val
                    }
                    strategy_records.append(record)

            # 2. 【新增逻辑】计算产品整体收益率 = T日总PnL / T-1日基金净资产
            if i > 0:
                t_minus_1_date = trade_dates[i - 1]
                # 尝试获取 T-1 日的净资产
                t_minus_1_nav = fund_stats_df.loc[t_minus_1_date, 'nav']
                product_daily_return = t_nav / t_minus_1_nav - 1.0
            else:
                product_daily_return = 0.0
                        
            ret_dict['衡益1号'] = product_daily_return
            record = {
                'date': trade_date,
                'strategy_name': "衡益1号",
                'strategy_notional': net_asset,
                'pnl': total_product_pnl,
                'daily_return': product_daily_return
            }
            strategy_records.append(record)

            daily_returns_list.append(ret_dict)

            # --- 步骤 E: 计算Brinson归因 ---
            try:
                attribution_result = brinson_attribution(
                    deepcopy(df_holdings_t),
                    deepcopy(df_holdings_t_minus_1),
                    benchmark)
            except Exception as e:
                print(str(e))
                raise RuntimeError(e)
            attribution_results.append(attribution_result)

            df_holdings_t_minus_1 = df_holdings_t

        except Exception as e:
            print(f"Error on date {trade_date}: {str(e)}")

    brinson_attribution_df = pd.DataFrame(attribution_results)
    brinson_attribution_df.to_excel("brinson_attribution_df.xlsx")

    # 4. 数据整理
    df_returns = pd.DataFrame(daily_returns_list).set_index('date')
    df_cumulative = (1 + df_returns).cumprod()
    df_cumulative.index = pd.DatetimeIndex(df_cumulative.index)

    strategy_navs_df = pd.DataFrame.from_records(strategy_records)
    # a = strategy_navs_df.pivot(index="date", columns="strategy_name", values="pnl")
    # strategy_navs_df.to_excel("strategy_navs_df.xlsx")
    strategy_navs_df["nav"] = strategy_navs_df.groupby('strategy_name')['daily_return'].transform(lambda x: (1 + x).cumprod())
    # b = strategy_navs_df.pivot(index="date", columns="strategy_name", values="nav")
    product_db.upsert_to_sqlite(df=strategy_navs_df, table_name="hengyi_strategy_navs", mode="replace")
    
    # # 5. 保存策略每日净值到数据库
    # try:
    #     # 重置索引以包含日期列
    #     df_cumulative_reset = df_cumulative.reset_index()
    #     df_cumulative_reset['date'] = df_cumulative_reset['date'].dt.strftime('%Y%m%d')
    #     cols = ['date'] + target_strategies
    #
    #     # 直接使用upsert_to_sqlite，它会自动创建表（如果不存在）
    #     product_db.upsert_to_sqlite(df_cumulative_reset[cols], 'hengyi_strategy_navs', mode='replace')
    #     print(f"✅ 策略每日净值已成功保存到数据库表 hengyi_strategy_navs")
    # except Exception as e:
    #     print(f"❌ 保存策略每日净值到数据库失败: {e}")

    # 绘图逻辑

    if os_name == 'Windows':
        # 设置中文字体（Windows 常用黑体 SimHei 或微软雅黑 Microsoft YaHei）
        plt.rcParams['font.sans-serif'] = ['SimHei']  # 或者 ['Microsoft YaHei']
    elif os_name == 'Darwin':
        # Mac 环境中文字体
        plt.rcParams['font.sans-serif'] = ['Arial Unicode MS']

    plt.rcParams['axes.unicode_minus'] = False

    # 计算基准的累计收益率
    df_benchmark = pd.DataFrame(index=df_cumulative.index)
    for strategy, benchmark in benchmark_map.items():
        # 截取与策略相同的日期范围
        common_dates = df_cumulative.index.intersection(benchmark.bmk_values.index)
        benchmark_values = benchmark.bmk_values.loc[common_dates]
        df_benchmark.loc[common_dates, strategy + ' (基准)'] = benchmark_values

    # 为每个策略创建单独的图表
    for strategy in target_strategies:
        plt.figure(figsize=(12, 6))

        # 绘制策略累计净值
        plt.plot(df_cumulative.index, df_cumulative[strategy], label=strategy, linewidth=2, color='blue')

        # 绘制基准累计净值
        benchmark_col = strategy + ' (基准)'
        if benchmark_col in df_benchmark.columns:
            # 仅绘制有基准值的部分
            benchmark_values = df_benchmark[benchmark_col].dropna()
            plt.plot(benchmark_values.index, benchmark_values, label=benchmark_col, linewidth=2, color='red',
                     linestyle='--')

        title = f'衡益1号 - {strategy} 累计净值与基准比较'
        plt.title(title)
        plt.xlabel('Date')
        plt.ylabel('Cumulative Return')
        plt.legend(loc='upper left')
        plt.grid(True, linestyle='--', alpha=0.6)
        plt.tight_layout()
        plt.savefig(f"{title}.png", dpi=300, bbox_inches='tight')
        plt.close()

    # 创建整体产品的图表
    plt.figure(figsize=(12, 6))
    plt.plot(df_cumulative.index, df_cumulative['衡益1号'], label='衡益1号', linewidth=3,
             color='black', linestyle='-.')

    # 绘制整体产品的基准
    benchmark_col = '衡益1号 (基准)'
    if benchmark_col in df_benchmark.columns:
        # 仅绘制有基准值的部分
        benchmark_values = df_benchmark[benchmark_col].dropna()
        plt.plot(benchmark_values.index, benchmark_values, label=benchmark_col, linewidth=2, color='red',
                 linestyle='--')

    plt.title('衡益1号 - 整体产品 累计净值与基准比较')
    plt.xlabel('Date')
    plt.ylabel('Cumulative Return')
    plt.legend(loc='upper left')
    plt.grid(True, linestyle='--', alpha=0.6)
    plt.tight_layout()
    plt.savefig(f"衡益1号 - 整体产品 累计净值与基准比较.png")
    # plt.show()

    #################
    # 资产配置策略月度收益贡献计算和作图
    #################
    all_holding_df = pd.concat(daily_holding_dfs, axis=0, ignore_index=True)

    plot_monthly_asset_contribution(all_holding_df, "资产配置策略", compress=False)
    plot_monthly_asset_contribution(all_holding_df, "期权平价套利策略", compress=True)
    plot_monthly_asset_contribution(all_holding_df, "期权多空策略", compress=True)
    plot_monthly_asset_contribution(all_holding_df, "私募组合", compress=False)

    return df_returns, df_cumulative, brinson_attribution_df


def brinson_attribution(df_holdings_t, df_holdings_t_minus_1, benchmark):
    """
    实现每日Brinson归因计算功能
    
    参数：
    - df_holdings_t: 每日持仓数据
    - benchmark: Benchmark对象，包含基准收益率信息
    
    返回：
    - attribution_result: Brinson归因结果
    """
    
    # 仅对资产配置策略部分进行Brinson归因，非线性部分会严重干扰归因分项
    # df_holdings_t = df_holdings_t.loc[df_holdings_t["strategy"] == "资产配置策略"]
    df_holdings_t.loc[df_holdings_t["strategy"] != "资产配置策略", "asset_class"] = "其他"

    current_ts = pd.Timestamp(df_holdings_t['date'].iloc[0])

    # 基准组合收益率
    Rb = benchmark.bmk_returns.loc[current_ts]

    # 组合实际收益率
    total_daily_pnl = df_holdings_t['daily_pnl'].sum()
    net_asset = df_holdings_t['net_asset'].iloc[0]
    if df_holdings_t_minus_1 is None:
        previous_net_asset = net_asset # 近似
    else:
        previous_net_asset = df_holdings_t_minus_1['net_asset'].iloc[0]
    Rp = total_daily_pnl / previous_net_asset

    # 基准-大类资产权重
    wb = benchmark.bmk_weights.loc[current_ts].to_dict()
    if '其他' not in wb.keys():
        wb['其他'] = 0.0

    port_class_daily_pnl = df_holdings_t.groupby('asset_class')['daily_pnl'].sum()
    # 组合-大类资产权重
    if df_holdings_t_minus_1 is None:
        port_class_market_value = df_holdings_t.groupby('asset_class')['market_value'].sum()
    else:
        df_holdings_t_minus_1.loc[df_holdings_t_minus_1["strategy"] != "资产配置策略", "asset_class"] = "其他"
        port_class_market_value_t = df_holdings_t.groupby('asset_class')['market_value'].sum()
        port_class_market_value_t_minus_1 = df_holdings_t_minus_1.groupby('asset_class')['market_value'].sum()
        port_class_market_value = 0.5 * port_class_market_value_t.add(port_class_market_value_t_minus_1, fill_value=0.0)
    port_class_market_value = port_class_market_value.loc[port_class_daily_pnl.index]

    wp = port_class_market_value / previous_net_asset
    if "其他" in wp.index:
        wp["其他"] = wp["其他"] + (1.0 - sum(wp.values))
    else:
        wp["其他"] = 1.0 - sum(wp.values)

    # 基准-大类资产收益率
    s_rb = benchmark.daily_return_df.loc[current_ts]

    # 组合-大类资产收益率
    s_rp = port_class_daily_pnl / port_class_market_value
    
    # # 补充缺失的类别，设置为零
    required_classes = ['权益', '债券', '商品', '其他']
    
    # 计算各类别的配置、选择、交互效应
    class_effects = {}
    for asset_class in required_classes:
        wb_i = wb.get(asset_class, 0.0)
        wp_i = wp.get(asset_class, 0.0)
        rb_i = s_rb.get(asset_class, 0.0)
        rp_i = s_rp.get(asset_class, 0.0)
        
        allocation = wp_i * (rb_i - Rb) # (wp_i - wb_i) * (rb_i - Rb)
        selection = wb_i * (rp_i - rb_i)
        interaction = (wp_i - wb_i) * (rp_i - rb_i)
        
        class_effects[asset_class] = {
            'allocation': allocation,
            'selection': selection,
            'interaction': interaction,
            'total': allocation + selection + interaction
        }
    
    # 计算总配置、选择、交互效应
    total_allocation = sum(effect['allocation'] for effect in class_effects.values())
    total_selection = sum(effect['selection'] for effect in class_effects.values())
    total_interaction = sum(effect['interaction'] for effect in class_effects.values())
    
    # 3. 结果输出
    # 构建扁平化的Series，便于后续拼接成DataFrame
    data = {
        'date': df_holdings_t['date'].iloc[0],
        # 基准权重
        'benchmark_weight_权益': wb.get('权益', 0.0),
        'benchmark_weight_债券': wb.get('债券', 0.0),
        'benchmark_weight_商品': wb.get('商品', 0.0),
        'benchmark_weight_其他': wb.get('其他', 0.0),
        # 组合权重
        'portfolio_weight_权益': wp.get('权益', 0.0),
        'portfolio_weight_债券': wp.get('债券', 0.0),
        'portfolio_weight_商品': wp.get('商品', 0.0),
        'portfolio_weight_其他': wp.get('其他', 0.0),
        # 大类资产收益率
        'asset_class_return_权益': s_rb.get('权益', 0.0),
        'asset_class_return_债券': s_rb.get('债券', 0.0),
        'asset_class_return_商品': s_rb.get('商品', 0.0),
        'asset_class_return_其他': s_rb.get('其他', 0.0),
        # 总收益率
        'benchmark_return': Rb,
        'portfolio_return': Rp,
        # 各类别效应
        'allocation_effect_权益': class_effects['权益']['allocation'],
        'selection_effect_权益': class_effects['权益']['selection'],
        'interaction_effect_权益': class_effects['权益']['interaction'],
        'total_effect_权益': class_effects['权益']['total'],
        'allocation_effect_债券': class_effects['债券']['allocation'],
        'selection_effect_债券': class_effects['债券']['selection'],
        'interaction_effect_债券': class_effects['债券']['interaction'],
        'total_effect_债券': class_effects['债券']['total'],
        'allocation_effect_商品': class_effects['商品']['allocation'],
        'selection_effect_商品': class_effects['商品']['selection'],
        'interaction_effect_商品': class_effects['商品']['interaction'],
        'total_effect_商品': class_effects['商品']['total'],
        'allocation_effect_其他': class_effects['其他']['allocation'],
        'selection_effect_其他': class_effects['其他']['selection'],
        'interaction_effect_其他': class_effects['其他']['interaction'],
        'total_effect_其他': class_effects['其他']['total'],
        # 总效应
        'total_allocation_effect': total_allocation,
        'total_selection_effect': total_selection,
        'total_interaction_effect': total_interaction,
        'total_effect': total_allocation + total_selection + total_interaction
    }
    
    attribution_result = pd.Series(data, name=df_holdings_t['date'].iloc[0])
    
    return attribution_result


def get_final_brinson_result(df):

    # 日期清洗
    df["date"] = pd.to_datetime(df["date"])
    df = df.sort_values("date").reset_index(drop=True)
    df["month"] = df["date"].dt.to_period("M")

    # ==============================================
    # 2. 定义资产类别（和你字段一致）
    # ==============================================
    ASSETS = ["权益", "债券", "商品", "其他"]

    # ==============================================
    # 3. 按月计算：月度收益（几何 cumprod）
    # ==============================================
    monthly_return = df.groupby("month").apply(
        lambda x: pd.Series({
            "组合月度收益": (1 + x["portfolio_return"]).prod() - 1,
            "基准月度收益": (1 + x["benchmark_return"]).prod() - 1,
        })
    ).reset_index()

    # ==============================================
    # 4. 按月计算：各类别效应（算术加总，你的要求）
    # ==============================================
    effect_cols = []
    for a in ASSETS:
        effect_cols.append(f"allocation_effect_{a}")
        effect_cols.append(f"selection_effect_{a}")
        effect_cols.append(f"interaction_effect_{a}")
        effect_cols.append(f"total_effect_{a}")

    # 总效应三列
    effect_cols += ["total_allocation_effect",
                    "total_selection_effect",
                    "total_interaction_effect",
                    "total_effect"]

    # 按月求和
    monthly_effect = df.groupby("month")[effect_cols].apply(lambda x: (1 + x).prod() - 1).reset_index()

    # ==============================================
    # 5. 合并收益 + 效应 → 最终月度表
    # ==============================================
    monthly = pd.merge(monthly_return, monthly_effect, on="month", how="left")

    # 计算实际超额
    monthly["实际超额收益"] = monthly["组合月度收益"] - monthly["基准月度收益"]

    # ==============================================
    # 6. 整理成你要的展示格式（非常干净）
    # ==============================================
    # 重命名成中文，方便直接用
    rename_map = {}
    for a in ASSETS:
        rename_map[f"allocation_effect_{a}"] = f"{a}_配置效应"
        rename_map[f"selection_effect_{a}"] = f"{a}_选股效应"
        rename_map[f"interaction_effect_{a}"] = f"{a}_交互效应"
        rename_map[f"total_effect_{a}"] = f"{a}_总效应"

    rename_map.update({
        "total_allocation_effect": "合计_配置效应",
        "total_selection_effect": "合计_选股效应",
        "total_interaction_effect": "合计_交互效应",
        "total_effect": "合计_总效应",
    })

    monthly = monthly.rename(columns=rename_map)

    # 最终列顺序（你要的结构）
    final_cols = ["month", "组合月度收益", "基准月度收益", "实际超额收益"]
    for a in ASSETS:
        final_cols.append(f"{a}_配置效应")
        final_cols.append(f"{a}_选股效应")
        final_cols.append(f"{a}_交互效应")
        final_cols.append(f"{a}_总效应")
    final_cols += ["合计_配置效应", "合计_选股效应", "合计_交互效应", "合计_总效应"]

    monthly = monthly[final_cols]

    # 转成可读性强的百分比
    # percent_cols = [c for c in monthly.columns if "收益" in c or "效应" in c]
    # for c in percent_cols:
    #     monthly[c] = monthly[c].apply(lambda x: f"{x:.2%}")

    # ==============================================
    # 7. 输出 Excel（直接可用）
    # ==============================================
    monthly.to_excel("月度Brinson归因结果.xlsx", index=False)

    print("✅ 计算完成！输出文件：月度Brinson归因结果.xlsx")
    return monthly


def plot_monthly_asset_contribution(all_strategy_holdings_df, strategy_name: str, compress: bool = False):
    """
    按月汇总各个标的的收益贡献，并为每个月单独画柱状图保存至图片文件
    收益从高到低排序后画图
    """

    # 转换日期格式
    strategy_df = all_strategy_holdings_df.loc[all_strategy_holdings_df["strategy"] == strategy_name]
    strategy_df['date'] = pd.to_datetime(strategy_df['date'])

    # 按月汇总收益贡献
    strategy_df['month'] = strategy_df['date'].dt.to_period('M')

    def get_ticker_name_map():
        df = strategy_df[['name', 'ticker']].copy()
        df = df.dropna(subset=['name', 'ticker']).drop_duplicates()
        return dict(zip(df['ticker'], df['name']))

    strategy_df['name'] = strategy_df['name'].fillna(strategy_df['ticker'].map(get_ticker_name_map()))
    if compress:
        strategy_df['name'] = strategy_df['ticker'].apply(get_contract_code)

    monthly_contribution = strategy_df.groupby(['month', 'name'])['daily_pnl'].sum().unstack()

    # 为每个月单独生成图表
    for month in monthly_contribution.index:
        # 获取当月数据
        month_data = monthly_contribution.loc[month].dropna()

        # 从高到低排序
        month_data = month_data.sort_values(ascending=False)

        # 绘制柱状图
        fig, ax = plt.subplots(figsize=(12, 6))
        month_data.plot(kind='bar', ax=ax, colormap='viridis')

        # 设置图表属性
        ax.set_title(f'{strategy_name} - {month} 标的收益贡献', fontsize=16, fontweight='bold')
        ax.set_xlabel('标的代码', fontsize=12)
        ax.set_ylabel('收益贡献 (元)', fontsize=12)
        ax.grid(True, linestyle='--', alpha=0.6)

        # 旋转x轴标签
        plt.xticks(rotation=45, ha='right')

        # 调整布局
        plt.tight_layout()

        # 保存图片
        filename = f"{strategy_name}_{month}_标的收益贡献.png"
        plt.savefig(filename, dpi=300, bbox_inches='tight')
        plt.close()

        print(f"✅ 月度标的收益贡献图已保存：{filename}")

    return monthly_contribution


# plot_monthly_asset_contribution()

# --- 执行示例 ---
# 我们要跑有盈亏数据的每一天
business_days = product_db.select_table("SELECT date FROM hengyi_daily_holdings")["date"].unique()
print(f" 最后交易日为 {business_days[-1]} ")
business_days = [datetime.strptime(d, "%Y-%m-%d").date() for d in business_days]
last_business_day_str = business_days[-1].strftime("%Y-%m-%d")

# 计算基准收益率
benchmark_map: dict[str, Benchmark] = {
    '期权平价套利策略': Benchmark(fixed_rate=0.04, start_date='2026-02-01', end_date=last_business_day_str),  # 年化 4%
    '期权多空策略': Benchmark(fixed_rate=0.10, start_date='2025-12-31', end_date=last_business_day_str),  # 年化 10%
    '资产配置策略': Benchmark(
        assets=['CBA00101.CB', '000300.SH', '100001.CCI'],
        target_weights={'债券': 0.80, '权益': 0.12, '商品': 0.08},
        start_date='2025-10-31',
        end_date=last_business_day_str,
        freq='M',
        rename_map={'CBA00101.CB': '债券', '000300.SH': '权益', '100001.CCI': '商品'}
    ),  # 浮动基准  # 暂未指定，可按需补充
    '私募组合': Benchmark(fixed_rate=0.04, start_date='2025-10-31', end_date=last_business_day_str),  # 年化 4%

    '衡益1号': Benchmark(
        assets=['CBA00101.CB', '000300.SH', '100001.CCI'],
        target_weights={'债券': 0.80, '权益': 0.12, '商品': 0.08},
        start_date='2025-10-31',
        end_date=last_business_day_str,
        freq='M',
        rename_map={'CBA00101.CB': '债券', '000300.SH': '权益', '100001.CCI': '商品'}
    )  # 浮动基准
}

# Clear existing data to avoid duplicates
product_db.execute("DELETE FROM hengyi_benchmark_navs")

# Process each benchmark
processed_count = 0
for benchmark_name, benchmark in benchmark_map.items():
    if hasattr(benchmark, 'bmk_values'):
        # Get NAV values
        nav_series = benchmark.bmk_values
        # Calculate daily returns
        daily_returns = nav_series.pct_change(1)
        
        # Prepare data for SQL insertion
        for d, nav in nav_series.items():
            date_str = d.strftime('%Y-%m-%d')
            daily_return = daily_returns.get(d, None)
            
            # Use parameterized query to prevent SQL injection
            product_db.execute(
                "INSERT OR REPLACE INTO hengyi_benchmark_navs (date, strategy_name, nav, daily_return) VALUES (?, ?, ?, ?)",
                (date_str, benchmark_name, nav, daily_return)
            )
        
        processed_count += 1
        print(f"✅ Processed NAV data for benchmark: {benchmark_name}")
    else:
        print(f"⚠️ Warning: Benchmark '{benchmark_name}' does not have 'bmk_values' (nav) property")

# Verify all benchmark entries are processed
print(f"\n--- Successfully processed {processed_count} benchmarks into hengyi_benchmark_navs SQL table ---")

returns, cum_returns, brinson_df = run_strategy_attribution_with_brinson(
    business_days,
    os.path.join(os.path.dirname(__file__), 'notional_principal.xlsx'),
    benchmark=benchmark_map['衡益1号'])

# cum_returns.to_excel("cum_returns.xlsx")
print(cum_returns.tail())

product_benchmark = benchmark_map['衡益1号'].bmk_values
product_realized_vol = product_benchmark.pct_change(1).std() * np.sqrt(243)
print(f"--- 组合实现波动率 = {product_realized_vol} ---")

monthly_brinson_df = get_final_brinson_result(brinson_df)
print(monthly_brinson_df)
