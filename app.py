import streamlit as st
import pandas as pd
import plotly.express as px
import os
from dotenv import load_dotenv
from google import genai
from google.genai import types
from database import product_db
from agent_skills import get_current_datetime, fetch_financial_data

# 加载环境变量
load_dotenv()

# --- 页面全局配置 ---
# 开启 wide 模式以支持 50/50 分屏
st.set_page_config(page_title="衡益1号 投研工作台", layout="wide", page_icon="📈")

# ==========================================
# 极左侧导航栏 (利用 Sidebar 实现竖向切换)
# ==========================================
st.sidebar.title("🏮 工作台")
st.sidebar.caption(f"📂 {os.getcwd()}")
st.sidebar.markdown("---")

# 竖向排列的 Tab 切换
selected_tab = st.sidebar.radio(
    "导航面板",
    [
        "📈 产品看板",
        "🗄️ 数据集",
        "📚 知识库",
        "🛠️ 技能库"
    ],
    label_visibility="collapsed"  # 隐藏标题，让外观更像纯粹的菜单
)

st.sidebar.markdown("---")
st.sidebar.caption("Agent Status: Online 🟢")

# ==========================================
# 核心布局：左右 50/50 分屏
# ==========================================
col_left, col_right = st.columns([1, 1], gap="large")

with col_left:
    # ---------------------------------
    # Tab 1: 产品看板 (带专属控制台)
    # ---------------------------------
    if selected_tab == "📈 产品看板":
        st.title("投资组合总览")

        # --- 专属控制台 ---
        with st.expander("⚙️ 看板设置 (分析区间选择)", expanded=True):
            try:
                df_dates = product_db.select_table("SELECT MIN(date) as min_date, MAX(date) as max_date FROM fund_stats")
                min_db_date = pd.to_datetime(df_dates['min_date'].iloc[0]).date()
                max_db_date = pd.to_datetime(df_dates['max_date'].iloc[0]).date()
            except:
                min_db_date = pd.to_datetime("2026-01-01").date()
                max_db_date = pd.to_datetime("today").date()

            col_d1, col_d2 = st.columns([3, 1])
            with col_d1:
                date_range = st.date_input(
                    "选择回溯区间",
                    value=(min_db_date, max_db_date),
                    min_value=min_db_date,
                    max_value=max_db_date,
                    label_visibility="collapsed"
                )
            with col_d2:
                if st.button("🔄 刷新", use_container_width=True):
                    st.rerun()

        # --- 数据渲染 ---
        if len(date_range) == 2:
            start_date, end_date = date_range
        else:
            start_date, end_date = date_range[0], date_range[0]

        query = f"SELECT * FROM fund_stats WHERE date >= '{start_date}' AND date <= '{end_date}' ORDER BY date ASC"
        df_stats = product_db.select_table(query)

        if not df_stats.empty:
            df_stats['date'] = pd.to_datetime(df_stats['date'])
            latest = df_stats.iloc[-1]

            daily_return_pct = 0.0
            if len(df_stats) > 1:
                prev = df_stats.iloc[-2]
                daily_return_pct = (latest['unit_nav'] / prev['unit_nav'] - 1) * 100

            st.subheader(f"📊 核心指标 ({latest['date'].strftime('%Y-%m-%d')})")
            m1, m2, m3 = st.columns(3)
            m1.metric("单位净值", f"{latest['unit_nav']:.4f}")
            m2.metric("资产净值", f"¥ {latest['net_asset'] / 10000:,.2f} 万")
            m3.metric(
                "区间末日收益",
                f"{daily_return_pct:.2f}%",
                f"{daily_return_pct:.2f}%",
                delta_color="normal" if daily_return_pct >= 0 else "inverse"
            )

            st.markdown("---")
            fig_nav = px.line(df_stats, x='date', y='unit_nav', title="单位净值曲线", template="plotly_white",
                              markers=True)
            st.plotly_chart(fig_nav, use_container_width=True)
        else:
            st.warning(f"⚠️ 区间 {start_date} 至 {end_date} 无净值数据。")

    # ---------------------------------
    # Tab 2: 数据集
    # ---------------------------------
    elif selected_tab == "🗄️ 数据集":
        st.title("底层数据库映射")
        st.caption("这里只展示纯粹的数据集，无须设置日期过滤。")

        st.subheader("1. 每日统计表 (fund_stats)")
        df_stats_all = product_db.select_table("SELECT * FROM fund_stats ORDER BY date DESC LIMIT 100")
        st.dataframe(df_stats_all, use_container_width=True, height=200)

        st.subheader("2. 持仓明细表 (daily_holdings)")
        df_holdings_all = product_db.select_table("SELECT * FROM daily_holdings ORDER BY date DESC LIMIT 300")
        st.dataframe(
            df_holdings_all.style.background_gradient(subset=['daily_pnl'], cmap='RdYlGn'),
            use_container_width=True,
            height=300
        )

    # ---------------------------------
    # Tab 3: 知识库
    # ---------------------------------
    elif selected_tab == "📚 知识库":
        st.title("投研知识库 (RAG)")
        st.caption("准备接入的非结构化数据池：包括研报、宏观政策及会议纪要。")

        mock_data = pd.DataFrame({
            "文档类型": ["宏观研报", "行业深度", "会议纪要", "政策文件", "新闻资讯"],
            "数量": [120, 85, 45, 30, 210]
        })
        fig_kb = px.pie(mock_data, values="数量", names="文档类型", hole=0.4, title="当前知识库文档分布 (预览)")
        st.plotly_chart(fig_kb, use_container_width=True)

    # ---------------------------------
    # Tab 4: 技能库
    # ---------------------------------
    elif selected_tab == "🛠️ 技能库":
        st.title("Agent 技能面板")
        st.caption("当前挂载给大语言模型的可执行工具列表。")

        tools_list = [get_current_datetime, fetch_financial_data]
        for tool in tools_list:
            with st.expander(f"🔧 **{tool.__name__}**", expanded=True):
                st.code(f"def {tool.__name__}():\n    ...", language="python")
                doc = tool.__doc__ or "暂无说明"
                st.markdown(f"**功能说明:**\n{doc.strip()}")

# ==========================================
# 右侧区域：Gemini 对话窗口 (全局保持不变)
# ==========================================
with col_right:
    st.subheader("🤖 投研 Agent")

    if "gemini_client" not in st.session_state:
        st.session_state.gemini_client = genai.Client()

    if "messages" not in st.session_state:
        history_from_db = product_db.load_last_messages(limit=30)
        st.session_state.messages = history_from_db if history_from_db else []
        welcome_text = "欢迎回来，Tian。历史记录已同步。" if history_from_db else "你好！我是你的投研助手。开始我们的第一次分析吧？"
        st.session_state.messages.append({"role": "assistant", "content": welcome_text})

    if "chat_session" not in st.session_state:
        # 正确映射角色：将本地的 assistant 映射为 model
        gemini_history = []
        for m in st.session_state.messages:
            api_role = "model" if m['role'] == "assistant" else "user"
            gemini_history.append(types.Content(role=api_role, parts=[types.Part(text=m['content'])]))

        st.session_state.chat_session = st.session_state.gemini_client.chats.create(
            model="gemini-2.5-flash",
            history=gemini_history,
            config=types.GenerateContentConfig(
                tools=[get_current_datetime, fetch_financial_data],
                temperature=0.2,
                system_instruction="""
                你是一个专业的量化投研助手。你可以使用工具查询客观数据来辅助分析。回答要简明扼要。
                在处理任何与时间相关的查询前，请务必先调用 get_current_datetime 校准当前日期。
                """
            )
        )

    chat_container = st.container(height=650)
    with chat_container:
        for msg in st.session_state.messages:
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])

    if prompt := st.chat_input("询问行情、因子表现或数据查询..."):
        st.session_state.messages.append({"role": "user", "content": prompt})
        product_db.save_chat_message("user", prompt)

        with chat_container:
            with st.chat_message("user"):
                st.markdown(prompt)

            with st.chat_message("assistant"):
                try:
                    with st.spinner("数据检索与思考中..."):
                        response = st.session_state.chat_session.send_message(prompt)
                        ans = response.text
                        st.markdown(ans)

                        st.session_state.messages.append({"role": "assistant", "content": ans})
                        product_db.save_chat_message("assistant", ans)
                except Exception as e:
                    st.error(f"API 调用出错: {e}")