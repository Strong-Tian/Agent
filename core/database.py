import sqlite3
import pandas as pd
import os
from core.config import *


class ProductDB:
    def __init__(self):
        self.db_path = PRODUCT_DB_PATH
        # 连接数据库
        self.conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self.cursor = self.conn.cursor()

    def create_table(self, product_name: str):

        # 1. 创建基金产品统计表 (fund_stats)
        self.cursor.execute(f'''
            CREATE TABLE IF NOT EXISTS {product_name}_fund_stats (
                date TEXT PRIMARY KEY,
                nav REAL,
                unit_nav REAL,
                net_asset REAL
            )
        ''')

        # 2. 创建每日持仓表 (daily_holdings)
        # 增加了 asset_class 和 sub_class，方便后续做 Brinson 归因
        self.cursor.execute(f'''
            CREATE TABLE IF NOT EXISTS {product_name}_daily_holdings (
                date TEXT,                      -- 交易日 (如: 20260303)
                ticker TEXT,                    -- 标的代码 (如: AU2604 SQ)
                long_short TEXT,                -- 多空 (如: LONG, SHORT)
                name TEXT,                      -- 标的名称 (如: AU2604 SQ)
                market_value REAL,              -- 持仓市值
                weight REAL,                    -- 持仓权重
                daily_pnl REAL,                 -- 每日盈亏
                asset_class TEXT,               -- 资产类别 (如: 权益、债券、商品、其他)
                asset_type TEXT,                -- 资产类型 (如: 公募基金、私募基金、回购、期货期权)
                PRIMARY KEY (date, ticker, long_short)
            )
        ''')

        self.conn.commit()
        print(f"数据库初始化成功，{product_name}_fund_stats, {product_name}_daily_holdings 表已就绪。")

    def create_xtrade_table(self, product_name: str):

        self.cursor.execute(f'''
            CREATE TABLE IF NOT EXISTS {product_name}_xtrade_daily_holdings (
                m_strAccountID TEXT,                  -- 账号ID (如: 881863026)
                m_strExchangeID TEXT,                 -- 交易所ID (如: SHFE)
                m_strInstrumentID TEXT,               -- 合约/标的代码 (如: cu2605)
                m_strInstrumentName TEXT,             -- 合约名称 (如: 沪铜2605)
                m_strTradeDate TEXT,                  -- 交易日 (如: 20260311)
                m_nPosition INTEGER,                  -- 总持仓量
                m_nDirection TEXT,                     -- 持仓方向 (如: EEntrustBS...)
                PRIMARY KEY (m_strAccountID, m_strInstrumentName, m_strTradeDate)
            )
        ''')

        self.conn.commit()
        print(f"数据库初始化成功，{product_name}_xtrade_daily_holdings, 表已就绪。")


    def add_column_to_table(self, table_name:str, column_name: str):
        try:
            # 执行添加列的 SQL 语句
            self.cursor.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} TEXT;")
            self.conn.commit()
            print(f"✅ 成功在 {table_name} 表中新增 '{column_name}' 列！")
        except sqlite3.OperationalError as e:
            # 如果列已经存在，SQLite 会报错，这里做个捕获
            print(f"⚠️ 无法添加列，可能已经存在: {e}")

    def print_table_preview(self, table_name: str):
        # 使用 pandas 执行查询并读取前 10 行
        query = f"SELECT * FROM {table_name} LIMIT 10"
        df = pd.read_sql(query, self.conn)

        # 打印结果
        if df.empty:
            print("数据库中暂无数据。以下为列名")
            print(df.columns)
        else:
            print(f"=== {table_name} 表前 10 行预览 ===")
            print(df.to_string(index=False))  # index=False 让输出更简洁

    def select_table(self, query: str):
        return pd.read_sql(query, self.conn)

    def execute(self, query: str):
        self.cursor.execute(query)
        self.conn.commit()

    def upsert_to_sqlite(self, df, table_name, mode='ignore'):
        """
        通用的 SQLite 数据上载函数。

        参数:
        - df: 要插入的 Pandas DataFrame
        - table_name: 目标表名 (如 'fund_stats' 或 'daily_holdings')
        - db_path: 数据库路径
        - mode: 'ignore' (冲突时跳过) 或 'replace' (冲突时覆盖/更新)
        """
        if df.empty:
            print(f"⚠️ {table_name}: 数据为空，跳过处理。")
            return

        conn = sqlite3.connect(self.db_path)
        temp_table = f"temp_{table_name}"

        try:
            # 1. 将新数据写入临时表 (若存在则替换)
            df.to_sql(temp_table, conn, if_exists='replace', index=False)

            # 2. 获取列名，用于构建 SQL
            columns = ", ".join(df.columns)

            # 3. 根据模式构建 SQL
            if mode == 'ignore':
                # 冲突时什么都不做
                sql = f"INSERT OR IGNORE INTO {table_name} ({columns}) SELECT {columns} FROM {temp_table}"
            else:
                # 冲突时更新 (Upsert)
                # 注意：这要求目标表必须定义了 PRIMARY KEY
                update_pairs = ", ".join([f"{col} = excluded.{col}" for col in df.columns])
                sql = f"""
                INSERT INTO {table_name} ({columns}) 
                SELECT {columns} FROM {temp_table}
                ON CONFLICT DO UPDATE SET {update_pairs}
                """

            # 4. 执行并提交
            cursor = conn.cursor()
            cursor.execute(sql)
            changes = conn.total_changes
            conn.commit()

            # 5. 清理临时表
            cursor.execute(f"DROP TABLE IF EXISTS {temp_table}")
            print(f"✅ {table_name}: 成功处理数据。数据库受影响行数: {changes}")

        except Exception as e:
            conn.rollback()
            print(f"❌ {table_name} 写入失败: {e}")
        finally:
            conn.close()


class AgentDB:
    def __init__(self, db_name='agent_database'):
        self.db_name = db_name
        base_dir = os.path.dirname(os.path.abspath(__file__))
        self.db_path = os.path.join(base_dir, f'{db_name}.db')
        # 连接数据库
        self.conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self.cursor = self.conn.cursor()
        self.create_table()

    def create_table(self):

        # 新增聊天记录表 (基础版)
        self.cursor.execute('''
                    CREATE TABLE IF NOT EXISTS chat_history (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        timestamp DATETIME DEFAULT (datetime('now', 'localtime')),
                        role TEXT,         -- 'user' 或 'assistant'
                        content TEXT
                    )
                ''')
                
        # 新增研究知识库表
        self.cursor.execute('''
                    CREATE TABLE IF NOT EXISTS research_kb (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        timestamp DATETIME DEFAULT (datetime('now', 'localtime')),
                        source_url TEXT,
                        summary TEXT
                    )
                ''')

        self.conn.commit()
        print("数据库初始化成功, chat_history 表已就绪。")

    def save_chat_message(self, role: str, content: str):
        """保存单条聊天记录"""
        query = "INSERT INTO chat_history (role, content) VALUES (?, ?)"
        self.cursor.execute(query, (role, content))
        self.conn.commit()

    def load_last_messages(self, limit=20):
        """读取最近的聊天记录"""
        query = f"SELECT role, content FROM chat_history ORDER BY id DESC LIMIT {limit}"
        df = pd.read_sql(query, self.conn)
        # 因为是倒序读取，返回给 UI 前需要翻转回来
        return df.iloc[::-1].to_dict('records')
        
    def insert_knowledge(self, source_url: str, summary: str):
        """写入研报一句话总结到知识库"""
        query = "INSERT INTO research_kb (source_url, summary) VALUES (?, ?)"
        self.cursor.execute(query, (source_url, summary))
        self.conn.commit()
        print(f"✅ 知识库已收录来自 {source_url} 的总结。")


product_db = ProductDB()
# product_db.create_table("hengyi")
# product_db.create_xtrade_table("hengyi")
# product_db.print_table_preview("hengyi_xtrade_daily_holdings")

# db.print_table_preview("fund_stats")
# db.print_table_preview("daily_holdings")
#
# arg = f" DELETE FROM hengyi_xtrade_daily_holdings "
# product_db.execute(arg)

# arg = "DROP TABLE hengyi_daily_holdings "
# product_db.execute(arg)
# product_db.create_table("hengyi")
# product_db.print_table_preview("hengyi_daily_holdings")

# df = product_db.select_table(arg)
# df.to_excel("hengyi_xtrade_daily_holdings.xlsx")
# # a = 1
