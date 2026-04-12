import datetime

import numpy as np
import pandas as pd
from scipy.stats import skew
import xlwings as xw
import tempfile
import os
import matplotlib.pyplot as plt
from dateutil import relativedelta
from matplotlib.font_manager import FontProperties
font = FontProperties(fname=r'C:\Windows\Fonts\STHeiti_YFD.ttf')


# -----------------------------------------------------------------------------
# 入口函数：生成策略表现报表（也可以调用单个函数去运行指定分析维度）
# -----------------------------------------------------------------------------
def perf_report(nav, gain, asset_info, asset_weight, live_date):
    # 获取业绩指标
    perf1 = perf_core(nav.rename('全局'))
    perf2 = perf_core(nav['2016':].rename('2016年至今'))
    perf3 = perf_core(nav['2019':].rename('2019年至今'))
    perf4 = perf_core(nav['2021':].rename('2021年至今'))
    if live_date is not None:
        perf5 = perf_core(nav.loc[live_date:].rename('实盘业绩'))
        perf = pd.concat([perf1, perf2, perf3, perf4, perf5], axis=1).T
    else:
        perf = pd.concat([perf1, perf2, perf3, perf4], axis=1).T

    # 获取月度胜率和月度收益
    monthly_ret, monthly_report = monthly_perf(nav)

    # 获取年度收益表现
    yearly_report = yearly_perf(nav)

    # 获取滚动收益表现
    rolling_report = rolling_perf(nav)

    # 获取回撤分析
    drawdown_report = drawdown_perf(nav, gain)

    # 获取归因分析
    attr = gain.sum().rename('业绩贡献')
    attr = attr / attr.sum()

    # 获取持仓分析
    port_report = port_stats(asset_info, asset_weight)

    # 汇总结果
    report = {
        '业绩指标': perf,
        '月度收益': monthly_ret,
        '月度统计': monthly_report,
        '年度收益': yearly_report,
        '滚动收益': rolling_report,
        '回撤分析': drawdown_report,
        '归因分析': attr,
        '持仓分析': port_report
    }

    return report


def perf_report_simple(nav):
    # 获取业绩指标
    perf1 = perf_core(nav.rename('全局'))
    perf2 = perf_core(nav['2016':].rename('2016年至今'))
    perf3 = perf_core(nav['2019':].rename('2019年至今'))
    perf4 = perf_core(nav['2021':].rename('2021年至今'))
    perf = pd.concat([perf1, perf2, perf3, perf4], axis=1).T
    return perf


def perf_report_simple2(nav):
    perfs = []
    perf = perf_core(nav, calc_skew=True, calc_var=True)
    perfs.append(perf)
    labels = ["全局"]

    ms = [12, 24, 36]
    ld = nav.index[-1].date()
    for m in ms:
        sd = ld - relativedelta.relativedelta(months=m)
        if pd.Timestamp(sd) <= nav.index[0]:
            continue
        perf = perf_core(nav.loc[nav.index >= pd.Timestamp(sd)], calc_skew=True, calc_var=True)
        perfs.append(perf)
        labels.append(f"最近{int(m/12)}年")

    sd = datetime.date(ld.year, 1, 1)
    perf = perf_core(nav.loc[nav.index >= pd.Timestamp(sd)], calc_skew=True, calc_var=True)
    perfs.append(perf)
    labels.append(f"今年至今")
    return pd.DataFrame.from_records(perfs, index=labels)


# -----------------------------------------------------------------------------
# 维度1：全局业绩表现
# -----------------------------------------------------------------------------
def perf_core(nav, annual_factor=None, calc_skew: bool = False, calc_var: bool = False) -> pd.Series:
    # 初始化结果
    perf = pd.Series(name=nav.name, dtype=float)

    # 起止时间
    perf['起始时间'] = nav.index[0].strftime('%Y-%m-%d')
    perf['截止时间'] = nav.index[-1].strftime('%Y-%m-%d')

    n_years = (nav.index[-1] - nav.index[0]).days / 365
    if annual_factor is None:
        annual_factor = (len(nav) - 1) / n_years

    nav_return = nav.pct_change(1)

    # 年化收益率
    perf['年化收益率'] = pow(nav.iloc[-1] / nav.iloc[0], 1 / n_years) - 1

    # 年化波动率
    perf['年化波动率'] = nav_return.std() * np.sqrt(annual_factor)

    # 夏普比率
    try:
        perf['夏普比率'] = perf['年化收益率'] / perf['年化波动率']
        downside_volatility = nav_return.loc[nav_return < 0.0].std() * np.sqrt(annual_factor)
        perf['索提诺比率'] = perf['年化收益率'] / downside_volatility
    except ZeroDivisionError:
        perf['夏普比率'] = np.nan
        perf['索提诺比率'] = np.nan

    # 最大回撤求解函数
    def max_drawdown_core(nav):

        # drawdown = nav.cummax() / nav - 1.0
        drawdown = nav / nav.cummax() - 1.0
        # max_drawdown = drawdown.max()
        max_drawdown = drawdown.min()
        max_drawdown_date = drawdown.loc[drawdown == max_drawdown].index[0]
        previous_max = nav[: max_drawdown_date].max()
        max_drawdown_start_date = nav.loc[nav == previous_max].index[0]

        temp = nav[max_drawdown_date:].loc[nav[max_drawdown_date:] >= previous_max]
        if len(temp) > 0:
            first_come_back_date = temp.index[0]
        else:
            first_come_back_date = None

        return max_drawdown, max_drawdown_date, max_drawdown_start_date, first_come_back_date

    # 最大回撤信息
    perf['最大回撤'], perf['最大回撤发生日'], perf['最大回撤开始日'], perf['回撤恢复日'] = max_drawdown_core(nav)

    perf['回撤修复天数'] = (perf['回撤恢复日'] - perf['最大回撤发生日']).days if perf['回撤恢复日'] is not None else np.nan

    # Calmar比率
    try:
        perf['卡玛比率'] = abs(perf['年化收益率'] / perf['最大回撤'])
    except ZeroDivisionError:
        perf['卡玛比率'] = np.nan

    if calc_skew:
        skew_val = skew(nav_return.dropna())
        perf['偏度'] = skew_val

    if calc_var:
        var_val = np.quantile(nav.resample("W-FRI").last().pct_change(1).dropna(), 0.01)
        perf['周度99%VaR'] = var_val

    return perf


# -----------------------------------------------------------------------------
# 维度2：月度业绩表现
# -----------------------------------------------------------------------------
def monthly_perf(nav):
    # 获取月频净值
    monthly_nav = nav.resample('ME').last()

    # 计算月频收益率
    monthly_ret = nav.resample('ME').last().pct_change().rename('ret')

    # 第一个月数据缺失，用第一天净值代替上月末净值
    monthly_ret.iloc[0] = monthly_nav.iloc[0] / nav.iloc[0] - 1

    # 计算统计指标
    stats = pd.Series(dtype=float)
    stats['总月份数'] = len(monthly_ret)
    stats['收红月数'] = (monthly_ret > 0).sum()
    stats['月度胜率'] = stats['收红月数'] / stats['总月份数']
    stats['最高收益月份'] = monthly_ret.index[monthly_ret.argmax()]
    stats['最高收益'] = monthly_ret[monthly_ret.argmax()]
    stats['最低收益月份'] = monthly_ret.index[monthly_ret.argmin()]
    stats['最低收益'] = monthly_ret[monthly_ret.argmin()]
    stats['月均收益'] = monthly_ret.mean()

    # 将月频收益率转换成年-月矩阵格式
    years = pd.Series(monthly_ret.index.year, index=monthly_ret.index, name='year')
    months = pd.Series(monthly_ret.index.month, index=monthly_ret.index, name='month')
    df = pd.concat([monthly_ret, years, months], axis=1)
    monthly_ret = df.pivot(index='month', columns='year', values='ret')
    monthly_ret['月均'] = monthly_ret.mean(axis=1)

    return monthly_ret, stats


# -----------------------------------------------------------------------------
# 维度3：年度业绩表现
# -----------------------------------------------------------------------------
def yearly_perf(nav, annual_factor: int = None):

    n_years = (nav.index[-1] - nav.index[0]).days / 365
    if annual_factor is None:
        annual_factor = (len(nav) - 1) / n_years

    # 获取年频净值
    yearly_nav = nav.resample('YE').last()

    # 计算年频收益率
    yearly_ret = nav.resample('YE').last().pct_change().rename('年度收益')

    # 第一个年数据缺失，用第一天净值代替上年末净值
    yearly_ret.iloc[0] = yearly_nav.iloc[0] / nav.iloc[0] - 1

    daily_return = nav.pct_change().dropna()

    # 计算年度波动率
    yearly_vol = daily_return.resample('YE').std().rename('年度波动') * np.sqrt(annual_factor)

    # 计算年度下行波动率
    yearly_downside_vol = daily_return.loc[daily_return < 0.0].resample('YE').std().rename('年度下行波动') * np.sqrt(annual_factor)

    # 年度夏普
    yearly_sharp = (yearly_ret / yearly_vol).rename('夏普比率')

    # 年度索提诺比率
    yearly_sortino = (yearly_ret / yearly_downside_vol).rename('索提诺比率')

    # 年度回撤
    if pd.__version__ >= "2.0.0":
        yearly_drawdown = nav.resample('YE', group_keys=True).apply(lambda x: perf_core(x)).unstack()
    else:
        yearly_drawdown = nav.resample('YE').apply(lambda x: perf_core(x)).unstack()

    yearly_drawdown = yearly_drawdown[['最大回撤', '最大回撤发生日']]
    yearly_drawdown['最大回撤'] = -1 * yearly_drawdown['最大回撤']

    # 年度Calmar比率
    yearly_drawdown_num = yearly_drawdown['最大回撤'].values
    yearly_calmar = np.divide(yearly_ret, abs(yearly_drawdown['最大回撤']), where=yearly_drawdown_num!=0).rename('卡玛比率')

    # 拼接结果
    yearly_report = pd.concat([yearly_ret, yearly_vol, yearly_sharp, yearly_calmar, yearly_sortino, yearly_drawdown], axis=1)

    return yearly_report


# -----------------------------------------------------------------------------
# 维度4：滚动业绩表现(绝对收益)
# -----------------------------------------------------------------------------
def rolling_perf(nav):
    # 滚动1年期收益
    rolling_1y_ret = nav.rolling(260 + 1).apply(lambda x: x.iloc[-1] / x.iloc[0] - 1).dropna().rename('滚动1年')

    # 滚动2年期收益
    rolling_2y_ret = nav.rolling(260 * 2 + 1).apply(lambda x: x.iloc[-1] / x.iloc[0] - 1).dropna().rename('滚动2年')

    # 滚动3年期收益
    rolling_3y_ret = nav.rolling(260 * 3 + 1).apply(lambda x: x.iloc[-1] / x.iloc[0] - 1).dropna().rename('滚动3年')

    # 函数：统计业绩表现
    func = lambda x: [len(x), x.max(), x.min(), x.median(), x.mean(),
                      (x > 0).sum() / len(x), (x > 0.01).sum() / len(x),
                      (x > 0.02).sum() / len(x), (x > 0.03).sum() / len(x),
                      (x > 0.04).sum() / len(x), (x > 0.05).sum() / len(x),
                      (x > 0.06).sum() / len(x), (x > 0.07).sum() / len(x), (x > 0.08).sum() / len(x)]

    # 生成结果
    report = pd.DataFrame({'滚动1年': func(rolling_1y_ret),
                           '滚动2年': func(rolling_2y_ret),
                           '滚动3年': func(rolling_3y_ret)},
                          index=['样本数', '最大值', '最小值', '中位数', '均值',
                                 '>0占比', '>1%占比', '>2%占比', '>3%占比',
                                 '>4%占比', '>5%占比', '>6%占比', '>7%占比', '>8%占比'])

    # 滚动收益明细
    detail = {'滚动1年': rolling_1y_ret, '滚动2年': rolling_2y_ret, '滚动3年': rolling_3y_ret}

    return {'detail': detail, 'stats': report}


# -----------------------------------------------------------------------------
# 维度5：回撤分析（统计回撤大于门限值的历次回测明细）
# -----------------------------------------------------------------------------
def drawdown_perf(nav, gain, th=-0.01):
    # 初始化结果
    columns = ['回撤起始日期', '回撤截止日期', '回撤幅度', '持续天数', '再创新高天数']
    report = pd.DataFrame(columns=columns)

    # 记录回撤信息：前高索引、前高净值、前低索引、前低净值、回撤幅度、持续天数
    record = [0, nav.iloc[0], 0, nav.iloc[0], 0, 0]

    # 遍历每一天
    for cur_index in range(1, len(nav)):

        # 当前日期
        cur_date = nav.index[cur_index]

        # 获取前高位置索引
        top_loc = nav[:cur_date].argmax()

        # 判断当前是否就是创新高日期
        if top_loc == cur_index:

            # 如果是新高位置，就更新前低至今，创新高需要的天数
            break_days = cur_index - record[2]

            # 写入结果
            detail = [nav.index[record[0]], nav.index[record[2]], record[4], record[5], break_days]
            report = report._append(dict(zip(columns, detail)), ignore_index=True)

            # 重置寄存器
            record = [cur_index, nav.iloc[cur_index], cur_index, nav.iloc[cur_index], 0, 0]

        elif nav[cur_date] < record[3]:

            # 如果当前收盘价比寄存器中的前低位置更低，则更新寄存器
            record[2] = cur_index
            record[3] = nav[cur_date]
            record[4] = nav[cur_date] / record[1] - 1
            record[5] = cur_index - record[0]

    # 按照回测幅度排序
    report = report.sort_values(by=['回撤幅度'], ascending=True)

    # 剔除回撤幅度不满足门限值的记录
    report = report[report['回撤幅度'] < th]

    # 计算每一段回撤里面，各个资产的区间持仓累计损益
    trade_dates = nav.index.tolist()
    rt = pd.DataFrame(index=report.index, columns=gain.columns, dtype=float)
    for idx in rt.index:
        sloc = trade_dates.index(report.loc[idx, '回撤起始日期']) + 1
        eloc = trade_dates.index(report.loc[idx, '回撤截止日期']) + 1
        rt.loc[idx, :] = gain.iloc[sloc:eloc, :].sum()

    # 格式化日期信息
    report['回撤起始日期'] = report['回撤起始日期'].apply(lambda x: x.strftime('%Y-%m-%d'))
    report['回撤截止日期'] = report['回撤截止日期'].apply(lambda x: x.strftime('%Y-%m-%d'))

    return pd.concat([report, rt], axis=1)


# -----------------------------------------------------------------------------
# 权重分析
# -----------------------------------------------------------------------------
def port_stats(asset_info, asset_weight):
    # 获取单资产统计
    asset_stats = pd.DataFrame({
        '样本数': asset_weight.count(),
        '被选中次数': (asset_weight > 0).sum(),
        # '被选中时平均权重': np.where((asset_weight > 0).sum() > 0, asset_weight.sum() / (asset_weight > 0).sum(), 0),
        '最高权重': asset_weight.max(),
        '最低权重': asset_weight.apply(lambda x: x[x > 0].min()),
        '最新权重': asset_weight.iloc[-1, :]
    })

    # 获取大类板块的权重之和
    sector_weight = pd.DataFrame(columns=['股票', '商品', '债券'], index=asset_weight.index)
    stock_cols = asset_info.loc[asset_info['资产类别'] == '股票', :].index.tolist()
    sector_weight['股票'] = asset_weight[stock_cols].sum(axis=1)
    comdty_cols = asset_info.loc[asset_info['资产类别'] == '商品', :].index.tolist()
    sector_weight['商品'] = asset_weight[comdty_cols].sum(axis=1)
    bond_cols = asset_info.loc[asset_info['资产类别'] == '债券', :].index.tolist()
    sector_weight['债券'] = asset_weight[bond_cols].sum(axis=1)

    # 获取大类资产统计
    sector_stats = pd.DataFrame({
        '样本数': sector_weight.count(),
        '被选中次数': (sector_weight > 0).sum(),
        # '被选中时平均权重': sector_weight.sum() / (sector_weight > 0).sum(),
        '最高权重': sector_weight.max(),
        '最低权重': sector_weight.apply(lambda x: x[x > 0].min())
    })

    # 生成返回值
    stats = {'资产统计': asset_stats, '大类统计': sector_stats, '大类权重': sector_weight}

    return stats


# -----------------------------------------------------------------------------
# 获取目标净值的近期业绩表现
# -----------------------------------------------------------------------------
def get_recent_perf(df_nav):
    # 初始化结果
    recent_perf = pd.DataFrame(index=df_nav.columns, dtype=float,
                               columns=['当日', '近5日', '近20日', '近60日', '近120日', '近250日', 'YTD'])

    # 将输入净值按时间逆序
    reverse_nav = df_nav.sort_index(ascending=False)

    # 计算近1日涨幅
    recent_perf.loc[:, '当日'] = reverse_nav.iloc[0, :] / reverse_nav.iloc[1, :] - 1

    # 计算近5日涨幅
    recent_perf.loc[:, '近5日'] = reverse_nav.iloc[0, :] / reverse_nav.iloc[5, :] - 1

    # 计算近20日涨幅
    recent_perf.loc[:, '近20日'] = reverse_nav.iloc[0, :] / reverse_nav.iloc[20, :] - 1

    # 计算近60日涨幅
    recent_perf.loc[:, '近60日'] = reverse_nav.iloc[0, :] / reverse_nav.iloc[60, :] - 1

    # 计算近120日涨幅
    recent_perf.loc[:, '近120日'] = reverse_nav.iloc[0, :] / reverse_nav.iloc[120, :] - 1

    # 计算近250日涨幅
    recent_perf.loc[:, '近250日'] = reverse_nav.iloc[0, :] / reverse_nav.iloc[250, :] - 1

    # 计算本年以来涨幅
    func = lambda x: next(iter([idx for idx, num in enumerate(x) if num != x[0]]), -1)
    idx = func(reverse_nav.index.year)
    recent_perf.loc[:, 'YTD'] = reverse_nav.iloc[0, :] / reverse_nav.iloc[idx, :] - 1

    return recent_perf


# -----------------------------------------------------------------------------
# 获取策略的近期业绩归因
# -----------------------------------------------------------------------------
def get_recent_attr(nav, gain):
    # 初始化结果
    recent_attr = pd.DataFrame(index=gain.columns, dtype=float,
                               columns=['当日', '近5日', '近20日', '近60日', '近120日', '近250日', 'YTD'])

    # 将输入净值按时间逆序
    reverse_gain = gain.sort_index(ascending=False)
    reverse_nav = nav.sort_index(ascending=False)

    # 计算近1日涨幅
    recent_attr.loc[:, '当日'] = reverse_gain.iloc[0, :] / reverse_nav.iloc[1]

    # 计算近5日涨幅
    recent_attr.loc[:, '近5日'] = reverse_gain.iloc[0:5, :].sum() / reverse_nav.iloc[5]

    # 计算近20日涨幅
    recent_attr.loc[:, '近20日'] = reverse_gain.iloc[0:20, :].sum() / reverse_nav.iloc[20]

    # 计算近60日涨幅
    recent_attr.loc[:, '近60日'] = reverse_gain.iloc[0:60, :].sum() / reverse_nav.iloc[60]

    # 计算近120日涨幅
    recent_attr.loc[:, '近120日'] = reverse_gain.iloc[0:120, :].sum() / reverse_nav.iloc[120]

    # 计算近250日涨幅
    recent_attr.loc[:, '近250日'] = reverse_gain.iloc[0:250, :].sum() / reverse_nav.iloc[250]

    # 计算本年以来涨幅
    func = lambda x: next(iter([idx for idx, num in enumerate(x) if num != x[0]]), -1)
    idx = func(reverse_gain.index.year)
    recent_attr.loc[:, 'YTD'] = reverse_gain.iloc[0:idx, :].sum() / reverse_nav.iloc[idx]

    # 拼接
    tot_attr = recent_attr.sum().rename('策略').to_frame().T
    recent_attr = pd.concat([tot_attr, recent_attr], axis=0)

    return recent_attr
