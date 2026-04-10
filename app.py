import streamlit as st
import pandas as pd
import os
from dotenv import load_dotenv
from google import genai
from google.genai import types

from core.database import product_db
from skills.agent_skills import get_current_datetime, fetch_financial_data, scrape_and_summarize_report

# 加载环境变量
load_dotenv()

# --- 页面全局配置 ---
st.set_page_config(page_title="AI 投研助手", layout="centered", page_icon="🤖")

# --- 定制化 CSS ---
st.markdown("""
<style>
/* 整个页面的背景和字体优化 */
.stApp {
    font-family: 'Inter', 'Roboto', sans-serif;
    background-color: #f8f9fa;
}

/* 顶部标题样式 */
h1 {
    color: #1a1a1a;
    font-weight: 700;
    text-align: center;
    background: -webkit-linear-gradient(45deg, #1f4037, #99f2c8); /* 柔和的高层级金融感渐变 */
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
    padding-bottom: 5px;
}

/* 副标题居中拉宽 */
[data-testid="stCaptionContainer"] {
    text-align: center;
    font-size: 1.1rem;
    margin-bottom: 30px;
    color: #6c757d;
}

/* 聊天消息气泡样式增强：玻璃拟物化与投影 */
[data-testid="stChatMessage"] {
    background-color: #ffffff;
    border-radius: 12px;
    padding: 10px 15px;
    box-shadow: 0 4px 12px rgba(0,0,0,0.03);
    margin-bottom: 12px;
    border: 1px solid rgba(0,0,0,0.02);
    transition: transform 0.2s ease-in-out;
}
[data-testid="stChatMessage"]:hover {
    transform: translateY(-2px);
}

/* 输入框底部装饰 */
[data-testid="stChatInput"] {
    box-shadow: 0 -4px 12px rgba(0,0,0,0.03) !important;
    border-radius: 12px !important;
}

/* 隐藏无关侧边栏的折叠按钮，实现真正的满屏或者居中沉浸 */
[data-testid="collapsedControl"] {
    display: none;
}
</style>
""", unsafe_allow_html=True)

st.title("🤖 智能投研 Agent")
st.caption("我是你的金融投研助手。我可以随时调用技能库为你查询客观数据并协助投研。")

# ==========================================
# 状态初始化
# ==========================================
if "gemini_client" not in st.session_state:
    st.session_state.gemini_client = genai.Client()

if "messages" not in st.session_state:
    st.session_state.messages = []
    # 安全地尝试从数据库加载最近的历史记录
    try:
        history_from_db = product_db.load_last_messages(limit=30)
        if history_from_db:
            st.session_state.messages = history_from_db
    except Exception:
        pass # 如果数据库没建表或出问题，默默忽略，不阻塞UI渲染

    # 初始化打招呼
    if not st.session_state.messages:
        welcome_text = "你好！我是你的专属投研助手。你可以问我市场行情，或是让我帮忙进行数据查询和整理。\n\n**建议的问题:** \n- 查询上证指数今日的行情数据 \n- 总结最近的金融动态"
        st.session_state.messages.append({"role": "assistant", "content": welcome_text})

if "chat_session" not in st.session_state:
    # 映射角色：将本地的历史记录映射为 API 格式
    gemini_history = []
    
    # 构建 API 期待的历史记录（抛弃系统默认提示语句避免API报错）
    for m in st.session_state.messages:
        if m['content'].startswith("你好！我是你的专属投研助手"):
            continue
        api_role = "model" if m['role'] == "assistant" else "user"
        gemini_history.append(types.Content(role=api_role, parts=[types.Part(text=m['content'])]))

    st.session_state.chat_session = st.session_state.gemini_client.chats.create(
        model="gemini-2.5-flash",
        history=gemini_history,
        config=types.GenerateContentConfig(
            tools=[get_current_datetime, fetch_financial_data, scrape_and_summarize_report],
            temperature=0.2,
            system_instruction=(
                "你是一个具备高阶数据查询能力的顶尖量化投研助手。\n"
                "你可以通过工具查询市场行情数据辅助作答。\n"
                "回答要求：极其专业、简明扼要、排版工整漂亮（多使用Markdown的加粗、列表）。\n"
                "规则：处理时间相关问题时，务必先调用 get_current_datetime 工具以获取当下的精确时间。\n"
            )
        )
    )

# ==========================================
# 渲染聊天记录
# ==========================================
chat_container = st.container()
with chat_container:
    for msg in st.session_state.messages:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

# ==========================================
# 处理用户输入
# ==========================================
if prompt := st.chat_input("询问行情、因子表现或数据查询..."):
    # 1. 打印用户问题
    st.session_state.messages.append({"role": "user", "content": prompt})
    try:
        product_db.save_chat_message("user", prompt)
    except Exception:
        pass
        
    with st.chat_message("user"):
        st.markdown(prompt)

    # 2. 调用大模型并展示回复
    with st.chat_message("assistant"):
        try:
            with st.spinner("思考与检索数据中..."):
                response = st.session_state.chat_session.send_message(prompt)
                ans = response.text
                st.markdown(ans)
                
                st.session_state.messages.append({"role": "assistant", "content": ans})
                try:
                    product_db.save_chat_message("assistant", ans)
                except Exception:
                    pass
        except Exception as e:
            error_msg = f"API 调用出错或超时: {str(e)}"
            st.error(error_msg)
            # 保存错误信息至 session (供调试)
            st.session_state.messages.append({"role": "assistant", "content": f"⚠️ 系统异常: {error_msg}"})