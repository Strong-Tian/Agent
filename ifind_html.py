import requests
import pandas as pd
import json


REFRESH_TOKEN = "eyJzaWduX3RpbWUiOiIyMDI2LTAzLTA2IDEzOjE5OjM2In0=.eyJ1aWQiOiI2MDE3OTEyMTciLCJ1c2VyIjp7ImFjY2Vzc1Rva2VuIjoiZGU4M2UzNjM3YzhhM2FkZGNlYTYyZDZlYjNhYTUwODQyYTExYzUxZC5zaWduc19OakF4TnpreE1qRTMiLCJhY2Nlc3NUb2tlbkV4cGlyZWRUaW1lIjoiMjAyNi0wMy0wNiAxMzoxOTozNiIsImFjY291bnQiOiJzd2h5OTAxIiwiYXV0aFVzZXJJbmZvIjp7ImNzaSI6dHJ1ZX0sImNvZGVDU0kiOltdLCJjb2RlWnpBdXRoIjpbIjIyIiwiMjMiLCIyNCIsIjI1IiwiMjYiLCIyNyIsIjI4IiwiMjkiLCIzMCIsIjMxIiwiMTAiLCIxMSIsIjE2IiwiMTgiLCIxOSIsIjEiLCIyIiwiMyIsIjQiLCI1IiwiNiIsIjciLCI4IiwiMjAiLCIyMSJdLCJoYXNBSVByZWRpY3QiOmZhbHNlLCJoYXNBSVRhbGsiOmZhbHNlLCJoYXNDSUNDIjpmYWxzZSwiaGFzQ1NJIjp0cnVlLCJoYXNFdmVudERyaXZlIjpmYWxzZSwiaGFzRlRTRSI6ZmFsc2UsImhhc0Zhc3QiOmZhbHNlLCJoYXNGdW5kVmFsdWF0aW9uIjpmYWxzZSwiaGFzSEsiOnRydWUsImhhc0xNRSI6ZmFsc2UsImhhc0xldmVsMiI6ZmFsc2UsImhhc1JlYWxDTUUiOmZhbHNlLCJoYXNUcmFuc2ZlciI6ZmFsc2UsImhhc1VTIjpmYWxzZSwiaGFzVVNBSW5kZXgiOmZhbHNlLCJoYXNVU0RFQlQiOmZhbHNlLCJtYXJrZXRBdXRoIjp7IkRDRSI6ZmFsc2V9LCJtYXhPbkxpbmUiOjEsIm5vRGlzayI6ZmFsc2UsInByb2R1Y3RUeXBlIjoiU1VQRVJDT01NQU5EUFJPRFVDVCIsInJlZnJlc2hUb2tlbkV4cGlyZWRUaW1lIjoiMjAyNi0wMy0yOCAxNTo0MTozMiIsInNlc3NzaW9uIjoiYjg0NzBmYzE2MGE1Y2EwNzliOTk5NTMwMzExYjVmYzEiLCJzaWRJbmZvIjp7NjQ6IjExMTExMTExMTExMTExMTExMTExMTExMSIsMToiMTAxIiwyOiIxIiw2NzoiMTAxMTExMTExMTExMTExMTExMTExMTExIiwzOiIxIiw2OToiMTExMTExMTExMTExMTExMTExMTExMTExMSIsNToiMSIsNjoiMSIsNzE6IjExMTExMTExMTExMTExMTExMTExMTEwMCIsNzoiMTExMTExMTExMTEiLDg6IjAwMDAwMDAwMDAwMDAwMDAwMDAwMDAxIiwxMzg6IjExMTExMTExMTExMTExMTExMTExMTExMTEiLDEzOToiMTExMTExMTExMTExMTExMTExMTExMTExMSIsMTQwOiIxMTExMTExMTExMTExMTExMTExMTExMTExIiwxNDE6IjExMTExMTExMTExMTExMTExMTExMTExMTEiLDE0MjoiMTExMTExMTExMTExMTExMTExMTExMTExMSIsMTQzOiIxMSIsODA6IjExMTExMTExMTExMTExMTExMTExMTExMSIsODE6IjExMTExMTExMTExMTExMTExMTExMTExMSIsODI6IjExMTExMTExMTExMTExMTExMTExMDExMCIsODM6IjExMTExMTExMTExMTExMTExMTAwMDAwMCIsODU6IjAxMTExMTExMTExMTExMTExMTExMTExMSIsODc6IjExMTExMTExMDAxMTExMTAxMTExMTExMSIsODk6IjExMTExMTExMDExMDEwMDAwMDAwMTExMSIsOTA6IjExMTExMDExMTExMTExMTExMDAwMTExMTEwIiw5MzoiMTExMTExMTExMTExMTExMTEwMDAwMTExMSIsOTQ6IjExMTExMTExMTExMTExMTExMTExMTExMTEiLDk2OiIxMTExMTExMTExMTExMTExMTExMTExMTExIiw5OToiMTAwIiwxMDA6IjExMTEwMTExMTExMTExMTExMTAiLDEwMjoiMSIsNDQ6IjExIiwxMDk6IjEiLDUzOiIxMTExMTExMTExMTExMTExMTExMTExMTEiLDU0OiIxMTAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMCIsNTc6IjAwMDAwMDAwMDAwMDAwMDAwMDAwMTAwMDAwMDAwIiw2MjoiMTExMTExMTExMTExMTExMTExMTExMTExIiw2MzoiMTExMTExMTExMTExMTExMTExMTExMTExIn0sInRpbWVzdGFtcCI6IjE3NzI3NzQzNzY3MzgiLCJ0cmFuc0F1dGgiOmZhbHNlLCJ0dGxWYWx1ZSI6MCwidWlkIjoiNjAxNzkxMjE3IiwidXNlclR5cGUiOiJGUkVFSUFMIiwid2lmaW5kTGltaXRNYXAiOnt9fX0=.B8366D90AB8810487DC149C731809BF4E88B3214B4BB4C9D237F602EC0345593"

def refresh_ifind_token(force_new=False):
    """
    使用 refresh_token 获取或强制更新 access_token

    :param force_new: True表示强制生成新Token，False表示获取当前仍有效的Token
    :return: str (新的 access_token) 或 None
    """
    if force_new:
        # 获取新 token (注意：会使得旧 token 失效)
        url = 'https://quantapi.51ifind.com/api/v1/update_access_token'
    else:
        # 获取当前仍有效的 token
        url = 'https://quantapi.51ifind.com/api/v1/get_access_token'

    headers = {
        "Content-Type": "application/json",
        "refresh_token": REFRESH_TOKEN
    }

    try:
        response = requests.post(url=url, headers=headers)
        response.raise_for_status()
        res_json = response.json()

        if res_json.get('errorcode') == 0:
            access_token = res_json['data']['access_token']
            print(f"✅ Token 获取成功 (是否强制刷新: {force_new})")
            return access_token
        else:
            print(f"❌ Token 刷新失败! 错误码: {res_json.get('errorcode')}, 信息: {res_json.get('errmsg')}")
            return None

    except Exception as e:
        print(f"❌ 网络请求异常: {e}")
        return None


def get_ifind_history_data(codes, indicators, start_date, end_date,
                           interval='D', cps='1', fill='Previous', **kwargs):
    """
    通用 iFind 历史行情获取函数

    :param codes: str 或 list, 证券代码，如 '000300.SH' 或 ['000300.SH', 'CBA00101.CS']
    :param indicators: str 或 list, 指标名称，如 'open,close' 或 ['open', 'close']
    :param start_date: str, 开始日期 'YYYY-MM-DD'
    :param end_date: str, 结束日期 'YYYY-MM-DD'
    :param interval: str, 频率 'D'-日, 'W'-周, 'M'-月 (默认 'D')
    :param cps: str, 复权方式 '1'-不复权, '2'-前复权, '3'-后复权 (默认 '1')
    :param fill: str, 空值处理 'Previous'-沿用前值, 'Blank'-空值 (默认 'Previous')
    :param kwargs: 接受其他 functionpara 参数，如 'Currency' 等
    :return: pd.DataFrame 包含所有标的和指标的数据
    """

    url = "https://quantapi.51ifind.com/api/v1/cmd_history_quotation"

    # 构建请求头 [cite: 819]
    headers = {
        "Content-Type": "application/json",
        "access_token": access_token
    }

    # 格式化列表参数为逗号分隔的字符串 [cite: 892]
    if isinstance(codes, list):
        codes = ",".join(codes)
    if isinstance(indicators, list):
        indicators = ",".join(indicators)

    # 构建 functionpara 字典 [cite: 899]
    functionpara = {
        "Interval": interval,
        "CPS": str(cps),
        "Fill": fill
    }
    functionpara.update(kwargs)  # 合并额外参数

    # 构建请求体 payload [cite: 892]
    payload = {
        "codes": codes,
        "indicators": indicators,
        "startdate": start_date,
        "enddate": end_date,
        "functionpara": functionpara
    }

    # 发送 POST 请求 [cite: 818]
    try:
        response = requests.post(url, json=payload, headers=headers)
        response.raise_for_status()
        res_data = response.json()
    except Exception as e:
        print(f"HTTP 请求失败: {e}")
        return pd.DataFrame()

    # 错误码拦截 [cite: 897]
    errorcode = res_data.get('errorcode')
    if errorcode != 0:
        print(f"iFind API 报错! 错误码: {errorcode}, 信息: {res_data.get('errmsg')}")
        return pd.DataFrame()

    # 解析 tables 结构体转换为 DataFrame [cite: 897]
    df_list = []
    tables = res_data.get('tables', [])

    for item in tables:
        code = item.get('thscode')
        time_series = item.get('time', [])
        table_data = item.get('table', {})

        # 构建当前标的的数据字典
        tmp_dict = {'time': time_series, 'thscode': code}
        tmp_dict.update(table_data)

        # 转换为 DataFrame 并添加至列表
        df_list.append(pd.DataFrame(tmp_dict))

    if df_list:
        # 纵向合并所有标的的数据
        final_df = pd.concat(df_list, ignore_index=True)
        # 将日期转换为 datetime 类型
        final_df['time'] = pd.to_datetime(final_df['time'])
        return final_df

    return pd.DataFrame()


def get_ifind_calendar(exchange, start_date, end_date):
    """
    通过 iFind HTTP API 获取指定交易所的交易日历

    :param exchange: str, 交易所代码 (例如: '212001'代表上交所, '212100'代表深交所, '212020001'代表中金所)
    :param start_date: str, 开始日期 'YYYY-MM-DD'
    :param end_date: str, 结束日期 'YYYY-MM-DD'
    :return: list of pd.Timestamp, 交易日列表
    """
    url = "https://quantapi.51ifind.com/api/v1/get_trade_dates"  #

    headers = {
        "Content-Type": "application/json",
        "access_token": access_token
    }

    # 构造请求体，参数严格遵循 iFind API 手册规范
    payload = {
        "marketcode": str(exchange),
        "startdate": start_date,
        "enddate": end_date,
        "functionpara": {
            "mode": "1",  # 1: 查询区间日期
            "dateType": "0",  # 0: 交易日
            "period": "D",  # D: 日频
            "dateFormat": "0"  # 0: YYYY-MM-DD
        }
    }

    try:
        response = requests.post(url, json=payload, headers=headers)
        response.raise_for_status()
        res_data = response.json()

        if res_data.get('errorcode') == 0:  #
            # 解析日期数据
            # iFind API 通常将日期序列放在 'time' 字段或 tables[0]['time'] 中
            if 'time' in res_data:
                dates = res_data['time']
            elif 'tables' in res_data and isinstance(res_data['tables'], list) and 'time' in res_data['tables'][0]:
                dates = res_data['tables'][0]['time']
            elif 'tables' in res_data and isinstance(res_data['tables'], dict) and 'time' in res_data['tables']:
                dates = res_data['tables']['time']
            else:
                print("未能解析日期数据结构，原始返回:", res_data)
                return []

            # 转换为 pandas Timestamp 列表方便后续处理
            return pd.to_datetime(dates).tolist()

        else:
            print(f"获取日历失败! 错误码: {res_data.get('errorcode')}, 信息: {res_data.get('errmsg')}")  #
            return []

    except Exception as e:
        print(f"HTTP 请求异常: {e}")
        return []


def test_get_ifind_calendar():
    # '212001' 为上交所代码，通常作为A股交易日历的基准
    trading_days = get_ifind_calendar("212001", "2026-02-01", "2026-03-01")
    print(trading_days)


access_token = refresh_ifind_token()
