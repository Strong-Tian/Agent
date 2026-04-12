import imaplib
import email
import os.path
import sys
import re
from email.header import decode_header
from dotenv import load_dotenv
from core.dateutils import *
from core.config import *
import pandas as pd


load_dotenv()  # 读取 .env 文件中的变量到环境变量

# ==================== 配置区域 ====================
IMAP_SERVER = os.getenv('IMAP_SERVER')          # IMAP服务器地址，例如 imap.163.com
EMAIL_ACCOUNT = os.getenv('EMAIL_ACCOUNT')  # 邮箱账号
PASSWORD = os.getenv('PASSWORD')             # 邮箱密码（或授权码）


# ==================== 核心功能 ====================


def decode_mime_str(encoded_str):
    """解码MIME编码的字符串（如主题、发件人）"""
    decoded_parts = decode_header(encoded_str)
    result = []
    for part, charset in decoded_parts:
        if isinstance(part, bytes):
            charset = charset or 'utf-8'
            try:
                result.append(part.decode(charset))
            except (LookupError, UnicodeDecodeError):
                result.append(part.decode('utf-8', errors='replace'))
        else:
            result.append(part)
    return ''.join(result)


def save_attachment(part, download_dir, msg_id, counter):
    """
    保存邮件中的附件
    :param part: email.message.Message 对象，代表邮件的一个部分
    :param download_dir: 保存附件的目录
    :param msg_id: 邮件ID（用于日志）
    :param counter: 附件计数器，避免重名
    """
    filename = part.get_filename()
    if filename:
        # 解码文件名（可能包含编码）
        filename = decode_mime_str(filename)
        # 清理文件名中的非法字符
        filename = "".join(c for c in filename if c.isalnum() or c in (' ', '.', '_', '-')).rstrip()
        if not filename:
            filename = f'attachment_{counter}'
    else:
        # 没有文件名时，根据Content-Type生成一个
        content_type = part.get_content_type()
        ext = '.bin'
        if content_type == 'application/pdf':
            ext = '.pdf'
        elif content_type.startswith('image/'):
            ext = '.' + content_type.split('/')[-1]
        filename = f'attachment_{counter}{ext}'

    # 确保目录存在
    os.makedirs(download_dir, exist_ok=True)

    filepath = os.path.join(download_dir, filename)
    # 如果文件已存在，则在文件名后加数字
    base, ext = os.path.splitext(filepath)
    idx = 1
    while os.path.exists(filepath):
        filepath = f"{base}_{idx}{ext}"
        idx += 1

    with open(filepath, 'wb') as f:
        f.write(part.get_payload(decode=True))
    print(f"已保存附件: {filepath} (来自邮件 {msg_id})")


def process_mailbox(server, subject_filter, download_dir, base_date):
    """处理邮箱：搜索匹配主题的邮件并下载附件"""
    try:
        # 选择收件箱（INBOX）
        server.select('INBOX')
    except Exception as e:
        print(f"选择收件箱失败: {e}")
        return

    criteria_parts = []
    criteria_parts.append(f'SINCE {base_date.strftime("%d-%b-%Y")}')
    criteria_parts.append(f'FROM "Auto-Disclosure@citics.com"')
    search_criteria = '(' + ' '.join(criteria_parts) + ')'

    # 搜索所有邮件（可根据需要修改搜索条件，如 'UNSEEN' 仅未读）
    # 注意：IMAP搜索条件中的字符串可能需要特殊处理，这里直接使用UTF-8搜索可能不工作
    # 为了兼容性，我们搜索所有邮件，然后逐个检查主题（牺牲效率，但简单可靠）
    typ, data = server.search(None, search_criteria)
    if typ != 'OK':
        print("搜索邮件失败")
        return

    msg_ids = data[0].split()
    print(f"收件箱中共有 {len(msg_ids)} 封邮件，开始筛选主题包含 '{subject_filter}' 的邮件...")

    matched_count = 0
    for num in msg_ids:
        typ, msg_data = server.fetch(num, '(RFC822)')
        if typ != 'OK':
            print(f"获取邮件 {num} 失败")
            continue

        raw_email = msg_data[0][1]
        msg = email.message_from_bytes(raw_email)

        # 获取并解码邮件主题
        subject = msg.get('Subject', '')
        if subject:
            subject = decode_mime_str(subject)
        else:
            subject = ''
        print(subject)
        # 检查主题是否包含过滤词（不区分大小写）
        if subject_filter.lower() in subject.lower():
            matched_count += 1
            print(f"\n匹配邮件 #{matched_count}: 主题 = '{subject}'")
            # 处理附件
            attachment_counter = 0
            for part in msg.walk():
                # 如果是multipart复合类型，跳过（只处理叶子节点）
                if part.get_content_maintype() == 'multipart':
                    continue
                # 检查是否有附件（Content-Disposition为attachment或filename存在）
                if part.get('Content-Disposition') is not None or part.get_filename():
                    attachment_counter += 1
                    save_attachment(part, download_dir, num.decode(), attachment_counter)

            if attachment_counter == 0:
                print("该邮件没有附件。")
        else:
            # 可选：打印未匹配的邮件主题（调试用）
            # print(f"跳过邮件: {subject}")
            pass

    print(f"\n处理完成。共找到 {matched_count} 封匹配的邮件。")


def download_single_day_valuation_table(base_date: date = last_weekday):
    """
    每个交易日下班前下载前一个交易日的估值表
    Args:
        base_date: 需要下载的估值表的交易日

    Returns:

    """
    try:
        print(f"正在连接 {IMAP_SERVER} ...")
        server = imaplib.IMAP4_SSL(IMAP_SERVER)  # 使用SSL连接（默认端口993）
        server.login(EMAIL_ACCOUNT, PASSWORD)
        print("登录成功。")
    except Exception as e:
        print(f"连接/登录失败: {e}")
        sys.exit(1)

    product_names = ["hengyi", "yanyi"]

    def get_email_subject(name):
        if name == "hengyi":
            return f"SBHY97_易方达资产衡益1号集合资产管理计划_资产估值表_{base_date.strftime('%Y%m%d')}_4级"
        elif name == "yanyi":
            return f"易方达资产衍弈1号单一资产管理计划_委托资产估值表_{base_date.strftime('%Y%m%d')}"
        else:
            raise RuntimeError(f"产品{name}尚未支持。")

    try:
        for product_name in product_names:
            subject = get_email_subject(product_name)
            process_mailbox(server, subject, os.path.join(DATA_DIR, product_name, "valuation_table"), base_date)
    finally:
        server.logout()
        print("已断开连接。")


def find_max_date_in_directory(directory_path):
    """
    在指定目录下查找符合特定格式的文件，并返回其中日期最大的日期字符串。
    文件格式示例：SBHY97_易方达资产衡益1号集合资产管理计划_资产估值表_20260302_4级
    日期格式：YYYYMMDD
    """
    # 正则表达式匹配文件名中的8位日期数字
    # 假设日期部分由下划线分隔，且固定为8位数字
    date_pattern = re.compile(r'.*_(\d{8})_.*')

    max_date_str = None

    try:
        files = os.listdir(directory_path)
    except FileNotFoundError:
        return f"错误：目录 '{directory_path}' 不存在。"
    except PermissionError:
        return f"错误：没有权限访问目录 '{directory_path}'。"

    for filename in files:
        match = date_pattern.match(filename)
        if match:
            date_str = match.group(1)
            # 简单的字符串比较即可，因为格式是 YYYYMMDD
            if max_date_str is None or date_str > max_date_str:
                max_date_str = date_str

    return max_date_str


def daily_run_download_valuation_table():
    current_max_date = find_max_date_in_directory(os.path.join(DATA_DIR, "hengyi", "valuation_table"))
    date_range = pd.date_range(start=current_max_date, end=last_weekday.strftime("%Y-%m-%d"), freq='D', inclusive='right')
    for d in date_range:
        download_single_day_valuation_table(d.date())


# 按天生成
# date_range = pd.date_range(start='2025-10-31', end=last_weekday.strftime("%Y-%m-%d"), freq='D')
# print(date_range)
# for d in date_range:
#     download_single_day_valuation_table(d.date())

