import pandas as pd
import numpy as np
from ifind_html import *


class Benchmark:
    def __init__(self, assets, target_weights, start_date, end_date, freq="M", rename_map: dict = None):
        self.assets = assets
        self.target_weights = target_weights
        self.start_date = start_date
        self.end_date = end_date
        self.freq = freq
        self.rename_map = rename_map

        df_ifind = get_ifind_history_data(
            codes=assets,
            indicators=['close'],
            start_date=self.start_date,
            end_date=self.end_date,
        )

        # 假设 df_ifind 是你通过 API 获取到的原始长表 DataFrame
        # 1. 提取收盘价，并将其转换为以日期为索引、资产代码为列的宽表
        self.price_df = df_ifind.pivot(index='time', columns='thscode', values='close')
        self.price_df = self.price_df.rename(columns=rename_map)
        # 取公共交易日的数据
        self.price_df = self.price_df.dropna(axis=0, how='any')
        self.daily_return = self.price_df.pct_change(1)

        # 3. 运行基准生成函数，按月调仓 ('M')
        self.bmk_values, self.bmk_weights = self.construct_custom_benchmark()

    def construct_custom_benchmark(self):
        # 1. 数据预处理
        price_df = self.price_df.sort_index().ffill().dropna()  # 确保按日期排序并处理缺失值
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
        portfolio_values = pd.Series(index=price_df.index, dtype=float)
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


def test_construct_custom_benchmark():
    benchmark = Benchmark(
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

    # 查看结果
    print("--- 基准每日净值 ---")
    print(benchmark.bmk_values.tail())

    print("\n--- 资产每日实际权重 ---")
    print(benchmark.bmk_weights.tail())
