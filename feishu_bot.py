import os
import requests
import json
from fastapi import FastAPI, Request
from dotenv import load_dotenv

import google.genai as genai
from google.genai import types

# 引入已编写的核心模块和 Agent 技能
from core.database import product_db
from skills.agent_skills import get_current_datetime, fetch_financial_data, scrape_and_summarize_report

# 加载 .env 环境变量
load_dotenv()

app = FastAPI(title="投研 Agent 飞书机器人服务")

# 飞书机器人配置，需在 .env 文件中补充
FEISHU_APP_ID = os.getenv("FEISHU_APP_ID", "")
FEISHU_APP_SECRET = os.getenv("FEISHU_APP_SECRET", "")
FEISHU_VERIFICATION_TOKEN = os.getenv("FEISHU_VERIFICATION_TOKEN", "")

# 初始化 Gemini 模型客户端
gemini_client = genai.Client()

def get_tenant_access_token():
    """获取飞书接口调用的全局鉴权 Token"""
    if not FEISHU_APP_ID or not FEISHU_APP_SECRET:
        print("⚠️ 缺少 FEISHU_APP_ID 或 FEISHU_APP_SECRET 环境变量！")
        return None
        
    url = "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal"
    headers = {"Content-Type": "application/json"}
    body = {
        "app_id": FEISHU_APP_ID,
        "app_secret": FEISHU_APP_SECRET
    }
    response = requests.post(url, headers=headers, json=body)
    data = response.json()
    return data.get("tenant_access_token")

def reply_feishu_message(message_id: str, text: str):
    """向飞书特定的消息或聊天发送回复"""
    token = get_tenant_access_token()
    if not token:
        return
        
    url = f"https://open.feishu.cn/open-apis/im/v1/messages/{message_id}/reply"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json"
    }
    
    # 构建纯文本格式的回复内容
    body = {
        "content": json.dumps({"text": text}),
        "msg_type": "text"
    }
    response = requests.post(url, headers=headers, json=body)
    if response.status_code != 200 or response.json().get("code") != 0:
        print(f"⚠️ 回复消息失败: {response.text}")

@app.post("/webhook/event")
async def feishu_webhook(request: Request):
    """接收飞书服务器发送的事件回调"""
    payload = await request.json()

    # 1. 应对飞书配置 Webhook 地址时的安全验证 (Challenge 确认)
    if "challenge" in payload:
        return {"challenge": payload["challenge"]}

    # 2. 处理接收到的消息事件 v2.0
    # 判断是否为接收到新消息的事件
    if "header" in payload and payload["header"]["event_type"] == "im.message.receive_v1":
        event = payload["event"]
        msg_type = event["message"]["message_type"]
        
        # 只处理纯文本消息
        if msg_type == "text":
            content_str = event["message"]["content"]
            content_dict = json.loads(content_str)
            user_text = content_dict.get("text", "")
            message_id = event["message"]["message_id"]
            
            print(f"📥 收到飞书消息: {user_text}")

            # 实例化大模型会话 (因为这是后台无状态响应，每次收到消息重新创建临时会话)
            # 在复杂场景下，你可以在本地按用户 open_id 挂载并持久化其专有的聊天 History
            chat_session = gemini_client.chats.create(
                model="gemini-2.5-flash",
                config=types.GenerateContentConfig(
                    tools=[get_current_datetime, fetch_financial_data, scrape_and_summarize_report],
                    temperature=0.2,
                    system_instruction=(
                        "你是一个具备高阶数据查询能力的顶尖量化助理(接入于飞书内部)。\n"
                        "请直接作答，使用规范的 Markdown 格式排版以适应飞书聊天界面。\n"
                        "处理时间问题前，请务必调用 get_current_datetime。"
                    )
                )
            )
            
            try:
                # 给大模型发送用户输入，触发各类 Agent 技能
                bot_response = chat_session.send_message(user_text)
                print(f"📤 发送回复: {bot_response.text[:50]}...")
                # 回复到飞书界面
                reply_feishu_message(message_id, bot_response.text)
            except Exception as e:
                error_msg = f"⚠️ Agent 后台处理异常: {str(e)}"
                print(error_msg)
                reply_feishu_message(message_id, error_msg)

    return {"status": "ok"}

if __name__ == "__main__":
    import uvicorn
    # 本地启动测试服务器
    print("🚀 正在启动飞书机器人后台服务... 可以通过内网穿透工具暴露 8080 端口使用。")
    uvicorn.run(app, host="0.0.0.0", port=8080)
