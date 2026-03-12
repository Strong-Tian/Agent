import os.path
import re
import numpy as np
from core.database import *


def clean_ticker(ticker):
    """清理估值表中的分级资产代码，例如：'3102.41.01.LH2605 DCE' -> 'LH2605 DCE'"""
    if pd.isna(ticker): return ""
    return str(ticker).split('.')[-1].strip()


def clean_attr_ticker(ticker):
    if pd.isna(ticker): return ""
    t = str(ticker).strip()
    # Match SANB54BXN-SBHY97 OTC -> ANB54B
    if t.endswith('XN-SBHY97 OTC'):
        return t[-19:-13] + " OTC"  # Removing 'S' at the start and 'XN-SBHY97 OTC' at the end
    return t


def get_asset_type_and_class(s: pd.Series):
    val, ticker = s.values
    if isinstance(val, str): # val 不是 nan
        # 当日收盘仍有的持仓
        vals = str(val).split('.')
        if vals[0] == "1105":
            asset_type = "公募基金"
            # 假设OTC公募基金都是债权类，i.e.货币基金
            if vals[-1][-3:] == "OTC":
                asset_class = "债券"
            # 假设场内公募基金都是权益类，i.e. ETF基金
            else:
                asset_class = "权益"
        elif vals[0] == "1108":
            asset_type = "私募基金"
            asset_class = "其他"
        elif vals[0] == "1202":
            asset_type = "回购"
            asset_class = "债券"
        elif vals[0] == "3102":
            asset_type = "期货期权"
            ticker = vals[-1]
            exchange = str(ticker).split(' ')[-1].strip()
            if exchange in ["SQ", "SC", "DCE", "CZC", "GEX"]:
                asset_class = "商品"
            elif ticker[:2] in ["IH", "IF", "IC", "IM"]:
                asset_class = "权益"
            else:
                asset_class = "债券"
        else:
            raise NotImplemented(f"输入资产代码{val}上不支持")
    else:
        # 当日平仓的持仓
        vals = str(ticker).split(' ')
        if vals[1] == "OTC":
            # 场外基金
            pattern = r'^\d{6}$' # 6位数字
            if re.fullmatch(pattern, vals[0]):
                asset_class = "债券"
                asset_type = "公募基金"
            else:
                asset_class = "其他"
                asset_type = "私募基金"
        elif vals[1] in ["SH", "SZ"]:
            # 证券交易所
            if vals[0] in ["204001", "204002"]:
                asset_type = "回购"
                asset_class = "债券"
            else:
                asset_class = "权益"
                asset_type = "公募基金"
        else:
            # 期货交易所
            asset_type = "期货期权"
            if vals[1] == "CFX": # 中金所
                if vals[0][:2] in ["IH", "IF", "IC", "IM"]:
                    asset_class = "权益"
                else:
                    asset_class = "债券"
            else:
                asset_class = "商品"

    return asset_type, asset_class


def process_daily_data(report_date: pd.Timestamp, product_name: str):
    # ---------------------------------------------------------
    # 1. 动态寻找估值表中的关键指标 (净值、单位净值等)
    # ---------------------------------------------------------
    # 为了兼容 .xls 和 .csv，直接使用 pandas 读取前部分数据
    valuation_path = os.path.join(
        DATA_DIR,
        product_name,
        "valuation_table",
        f"{product_prefix_map[product_name]}_资产估值表_{report_date.strftime('%Y%m%d')}_4级.xls")
    if os.path.exists(valuation_path):
        df_raw = pd.read_excel(valuation_path, header=None)
    else:
        print(f"{report_date}的估值文件不存在，跳过该日期。")
        return

    net_asset, unit_nav, nav = 0.0, 0.0, 0.0
    header_idx = None

    # 遍历寻找日期、净值指标以及持仓表头的起始行
    for i, row in df_raw.iterrows():
        col0 = str(row[0]).strip()

        # 找表头起始行
        if col0 == '科目代码' and header_idx is None:
            header_idx = i

        # 找统计指标
        if col0 == '资产净值':
            # 兼容：如果本币列(11)为空，则取原币列(10)
            net_asset = float(row[11]) if pd.notna(row[11]) else float(row[10])
        elif col0 == '今日单位净值':
            unit_nav = float(str(row[1]).replace('%', ''))
        elif col0 == '累计单位净值':
            nav = float(str(row[1]).replace('%', ''))

    # ---------------------------------------------------------
    # 2. 读取并清洗估值表持仓明细
    # ---------------------------------------------------------
    # 从找到的“科目代码”那一行开始真正读取数据表
    df_val = pd.read_excel(valuation_path, skiprows=header_idx) if valuation_path.endswith(
        ('.xls', '.xlsx')) else pd.read_csv(valuation_path, skiprows=header_idx)

    # 获取需要的数据列 (使用 iloc 索引以避免表头层级名字变动带来的报错)
    df_val = df_val[df_val['科目代码'].astype(str).str.count(r'\.') == 3]
    # 提取第三位是01的行，02对于期货是冲抵需要剔除
    df_val = df_val[df_val['科目代码'].astype(str).str.split('.').str[2] == '01']
    # 剔除结算备付金 1021，应收股利 1203，应付税费 2221， 清算资金往来 3003
    df_val = df_val[~(df_val['科目代码'].astype(str).str[:4].isin(["1021", "1203", "2221", "3003"]))]

    df_val['ticker'] = df_val["科目代码"].apply(clean_ticker)
    df_val['name'] = df_val["科目名称"]

    # 第10列是市值(原币)，第11列是市值(本币)，第12列是市值占比
    df_val['market_value'] = pd.to_numeric(df_val.iloc[:, 11], errors='coerce').fillna(
        pd.to_numeric(df_val.iloc[:, 10], errors='coerce'))
    df_val['long_short'] = df_val['market_value'].apply(lambda x: 'LONG' if x > 0 else 'SHORT')
    df_val['weight'] = pd.to_numeric(df_val.iloc[:, 12], errors='coerce')
    df_val['item_code'] = df_val["科目代码"]

    # ---------------------------------------------------------
    # 3. 读取衡益归因文件并转换 Excel 日期
    # ---------------------------------------------------------

    # 尝试筛选当天的归因数据
    attr_for_date = df_attr[df_attr['date_obj'] == report_date]

    # 【容错处理】如果估值表和归因表日期不匹配（就像你上传的这两个示例），使用归因表中最新的一天
    if attr_for_date.empty:
        raise RuntimeError("归因数据缺失，请补充归因数据后再处理。")

    attr_for_date = attr_for_date.rename(columns={
        '资产代码': 'ticker_attr',
        '净利润': 'daily_pnl',
    })
    attr_for_date['ticker'] = attr_for_date['ticker_attr'].apply(clean_attr_ticker)

    # ---------------------------------------------------------
    # 4. 双表精准 Merge (合并)
    # ---------------------------------------------------------
    merged_df = pd.merge(
        df_val[['科目代码', 'ticker', 'name', 'long_short', 'market_value', 'weight']],
        attr_for_date[['ticker', 'daily_pnl']],
        on='ticker',
        how='right'
    )
    merged_df[['asset_type', 'asset_class']] = merged_df[["科目代码", "ticker"]].apply(get_asset_type_and_class, axis=1).apply(pd.Series)

    # 期货、期权资产可能同一天同一个标的同时存在多空头寸，pnl假设记在第一次出现处（多头处）
    merged_df.loc[merged_df.groupby('ticker').cumcount() > 0, 'daily_pnl'] = 0

    merged_df['date'] = report_date.strftime('%Y-%m-%d')

    # ---------------------------------------------------------
    # 5. 写入 SQLite 数据库
    # ---------------------------------------------------------

    # 5.1 写入每日整体面指标
    stats_data = pd.DataFrame([{
        'date': report_date,
        'nav': nav,
        'unit_nav': unit_nav,
        'net_asset': net_asset
    }])
    product_db.upsert_to_sqlite(stats_data, f'{product_name}_fund_stats')

    # 5.2 写入持仓和归因明细
    holdings_to_save = merged_df[['date', 'ticker',  'long_short', 'name', 'market_value', 'weight', 'daily_pnl', 'asset_class', 'asset_type']]
    product_db.upsert_to_sqlite(holdings_to_save, f'{product_name}_daily_holdings')

    print(f"✅ 成功导入 {report_date} 数据：")
    print(f"   - 资产净值: {net_asset:,.2f}")
    print(f"   - 单位净值: {unit_nav}")
    print(f"   - 入库持仓明细: {len(holdings_to_save)} 条")


def upsert_valuation_tables():
    for trading_date in all_trading_dates:
        process_daily_data(report_date=trading_date, product_name="hengyi")


product_prefix_map = {
    "hengyi": "SBHY97_易方达资产衡益1号集合资产管理计划",
}

product_name = "hengyi"
attribution_path = "衡益归因.xlsx"
df_attr = pd.read_excel(os.path.join(DATA_DIR, product_name, attribution_path))

df_attr['date_obj'] = pd.to_datetime('1899-12-30') + pd.to_timedelta(
    pd.to_numeric(df_attr['日期'], errors='coerce'), unit='D')
df_attr['date_str'] = df_attr['date_obj'].dt.strftime('%Y-%m-%d')

# 估值表数据的处理，填充 daily_holding, fund_stats 两张表
all_trading_dates = df_attr['date_obj'].unique().tolist()

# process_daily_data(pd.Timestamp("2026-03-03"), product_name="hengyi")