from google import genai
from google.genai import types
import ifind_html
from ifind_html import get_ifind_history_data, refresh_ifind_token  # 导入你写好的 iFind 接口
from datetime import datetime, date


def get_current_datetime() -> str:
    """
    获取当前的精确日期和时间。
    当用户提到“今天”、“现在”、“本周”、“上周”、“最近一个月”或“今年”等具有时效性的词汇，
    或者需要计算相对日期范围时，必须先调用此函数以获取基准时间。

    Returns:
        str: 当前日期时间，格式为 'YYYY-MM-DD HH:MM:SS'
    """
    # 打印日志，方便你在终端观察 Agent 是否在“看表”
    current_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    print(f"⏰ Agent 正在校准时间: {current_time}")
    return current_time


def fetch_financial_data(ticker: str, start_date: str, end_date: str) -> str:
    """
    获取指定金融资产的每日收盘价。
    常用代码参考：沪深300='000300.SH', 中证500='000905.SH', 上证指数='000001.SH'。

    Args:
        ticker: 资产代码，必须符合 iFind 格式 (如 '000905.SH')
        start_date: 开始日期 'YYYY-MM-DD'
        end_date: 结束日期 'YYYY-MM-DD'
    """
    try:
        # --- 自动补救 Token ---
        # 如果 Token 为空，尝试重新获取一次
        if not getattr(ifind_html, 'access_token', None):
            print("🔑 检测到 Token 为空，正在尝试初始化...")
            ifind_html.access_token = refresh_ifind_token()

        print(f"🤖 Agent 动作: 正在查询 {ticker} ({start_date} 至 {end_date})")

        df = get_ifind_history_data(
            codes=ticker,
            indicators=['close'],
            start_date=start_date,
            end_date=end_date
        )

        if df is None or df.empty:
            return f"❌ 未能获取到 {ticker} 的数据。请确认代码是否正确，或该时段是否有交易。"

        # 确保列名存在
        if 'time' in df.columns and 'close' in df.columns:
            res_df = df[['time', 'close']].tail(15)
            return res_df.to_markdown(index=False)
        else:
            return f"⚠️ 接口返回数据格式异常，列名不匹配。返回列为: {df.columns.tolist()}"

    except Exception as e:
        # 将错误信息返回给 Agent，它会直接显示在 UI 上，方便你定位
        return f"🚨 工具内部报错: {str(e)}"


# print(fetch_financial_data("000905.SH", "2026-03-02", "2026-03-06"))

import requests
from bs4 import BeautifulSoup

def scrape_and_summarize_report(url: str) -> str:
    """
    当用户提供了一篇外资行研报、新闻或文章网页链接时使用此工具。
    工具将抓取该外部网页内容，提取核心正文，调用 LLM 进行一句话核心结论提炼，并将结果永久保存到知识库数据库(research_kb)中。

    Args:
        url: 需要抓取和总结的网页链接 (例如: https://...)
        
    Returns:
        反馈信息，包含成功/失败状态以及提炼出的核心结论文案。
    """
    print(f"🕸️ Agent 动作: 正在抓取页面: {url}")
    try:
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'}
        response = requests.get(url, headers=headers, timeout=10)
        response.raise_for_status()
        
        # 使用 BeautifulSoup 提取正文文本
        soup = BeautifulSoup(response.text, 'html.parser')
        paragraphs = soup.find_all('p')
        text = " ".join([p.get_text(strip=True) for p in paragraphs if p.get_text(strip=True)])
        
        if len(text) < 50:
            return f"⚠️ 抓取失败或内容过短(可能遭遇反爬拦截)：\n页面 {url} 没有提取到充足的正文。"
            
        text = text[:8000] # 防御性截断，避免超出 Token 限制
        
        print("🧠 Agent 动作: 正在提炼正文...")
        client = genai.Client()
        prompt = f"请将以下外发研报或报告正文文本内容提炼为精简的“一句话中文核心结论”，直接输出该结论，不要有其他寒暄用语，不要超过50个字：\n\n{text}"
        summary_response = client.models.generate_content(
            model='gemini-2.5-flash',
            contents=prompt,
        )
        summary = summary_response.text.strip()
        
        # 写入知识库
        from core.database import AgentDB
        db = AgentDB()
        db.insert_knowledge(url, summary)
        
        return f"✅ 成功抓取网页 {url}。核心结论为：'{summary}'。\n\n该记录已写入系统永久知识库。"
    except Exception as e:
        return f"🚨 抓取或总结期间发生错误: {str(e)}"