import os
import sys
import rqalpha_plus
import rqalpha_mod_option

current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(current_dir)
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from rqalpha.apis import subscribe, update_universe, sell_open, buy_close, get_position
from rqalpha.const import POSITION_DIRECTION

from strategy.logger import setup_logger, log_info, log_warning, log_error
from strategy.option_utils import (
    get_atm_options,
    is_option_expired,
    get_etf_quantity,
    get_option_quantity,
)
from strategy.greeks import (
    calculate_all_greeks,
    collect_daily_greeks,
    collect_daily_account,
    write_data_to_csv,
)
from strategy.hedge import delta_hedge

try:
    import rqdatac
except ImportError:
    rqdatac = None

__config__ = {
    "base": {
        "start_date": "20230605",
        "end_date": "20230705",
        "frequency": "1d",
        "auto_update_bundle": True,
        "accounts": {
            "stock": 1000000
        }
    },
    "mod": {
        "option": {
            "enabled": True,
            "exercise_slippage": 0
        },
        "sys_simulation": {
            "enabled": True,
            "matching_type": "current_bar",
            "volume_limit": False,
            "volume_percent": 0
        },
        "sys_analyser": {
            "plot": True,
            "report_save_path": "strategy_report",
            "output_file": "strategy_result.pkl",
            "plot_save_file": "strategy_report/performance.png"
        }
    }
}


def init(context):
    setup_logger(context)
    log_info('******* 科创50ETF期权策略初始化 *******')

    report_dir = "strategy_report"
    for csv_file in ["greeks.csv", "account.csv"]:
        csv_path = os.path.join(report_dir, csv_file)
        if os.path.exists(csv_path):
            try:
                os.remove(csv_path)
            except Exception as e:
                log_error(f'清理文件失败: {csv_path}, {e}')

    context.etf_code = "588000.XSHG"
    log_info(f'使用标的: {context.etf_code}')

    context.option_quantity = 10
    context.contract_multiplier = 10000
    context.dollar_delta_threshold = 100000

    context.end_date = __config__['base']['end_date']
    log_info(f'回测结束日期: {context.end_date}')

    context.counter = 0
    context.current_call_option = None
    context.current_put_option = None
    context.etf_hedge_quantity = 0
    context.last_trading_date = None
    context.sell_option_executed = False
    context.greeks_data_list = []
    context.account_data_list = []

    try:
        subscribe(context.etf_code)
        update_universe(context.etf_code)
    except Exception as e:
        log_error(f'订阅标的失败: {e}')

    log_info('******* 策略初始化完成 *******')


def before_trading(context):
    context.sell_option_executed = False
    context.last_trading_date = context.now.date()
    log_info(f'===== 新交易日: {context.last_trading_date} =====')


def handle_expiring_options(context):
    trading_date = context.now.strftime('%Y%m%d')

    for attr in ['current_call_option', 'current_put_option']:
        option_code = getattr(context, attr, None)
        if option_code and is_option_expired(option_code, trading_date):
            log_info(f'期权 {option_code} 已到期，进行平仓处理')
            try:
                position = get_position(option_code, POSITION_DIRECTION.SHORT)
                if position and hasattr(position, "quantity") and position.quantity > 0:
                    buy_close(option_code, position.quantity)
                    log_info(f'平掉到期期权: {option_code}, 数量: {position.quantity}手')
                    setattr(context, attr, None)
            except Exception as e:
                log_error(f'平掉到期期权失败: {e}')


def handle_bar(context, bar_dict):
    context.counter += 1
    log_info(f'===== 第 {context.counter} 个交易日 =====')

    if context.now.date() != context.last_trading_date:
        log_warning('非交易日，不执行卖权操作')
        return

    handle_expiring_options(context)

    if not context.sell_option_executed:
        call_option, put_option = get_atm_options(context, bar_dict)

        if call_option and put_option:
            try:
                sell_open(call_option, context.option_quantity)
                context.current_call_option = call_option
                log_info(f'卖出看涨期权: {call_option}, 数量: {context.option_quantity}手')
            except Exception as e:
                log_error(f'卖出看涨期权失败: {e}')

            try:
                sell_open(put_option, context.option_quantity)
                context.current_put_option = put_option
                log_info(f'卖出看跌期权: {put_option}, 数量: {context.option_quantity}手')
            except Exception as e:
                log_error(f'卖出看跌期权失败: {e}')

        context.sell_option_executed = True

    delta_hedge(context, bar_dict)

    portfolio = context.portfolio
    log_info(f'投资组合总价值: {portfolio.total_value:.2f}元, 累计收益: {portfolio.total_returns:.2%}')
    log_info('=' * 50)


def after_trading(context):
    log_info('===== 每日收盘后统计 =====')

    actual_etf_quantity = get_etf_quantity(context.etf_code)
    log_info(f'ETF实际持仓: {actual_etf_quantity}股')
    context.etf_hedge_quantity = actual_etf_quantity

    call_quantity = get_option_quantity(context.current_call_option)
    put_quantity = get_option_quantity(context.current_put_option)

    log_info(f'最终持仓: 看涨期权 {context.current_call_option or "无"} {call_quantity}手, 看跌期权 {context.current_put_option or "无"} {put_quantity}手, ETF {context.etf_hedge_quantity}股')

    try:
        portfolio = context.portfolio
        log_info(f'总权益: {portfolio.total_value:.2f}元, 现金: {portfolio.cash:.2f}元')
    except Exception as e:
        log_error(f'获取账户资金信息失败: {e}')

    try:
        collect_daily_greeks(context)
    except Exception as e:
        log_error(f'收集Greeks数据失败: {e}')

    try:
        collect_daily_account(context)
    except Exception as e:
        log_error(f'收集账户信息失败: {e}')

    current_date = context.now.strftime('%Y%m%d')
    if current_date == context.end_date:
        log_info('===== 到达最后一个交易日，开始写入数据 =====')
        write_data_to_csv(context)

    log_info('===== 每日交易结束 =====')


if __name__ == "__main__":
    print('===== 开始执行策略 =====')

    from rqalpha import run_func

    run_func(
        init=init,
        before_trading=before_trading,
        handle_bar=handle_bar,
        after_trading=after_trading,
        config=__config__
    )
    
    print('===== 策略执行完成 =====')
