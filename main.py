import sys

from bin64.iFinDPy import THS_HD

# 确保优先加载我们 /app/bin64 下修改过的 iFinDPy.py
sys.path.insert(0, '/app/bin64')

from iFinDPy import *
import datetime

print("开始连接 iFind 服务...")
# 填入你的真实账号密码
res = THS_iFinDLogin("swhy901", "948739")
print(f"登录返回码: {res} (0 代表成功)")

if res == 0:
    # 这里写你获取大类资产表现的逻辑
    print("登录成功，正在获取数据...")


import pandas as pd


def get_asset_performance():
    # 定义主要大类资产及其代码 (iFind 代码格式)
    assets = {
        '沪深300': '000300.SH',
        '纳斯达克': 'IXIC.GI',
        '恒生指数': 'HSI.HI',
        '中证全债': 'H11001.CSI',
        '伦敦金': 'XAU.FX',
        '布伦特原油': 'UKOIL.FX',
        '美元指数': 'USDX.FX'
    }

    end_date = datetime.date.today().strftime('%Y-%m-%d')
    start_date = (datetime.date.today() - datetime.timedelta(days=365)).strftime('%Y-%m-%d')

    report_list = []

    for name, code in assets.items():
        # 获取历史行情
        data = THS_HD(code, 'close', '', start_date, end_date)
        print(data)
        if data.errorcode != 0:
            print(f"读取 {name} 出错: {data.errmsg}")
            continue

        df = data.data
        df['close'] = df['close'].astype(float)

        # 计算日涨跌幅
        df['pct_chg'] = df['close'].pct_change()
        df.dropna(inplace=True)

        # 统计特征
        last_change = df['pct_chg'].iloc[-1]
        mu = df['pct_chg'].mean()
        std = df['pct_chg'].std()

        # 判定门限 (1.5倍标准差)
        upper = mu + 1.5 * std
        lower = mu - 1.5 * std

        is_outlier = last_change > upper or last_change < lower

        report_list.append({
            '资产': name,
            '昨日涨跌幅': f"{last_change * 100:.2f}%",
            '1.5σ上限': f"{upper * 100:.2f}%",
            '1.5σ下限': f"{lower * 100:.2f}%",
            '异常波动': "是" if is_outlier else "否"
        })

    # 整理结果
    final_df = pd.DataFrame(report_list)
    return final_df


# 执行并打印结果
result = get_asset_performance()
print("--- 大类资产表现报告 ---")
print(result)

# 打印异常波动的资产
outliers = result[result['异常波动'] == "是"]
if not outliers.empty:
    print("\n⚠️ 触发1.5倍标准差预警的资产：")
    print(outliers[['资产', '昨日涨跌幅']])
else:
    print("\n昨日各资产波动均在正常范围内。")

# 退出登录
THS_iFinDLogout()