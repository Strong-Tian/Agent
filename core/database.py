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
                net_asset REAL,                 -- 资产净值
                PRIMARY KEY (date, ticker, long_short)
            )
        ''')

        # 3. 创建每日子策略净值 (strategy_daily_nav)
        self.cursor.execute(f'''
            CREATE TABLE IF NOT EXISTS {product_name}_strategy_navs (
                date TEXT,                      -- 交易日 (如: 20260303)
                strategy_name TEXT,
                strategy_notional REAL,
                nav REAL,
                pnl REAL,
                daily_return REAL,
                PRIMARY KEY (date, strategy_name)
            )
        ''')

        # 4. 创建基准净值 (benchmark_daily_nav)
        self.cursor.execute(f'''
            CREATE TABLE IF NOT EXISTS {product_name}_benchmark_navs (
                date TEXT,                      -- 交易日 (如: 20260303)
                strategy_name TEXT,
                nav REAL,
                daily_return REAL,
                PRIMARY KEY (date, strategy_name)
            )
        ''')

        self.conn.commit()
        print(f"""
            数据库初始化成功，{product_name}_fund_stats, {product_name}_daily_holdings,
            {product_name}_strategy_navs, {product_name}_benchmark_navs 表已就绪。
        """)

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
        conn = sqlite3.connect(self.db_path)
        try:
            return pd.read_sql(query, conn)
        finally:
            conn.close()

    def execute(self, sql, params=None):
        conn = sqlite3.connect(self.db_path)
        try:
            cursor = conn.cursor()
            if params:
                cursor.execute(sql, params)
            else:
                cursor.execute(sql)
            conn.commit()
            print(f"✅ SQL执行成功: {sql[:50]}...")
        except Exception as e:
            conn.rollback()
            print(f"❌ SQL执行失败: {e}")
        finally:
            conn.close()
            
    def table_exists(self, table_name):
        """Check if a table exists in the database"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute(f"""
            SELECT name FROM sqlite_master WHERE type='table' AND name='{table_name}'
        """)
        result = cursor.fetchone()
        conn.close()
        return result is not None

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

            # 3. 检查表是否存在
            cursor = conn.cursor()
            cursor.execute(f"SELECT name FROM sqlite_master WHERE type='table' AND name='{table_name}'")
            table_exists = cursor.fetchone() is not None

            if not table_exists:
                # 表不存在，直接重命名临时表
                cursor.execute(f"ALTER TABLE {temp_table} RENAME TO {table_name}")
                print(f"✅ {table_name}: 表已创建并插入数据。")
            else:
                # 表已存在，执行插入操作
                if mode == 'ignore':
                    # 冲突时什么都不做
                    sql = f"INSERT OR IGNORE INTO {table_name} ({columns}) SELECT {columns} FROM {temp_table}"
                else:
                    # 冲突时替换
                    sql = f"REPLACE INTO {table_name} ({columns}) SELECT {columns} FROM {temp_table}"
                
                cursor.execute(sql)
                conn.commit()
                changes = conn.total_changes
                print(f"✅ {table_name}: 成功处理数据。数据库受影响行数: {changes}")
                
                # 清理临时表
                cursor.execute(f"DROP TABLE IF EXISTS {temp_table}")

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


product_db = ProductDB()
# product_db.create_xtrade_table("yanyi")
# product_db.create_xtrade_table("hengyi")
# product_db.print_table_preview("hengyi_xtrade_daily_holdings")

# db.print_table_preview("fund_stats")
# db.print_table_preview("daily_holdings")
#
# arg = f" DELETE FROM hengyi_strategy_navs "
# product_db.execute(arg)

# arg = """ DROP TABLE hengyi_strategy_navs """
# product_db.execute(arg)

# product_db.create_table("hengyi")
# product_db.print_table_preview("hengyi_strategy_navs")
# product_db.print_table_preview("hengyi_xtrade_daily_holdings")
# arg = f"SELECT * FROM hengyi_strategy_navs"
# df = product_db.select_table(arg)
# a = 1
# arg = " SELECT * FROM hengyi_daily_holdings "
# df = product_db.select_table(arg)
# df.to_excel("hengyi_daily_holdings.xlsx")
# # a = 1
