from ifind_html import *
from benchmark import *
from database import *


def calculate_absolute_attribution(product_name: str, start_date: str, end_date: str):
    # 1. 加载数据
    product_db = product_database_map[product_name]
    holdings_df = product_db.select_table(f"select * from daily_holdings where date >= '{start_date}' and date <= '{end_date}' order by date")
    stats_df = product_db.select_table(f"SELECT * FROM fund_stats WHERE date < '{start_date}' order by date ")

    # 清洗时间格式，对齐日期格式为 YYYY-MM-DD
    holdings_df['date'] = pd.to_datetime(holdings_df['date']).dt.date
    stats_df['date'] = pd.to_datetime(stats_df['date']).dt.date

    # 2. 获取期初资产规模 (Beginning of Month AUM)
    # 取该月第一天之前的最近一天作为期初规模（通常是上月末的规模）
    base_date = stats_df.iloc[-1]['date']
    base_date_asset = stats_df.iloc[-1]['net_asset']

    print(f"期初日期参考: {base_date}, 期初净资产规模: {base_date_asset:,.2f}")

    # 3. 大类资产维度的归因 (Level 1)
    class_pnl = holdings_df.groupby('asset_class')['daily_pnl'].sum().reset_index()
    total = class_pnl.sum(axis=0)
    total["asset_class"] = "总和"
    class_pnl = pd.concat([class_pnl, total.to_frame().T], axis=0, ignore_index=True)
    class_pnl['contribution'] = class_pnl['daily_pnl'] / base_date_asset
    # 格式化输出为百分比
    class_pnl['contribution_pct'] = (class_pnl['contribution'] * 100).map("{:.2f}%".format)
    class_pnl = class_pnl.sort_values('contribution', ascending=False)

    # 4. 个券/个股维度的归因 (Level 2)
    asset_pnl = holdings_df.groupby(['ticker', 'name', 'asset_class'])['daily_pnl'].sum().reset_index()
    asset_pnl['contribution'] = asset_pnl['daily_pnl'] / base_date_asset
    asset_pnl['contribution_pct'] = (asset_pnl['contribution'] * 100).map("{:.2f}%".format)
    asset_pnl = asset_pnl.sort_values('contribution', ascending=False)

    print("\n=== 大类资产绝对归因 ===")
    print(class_pnl[['asset_class', 'daily_pnl', 'contribution_pct']].to_string(index=False))

    print("\n=== 表现最好的前5个标的 ===")
    print(asset_pnl[['name', 'asset_class', 'daily_pnl', 'contribution_pct']].head(5).to_string(index=False))

    print("\n=== 表现最差的前5个标的 ===")
    print(asset_pnl[['name', 'asset_class', 'daily_pnl', 'contribution_pct']].tail(5).to_string(index=False))


def test_calculate_absolute_attribution():
    calculate_absolute_attribution(
        product_name = "hengyi",
        start_date = "2026-02-01",
        end_date = "2026-02-28"
    )


def calculate_multi_period_brinson(product_name: str, start_date: str, end_date: str, benchmark: Benchmark):
    """
    计算基于多期连乘（Carino平滑法）的逐日 Brinson 业绩归因

    :param product_name: 产品名，如hengyi
    :param start_date: brinson归因开始日
    :param end_date: brinson归因结束日
    :param benchmark: 业绩基准 Benchmark 实例
    """

    # 1. 加载数据
    product_db = product_database_map[product_name]
    holdings_df = product_db.select_table(f"select * from daily_holdings where date >= '{start_date}' and date <= '{end_date}' order by date")
    stats_df = product_db.select_table(f"SELECT * FROM fund_stats WHERE date >= '{start_date}' and date <= '{end_date}' order by date ")

    # 清洗时间格式，对齐日期格式为 YYYY-MM-DD
    holdings_df['date'] = pd.to_datetime(holdings_df['date']).dt.date
    stats_df['date'] = pd.to_datetime(stats_df['date']).dt.date  # 修正：确保 stats_df 日期也对齐

    # 算每天大类资产的市值和盈亏
    class_daily = holdings_df.groupby(['date', 'asset_class']).agg(
        class_mv=('market_value', 'sum'),
        class_pnl=('daily_pnl', 'sum')
    ).reset_index()

    class_daily = class_daily.merge(stats_df, on='date')

    # 组合的实际权重 = 当日大类市值 / 当日产品总净资产 (完美解决衍生品杠杆导致总市值失真的问题)
    class_daily['W_p'] = class_daily['class_mv'] / class_daily['net_asset']

    # 组合的实际收益率 R_p = 盈亏 / (期末市值 - 盈亏)  (近似为期初市值)
    # 修正：增加分母极小值保护。期货等衍生品市值可能为0或极小，避免除以0导致无穷大报错
    class_daily['R_p'] = class_daily.apply(
        lambda row: row['class_pnl'] / (row['class_mv'] - row['class_pnl'])
        if abs(row['class_mv'] - row['class_pnl']) > 1e-8 else 0.0, axis=1
    )

    # 宽表化：让日期为索引，列为不同的大类资产
    W_p_df = class_daily.pivot(index='date', columns='asset_class', values='W_p').fillna(0)
    R_p_df = class_daily.pivot(index='date', columns='asset_class', values='R_p').fillna(0)

    # ==========================
    # 2. 对齐基准与组合数据
    # ==========================
    # 修正：从传入的 benchmark 对象中提取每日基准收益率和目标权重
    bmk_df = benchmark.daily_return.copy()
    bmk_df.index = pd.to_datetime(bmk_df.index).date  # 统一日期索引格式

    # 确保列名一致，提取共有资产类别，缺少的补0
    all_classes = list(set(W_p_df.columns).union(set(bmk_df.columns)))
    for c in all_classes:
        if c not in W_p_df.columns: W_p_df[c] = 0.0
        if c not in R_p_df.columns: R_p_df[c] = 0.0
        if c not in bmk_df.columns: bmk_df[c] = 0.0

    # 只取基准和组合重合的日期
    common_dates = W_p_df.index.intersection(bmk_df.index).sort_values()
    W_p_df = W_p_df.loc[common_dates, all_classes]
    R_p_df = R_p_df.loc[common_dates, all_classes]
    R_b_df = bmk_df.loc[common_dates, all_classes]

    # 基准权重：也可以用 benchmark.bmk_weights 获取基准每日漂移权重，这里保留你的目标权重逻辑
    W_b_df = pd.DataFrame(0.0, index=common_dates, columns=all_classes)
    W_b_df.loc[common_dates, benchmark.bmk_weights.columns] = benchmark.bmk_weights.loc[common_dates]

    # ==========================
    # 3. 计算单日 Brinson 效应
    # ==========================
    # 每天的归因测算 (BHB 模型)
    daily_allocation = (W_p_df - W_b_df) * R_b_df
    daily_selection = W_b_df * (R_p_df - R_b_df)
    daily_interaction = (W_p_df - W_b_df) * (R_p_df - R_b_df)

    # 计算每天组合和基准的总收益
    R_p_total = (W_p_df * R_p_df).sum(axis=1)
    R_b_total = (W_b_df * R_b_df).sum(axis=1)

    # ==========================
    # 4. 多期连乘 (Carino Smoothing)
    # ==========================
    # 累积组合与基准的收益率连乘: Cumulative Return = Product(1 + R) - 1
    cum_R_p = np.prod(1 + R_p_total) - 1
    cum_R_b = np.prod(1 + R_b_total) - 1

    # 简单平滑系数近似算法
    numerator = np.log(1 + cum_R_p) - np.log(1 + cum_R_b)
    denominator = cum_R_p - cum_R_b
    if abs(denominator) < 1e-8:
        K = 1 / (1 + cum_R_p)
    else:
        K = numerator / denominator

    k_t = []
    for t in common_dates:
        n_t = np.log(1 + R_p_total[t]) - np.log(1 + R_b_total[t])
        d_t = R_p_total[t] - R_b_total[t]
        if abs(d_t) < 1e-8:
            k_t.append(1 / (1 + R_p_total[t]))
        else:
            k_t.append(n_t / d_t)

    # 最终的平滑调节系数
    carino_factor = pd.Series([K / kt for kt in k_t], index=common_dates)

    # 应用平滑系数后直接求和
    month_allocation = daily_allocation.multiply(carino_factor, axis=0).sum()
    month_selection = daily_selection.multiply(carino_factor, axis=0).sum()
    month_interaction = daily_interaction.multiply(carino_factor, axis=0).sum()

    # ==========================
    # 5. 汇总输出结果
    # ==========================
    brinson_summary = pd.DataFrame({
        '资产配置收益(Allocation)': month_allocation,
        '标的选择收益(Selection)': month_selection,
        '交互收益(Interaction)': month_interaction
    })

    brinson_summary['总超额收益(Active Return)'] = brinson_summary.sum(axis=1)

    # 添加汇总行
    brinson_summary.loc['合计'] = brinson_summary.sum()

    return brinson_summary


# ==========================
# 使用示例：
# ==========================
if __name__ == "__main__":
    hengyi_benchmark = Benchmark(
        assets=['CBA00101.CB', '000300.SH', '100001.CCI'],
        target_weights={
            '债券': 0.80,  # 中债新综合
            '权益': 0.10,  # 沪深300
            '商品': 0.10  # 中证商品
        },
        start_date='2024-12-31',
        end_date='2026-03-06',
        freq='M',
        rename_map={
            'CBA00101.CB': '债券',
            '000300.SH': '权益',
            '100001.CCI': '商品'
        }
    )

    # 传入函数
    result = calculate_multi_period_brinson(
        product_name="hengyi",
        start_date='2026-02-01',
        end_date='2026-02-28',
        benchmark=hengyi_benchmark
    )
    print(result)
    result.to_excel('brinson.xlsx')
