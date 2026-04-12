import pandas as pd
import numpy as np
from ifind_html import *
from datetime import datetime
from dateutil.relativedelta import relativedelta
from numpy.lib.stride_tricks import sliding_window_view
from core.perf import perf_core
import matplotlib.pyplot as plt


def calculate_rolling_portfolio_volatility(df_returns, df_weights, window: int = 20, annualized_factor: int = 243):
    """
    计算组合的滚动波动率。

    参数:
    -----------
    df_returns : pd.DataFrame
        资产日度收益率，索引为日期，列为资产名称。
    df_weights : pd.DataFrame
        资产权重，索引为日期，列为资产名称（需与 df_returns 一致）。
        注意：对于日期 t，使用的是 t 日的权重来计算 [t-window+1, t] 期间的组合收益波动率。
    window : int
        滚动窗口大小 (例如 20 表示 20 天)。

    返回:
    -----------
    pd.Series
        索引为日期，值为滚动波动率的 Series。前 window-1 个值为 NaN。
    """

    # 转换为 numpy 数组以提高性能
    rets_arr = df_returns.to_numpy()
    wghts_arr = df_weights.to_numpy()
    dates = df_returns.index

    n_obs, n_assets = rets_arr.shape

    if window > n_obs:
        raise ValueError(f"窗口大小 ({window}) 不能大于数据观测点数量 ({n_obs})。")

    # 2. 创建滑动窗口视图
    # rets_windowed 形状: (n_obs - window + 1, window, n_assets)
    # 每一行代表一个时间点的窗口数据
    rets_windowed = sliding_window_view(rets_arr, window_shape=window, axis=0)
    
    # 转换为: (n_obs - window + 1, n_assets, window)
    rets_windowed = rets_windowed.transpose(0, 2, 1)

    # 3. 准备权重数组
    # 我们需要的是每个窗口结束那一天 (t) 的权重
    # 有效权重的起始索引是 window-1 (因为前 window-1 天无法构成完整窗口)
    # wghts_valid 形状: (n_obs - window + 1, n_assets)
    wghts_valid = wghts_arr[window - 1:]

    # 增加一个维度以便进行广播乘法: (n_obs - window + 1, 1, n_assets)
    # 这部分已经在后面重新定义，所以注释掉
    # wghts_expanded = wghts_valid[:, np.newaxis, :]

    # 4. 计算组合每日收益率 (矩阵乘法)
    # 公式: Portfolio_Returns = Sum(Returns_i * Weight_i)
    # 结果形状: (n_obs - window + 1, window) -> 每个窗口内有一系列组合日收益
    # 调整权重维度以匹配收益率窗口
    # 原始权重形状: (n_obs - window + 1, n_assets)
    # 转换为: (n_obs - window + 1, n_assets, 1)
    wghts_expanded = wghts_valid[:, np.newaxis, :]  # 形状: (n_obs - window + 1, n_assets, 1)
    # 收益率窗口形状: (n_obs - window + 1, n_assets, window)
    # 直接相乘，广播后形状: (n_obs - window + 1, n_assets, window)
    # 按资产维度求和，得到每个窗口的组合日收益
    portfolio_returns_windowed = np.sum(rets_windowed * wghts_expanded, axis=2)

    # 5. 计算波动率 (标准差)
    # ddof=1 表示样本标准差，符合金融习惯；若需总体标准差可设为 0
    # 结果形状: (n_obs - window + 1,)
    rolling_std = np.std(portfolio_returns_windowed, axis=1, ddof=1) * np.sqrt(annualized_factor)

    # 7. 构建结果 Series
    # 前 window-1 个数据无法计算，填充 NaN
    nan_padding = np.full(window - 1, np.nan)
    final_result = np.concatenate([nan_padding, rolling_std])

    return pd.Series(final_result, index=dates, name=f"Rolling_{window}D_Portfolio_Vol")


class Benchmark:
    def __init__(
            self,
            fixed_rate: float = None,
            assets: list = None,
            target_weights: dict = None,
            start_date: str = None,
            end_date: str = None,
            freq: str = "M",
            rename_map: dict = None,
            annualized_factor: int = 243,
            risk_budgets: list = None,
            target_volatility: float = None,
            volatility_window: int = None,
            price_df: pd.DataFrame = None):

        self.fixed_rate = fixed_rate
        self.assets = assets
        self.target_weights = target_weights
        self.start_date = start_date
        self.end_date = end_date
        self.freq = freq
        self.rename_map = rename_map
        self.annualized_factor = annualized_factor

        # 风险平价基准相关的参数
        self.risk_budgets = risk_budgets
        self.target_volatility = target_volatility
        self.volatility_window = volatility_window

        # 如果是浮动收益率基准
        if self.fixed_rate is None:

            if price_df is None:
                # 多取三个月历史数据
                data_start_date = (datetime.strptime(self.start_date, "%Y-%m-%d") - relativedelta(months=3)).strftime("%Y-%m-%d")
                df_ifind = get_ifind_history_data(
                    codes=assets,
                    indicators=['close'],
                    start_date=data_start_date,
                    end_date=self.end_date,
                )

                # 假设 df_ifind 是你通过 API 获取到的原始长表 DataFrame
                # 1. 提取收盘价，并将其转换为以日期为索引、资产代码为列的宽表
                self.price_df = df_ifind.pivot(index='time', columns='thscode', values='close')
            else:
                self.price_df = price_df.loc[price_df.index <= pd.Timestamp(self.end_date)]

            self.price_df = self.price_df.rename(columns=rename_map)
            # 取公共交易日的数据
            self.price_df = self.price_df.dropna(axis=0, how='any')
            self.daily_return_df = self.price_df.pct_change(1)

        # 运行基准生成函数
        self.bmk_values, self.bmk_weights = self.construct_custom_benchmark()
        self.bmk_returns = self.bmk_values.pct_change(1)

    def construct_custom_benchmark(self):
        # 如果是固定收益率基准
        if self.fixed_rate is not None:
            # 计算日收益率（假设年化收益率均匀分布）
            daily_benchmark_return = (1 + self.fixed_rate) ** (1/self.annualized_factor) - 1
            
            # 创建日期范围
            start_date = pd.to_datetime(self.start_date)
            end_date = pd.to_datetime(self.end_date)
            
            # 获取交易日历
            calendar_dates = get_ifind_calendar("212001", self.start_date, self.end_date)
            
            # 计算累计收益率
            bmk_values = (1 + daily_benchmark_return) ** np.arange(len(calendar_dates))
            bmk_values = pd.Series(bmk_values, index=calendar_dates)
            
            # 权重为 None
            bmk_weights = None
            
            return bmk_values, bmk_weights
        
        # 如果是风险预算基准
        if self.risk_budgets is not None:
            return self.construct_risk_budget_benchmark()
        
        # 1. 数据预处理
        price_df = self.price_df.sort_index().ffill().dropna()  # 确保按日期排序并处理缺失值
        price_df = price_df.loc[self.price_df.index >= pd.Timestamp(self.start_date)]
        weights = pd.Series(self.target_weights)

        # 确保权重里的资产在价格数据中都存在
        assert all(asset in price_df.columns for asset in weights.index), "部分权重资产缺少价格数据"

        # 2. 提取调仓日 (每个周期的最后一个交易日)
        if self.freq == 'M':
            # 按年月分组，取每组最后一个索引
            rebalance_dates = price_df.groupby([price_df.index.year, price_df.index.month]).apply(
                lambda x: x.index[-1]).tolist()
        elif self.freq == 'Q':
            rebalance_dates = price_df.groupby([price_df.index.year, price_df.index.quarter]).apply(
                lambda x: x.index[-1]).tolist()
        elif self.freq == 'Y':
            rebalance_dates = price_df.groupby(price_df.index.year).apply(lambda x: x.index[-1]).tolist()
        else:
            raise ValueError(f"freq 参数必须是 'M', 'Q' 或 'Y'，但是得到 {self.freq} ")

        # --- 核心修复：校验最后一个调仓日是否为真正的周期末交易日 ---
        last_rebalance_date = rebalance_dates[-1]

        # 获取自然日历的周期末尾日期
        if self.freq == 'M':
            period_end = last_rebalance_date + pd.offsets.MonthEnd(0)
        elif self.freq == 'Q':
            period_end = last_rebalance_date + pd.offsets.QuarterEnd(0)
        elif self.freq == 'Y':
            period_end = last_rebalance_date + pd.offsets.YearEnd(0)
        else:
            raise ValueError("freq 参数必须是 'M', 'Q' 或 'Y'")

        # 如果数据最后一天恰好等于自然月/季末最后一天(如2月28日)，直接安全通过
        # 否则，发起极其节省额度的日历查询
        if last_rebalance_date != period_end:
            start_str = last_rebalance_date.strftime('%Y-%m-%d')
            end_str = period_end.strftime('%Y-%m-%d')

            # 调用之前写的 iFind 日历接口 ('212001'代表上交所，作为通用A股日历基准)
            print(f"🔎 校验截断日权重: 查询 {start_str} 至 {end_str} 的交易日历...")
            calendar_dates = get_ifind_calendar("212001", start_str, end_str)

            if calendar_dates:
                actual_last_trading_day = calendar_dates[-1]
                # 如果接口返回的最后交易日大于我们数据里的最后一天，说明本周期没走完！
                if actual_last_trading_day > last_rebalance_date:
                    print(f"⚠️ {start_str} 并非真实 {self.freq} 频率末交易日，已取消该日重置目标权重，保持漂移状态。")
                    rebalance_dates.pop()  # 剔除伪调仓日
                else:
                    print(f"✅ {start_str} 是本周期真正的最后交易日，准许调仓。")

        # 3. 初始化容器和期初资金
        portfolio_values = pd.Series(index=price_df.index, dtype=float, name="NAV")
        daily_weights = pd.DataFrame(index=price_df.index, columns=weights.index, dtype=float)

        current_capital = 1.0
        start_date = price_df.index[0]

        # 确保起始日作为第一次建仓日
        rebalance_dates = sorted(list(set([start_date] + list(rebalance_dates))))

        # 4. 按调仓区间进行滚动计算
        for i in range(len(rebalance_dates)):
            t_start = rebalance_dates[i]

            # 确定当前区间的结束日
            if i < len(rebalance_dates) - 1:
                t_end = rebalance_dates[i + 1]
                period_prices = price_df.loc[t_start:t_end, weights.index]
            else:
                period_prices = price_df.loc[t_start:, weights.index]

            # a. 调仓日：计算应持有的资产份数
            p0 = period_prices.iloc[0]
            units = (current_capital * weights) / p0

            # b. 区间内每日：计算每日资产价值与总净值
            daily_asset_values = period_prices.multiply(units, axis=1)
            daily_port_value = daily_asset_values.sum(axis=1)
            daily_port_value = daily_port_value - (daily_port_value.iloc[0] - current_capital)

            # c. 区间内每日：计算每日实际权重 (Drifting Weights)
            daily_asset_weights = daily_asset_values.divide(daily_port_value, axis=0)

            # d. 存入结果容器
            # 注意：这里利用区间首尾重叠的特性，下一个区间的 t_start 会覆盖上一个区间的 t_end，
            # 从而完美实现“调仓日当天收盘后变为目标权重”的效果。
            portfolio_values.loc[period_prices.index] = daily_port_value
            daily_weights.loc[period_prices.index] = daily_asset_weights

            # e. 将本区间最后一天（即调仓日）的收盘总价值，作为下一次调仓的本金
            current_capital = daily_port_value.iloc[-1]

        return portfolio_values, daily_weights

    @classmethod
    def new_risk_budget_benchmark(
            cls,
            assets,
            risk_budgets,
            target_volatility=0.03,
            volatility_window=20,
            start_date=None,
            end_date=None,
            freq='M',
            rename_map=None):
        """
        创建风险预算基准（风险平价）
        
        参数：
        - assets: 资产列表
        - target_volatility: 目标波动率（默认 3%）
        - volatility_window: 波动率计算窗口（默认 20 天）
        - start_date: 开始日期
        - end_date: 结束日期
        - freq: 调仓频率
        - rename_map: 资产重命名映射
        """
        benchmark = cls(
            fixed_rate=None,
            assets=assets,
            target_weights=None,
            start_date=start_date,
            end_date=end_date,
            freq=freq,
            rename_map=rename_map,
            risk_budgets=risk_budgets,
            target_volatility=target_volatility,
            volatility_window=volatility_window)
        
        return benchmark

    def construct_risk_budget_benchmark(self):
        # 1. 计算滚动波动率
        rolling_volatility = self.daily_return_df.rolling(window=self.volatility_window).std() * np.sqrt(self.annualized_factor)
        
        # 2. 计算风险平价权重
        s_risk_budget = pd.Series(index=[self.rename_map[asset] for asset in self.assets], data=self.risk_budgets)
        s_risk_budget = s_risk_budget / s_risk_budget.sum() # 单位化
        s_risk_budget = s_risk_budget[rolling_volatility.columns]

        risk_weights = s_risk_budget * self.target_volatility / rolling_volatility
        
        # 3. 计算目标波动率调整因子
        portfolio_volatility = calculate_rolling_portfolio_volatility(
            self.daily_return_df,
            risk_weights,
            window=self.volatility_window,
            annualized_factor=self.annualized_factor)

        volatility_adjustment = self.target_volatility / portfolio_volatility

        # 6. 调整权重以达到目标波动率
        # 将 volatility_adjustment 转换为二维数组，以便与 risk_weights 相乘
        volatility_adjustment_2d = volatility_adjustment.values.reshape(-1, 1)
        adjusted_weights = risk_weights * volatility_adjustment_2d
        price_df = self.price_df.loc[self.price_df.index >= pd.Timestamp(self.start_date)]

        # 5. 提取调仓日 (每个周期的最后一个交易日)
        if self.freq == 'M':
            # 按年月分组，取每组最后一个索引
            rebalance_dates = price_df.groupby([price_df.index.year, price_df.index.month]).apply(
                lambda x: x.index[-1]).tolist()
        elif self.freq == 'Q':
            rebalance_dates = price_df.groupby([price_df.index.year, price_df.index.quarter]).apply(
                lambda x: x.index[-1]).tolist()
        elif self.freq == 'Y':
            rebalance_dates = price_df.groupby(price_df.index.year).apply(lambda x: x.index[-1]).tolist()
        else:
            raise ValueError(f"freq 参数必须是 'M', 'Q' 或 'Y'，但是得到 {self.freq} ")

        # --- 核心修复：校验最后一个调仓日是否为真正的周期末交易日 ---
        last_rebalance_date = rebalance_dates[-1]

        # 获取自然日历的周期末尾日期
        if self.freq == 'M':
            period_end = last_rebalance_date + pd.offsets.MonthEnd(0)
        elif self.freq == 'Q':
            period_end = last_rebalance_date + pd.offsets.QuarterEnd(0)
        elif self.freq == 'Y':
            period_end = last_rebalance_date + pd.offsets.YearEnd(0)
        else:
            raise ValueError("freq 参数必须是 'M', 'Q' 或 'Y'")

        # 如果数据最后一天恰好等于自然月/季末最后一天(如2月28日)，直接安全通过
        # 否则，发起极其节省额度的日历查询
        if last_rebalance_date != period_end:
            start_str = last_rebalance_date.strftime('%Y-%m-%d')
            end_str = period_end.strftime('%Y-%m-%d')

            # 调用之前写的 iFind 日历接口 ('212001'代表上交所，作为通用A股日历基准)
            print(f"🔎 校验截断日权重: 查询 {start_str} 至 {end_str} 的交易日历...")
            calendar_dates = get_ifind_calendar("212001", start_str, end_str)

            if calendar_dates:
                actual_last_trading_day = calendar_dates[-1]
                # 如果接口返回的最后交易日大于我们数据里的最后一天，说明本周期没走完！
                if actual_last_trading_day > last_rebalance_date:
                    print(f"⚠️ {start_str} 并非真实 {self.freq} 频率末交易日，已取消该日重置目标权重，保持漂移状态。")
                    rebalance_dates.pop()  # 剔除伪调仓日
                else:
                    print(f"✅ {start_str} 是本周期真正的最后交易日，准许调仓。")

        # 8. 初始化容器和期初资金
        portfolio_values = pd.Series(index=price_df.index, dtype=float, name="NAV")
        daily_weights = pd.DataFrame(index=price_df.index, columns=adjusted_weights.columns, dtype=float)

        current_capital = 1.0
        start_date = pd.Timestamp(self.start_date)

        # 确保起始日作为第一次建仓日
        rebalance_dates = sorted(list(set([start_date] + list(rebalance_dates))))

        # 9. 按调仓区间进行滚动计算
        for i in range(len(rebalance_dates)):
            t_start = rebalance_dates[i]

            # 确定当前区间的结束日
            if i < len(rebalance_dates) - 1:
                t_end = rebalance_dates[i + 1]
                period_prices = self.price_df.loc[t_start:t_end, adjusted_weights.columns]
            else:
                period_prices = self.price_df.loc[t_start:, adjusted_weights.columns]

            # a. 调仓日：获取当日的调整权重
            if t_start in adjusted_weights.index:
                weights = adjusted_weights.loc[t_start]
            else:
                # 如果调仓日不在调整权重索引中，使用最近的权重
                weights = adjusted_weights.loc[:t_start].iloc[-1]

            # b. 计算应持有的资产份数
            p0 = period_prices.iloc[0]
            units = (current_capital * weights) / p0

            # c. 区间内每日：计算每日资产价值与总净值
            daily_asset_values = period_prices.multiply(units, axis=1)
            daily_port_value = daily_asset_values.sum(axis=1)
            daily_port_value = daily_port_value - (daily_port_value.iloc[0] - current_capital)

            # d. 区间内每日：计算每日实际权重 (Drifting Weights)
            daily_asset_weights = daily_asset_values.divide(daily_port_value, axis=0)

            # e. 存入结果容器
            # 注意：这里利用区间首尾重叠的特性，下一个区间的 t_start 会覆盖上一个区间的 t_end，
            # 从而完美实现“调仓日当天收盘后变为目标权重”的效果。
            portfolio_values.loc[period_prices.index] = daily_port_value
            daily_weights.loc[period_prices.index] = daily_asset_weights

            # f. 将本区间最后一天（即调仓日）的收盘总价值，作为下一次调仓的本金
            current_capital = daily_port_value.iloc[-1]

        return portfolio_values, daily_weights

    def run_perf(self):
        res = perf_core(self.bmk_values, annual_factor=self.annualized_factor)
        print(res)


def test_construct_custom_benchmark():
    benchmark = Benchmark(
        assets=['CBA00101.CB', '000300.SH', '100001.CCI'],
        target_weights={
            '债券': 0.80,  # 中债新综合
            '权益': 0.12,  # 沪深300
            '商品': 0.08  # 中证商品
        },
        start_date='2010-12-31',
        end_date='2025-12-31',
        freq='M',
        rename_map={
            'CBA00101.CB': '债券',
            '000300.SH': '权益',
            '100001.CCI': '商品'
        }
    )

    # 查看结果
    print("--- 基准每日净值 ---")
    print(benchmark.bmk_values.tail())

    print("\n--- 资产每日实际权重 ---")
    print(benchmark.bmk_weights.tail())

    benchmark.bmk_values.to_excel("bmk_values.xlsx")
    benchmark.bmk_weights.to_excel("bmk_weights.xlsx")

    benchmark.run_perf()


def test_construct_custom_benchmark2():
    benchmark = Benchmark(
        fixed_rate=0.10,
        start_date='2026-01-31',
        end_date='2026-03-06'
    )

    # 查看结果
    print("--- 基准每日净值 ---")
    print(benchmark.bmk_values.tail())


def test_construct_custom_benchmark3():
    benchmark = Benchmark.new_risk_budget_benchmark(
        assets=['CBA00101.CB', '000300.SH', '100001.CCI'],
        risk_budgets=[1, 1, 1],
        target_volatility=0.03,
        volatility_window=20,
        start_date='2024-12-31',
        end_date='2026-03-20',
        freq='M',
        rename_map={'CBA00101.CB': '债券', '000300.SH': '权益', '100001.CCI': '商品'}
    )

    # 查看结果
    print("--- 基准每日净值 ---")
    print(benchmark.bmk_values.tail())

    print("\n--- 资产每日实际权重 ---")
    print(benchmark.bmk_weights.tail())

    benchmark.bmk_values.to_excel("bmk_values.xlsx")
    benchmark.bmk_weights.to_excel("bmk_weights.xlsx")


def test_construct_custom_benchmark4():
    from core.perf import perf_core, yearly_perf

    price_df = pd.read_excel("indices.xlsx", index_col=0, skiprows=4)
    benchmark = Benchmark(
        assets=['CBA00101.CS', '000300.SH', '100001.CCI'],
        target_weights={'债券': 0.80, '权益': 0.12, '商品': 0.08},
        start_date='2011-01-01',
        end_date='2026-03-31',
        freq='M',
        rename_map={'CBA00101.CS': '债券', '000300.SH': '权益', '100001.CCI': '商品'},
        price_df=price_df)

    benchmark.bmk_values.plot(figsize=(12, 6))
    plt.savefig("衡益1号业绩基准历史日度净值.png")

    perf_res = perf_core(benchmark.bmk_values)
    print(perf_res)
    perf_res.to_excel("benchmark_perf.xlsx")
    yearly_perf_res = yearly_perf(benchmark.bmk_values)
    print(yearly_perf_res)
    yearly_perf_res.to_excel("benchmark_yearly_perf.xlsx")
    # yearly_perf_res.to_excel("yearly_perf.xlsx")


# test_construct_custom_benchmark4()

