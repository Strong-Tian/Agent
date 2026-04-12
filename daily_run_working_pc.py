from core.email_utils import daily_run_download_valuation_table
from core.valuation_table_parser import ValuationTableParser
from core.dateutils import *
from XtTraderApi_V1_6.Python.xt_api import upsert_xtrade_positions

# 基准日
# base_date = last_weekday
base_date = date(2026, 4, 9)

# 从邮箱下载估值表并保存附件
daily_run_download_valuation_table()

# 把估值表信息写入数据库
hengyi_parser = ValuationTableParser("hengyi")
hengyi_parser.upsert_valuation_tables()

# 把迅投持仓数据写入数据库，迅投持仓数据应与估值表数据相同，但其包含期货账户信息
upsert_xtrade_positions(product_name="hengyi", start_date=base_date, end_date=base_date)
