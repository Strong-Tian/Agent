from rqalpha.apis import order_shares

from strategy.logger import log_info, log_error
from strategy.greeks import calculate_all_greeks, display_greeks_summary
from strategy.option_utils import get_etf_quantity


def delta_hedge(context, bar_dict):
    log_info('===== 开始执行Delta对冲 =====')

    greeks_dict = calculate_all_greeks(context, bar_dict)
    total_dollar_delta = greeks_dict['total_dollar_delta']

    if abs(total_dollar_delta) <= context.dollar_delta_threshold:
        log_info(f'Dollar Delta {total_dollar_delta:.2f}元 在阈值范围内，无需对冲')
        return

    log_info(f'Dollar Delta {total_dollar_delta:.2f}元 超出阈值，开始执行对冲')

    try:
        etf_price = bar_dict[context.etf_code].close
    except Exception as e:
        log_error(f'获取ETF价格失败，无法执行对冲: {e}')
        return

    if total_dollar_delta > 0:
        target_dollar_delta = context.dollar_delta_threshold
    else:
        target_dollar_delta = -context.dollar_delta_threshold

    adjust_dollar_delta = target_dollar_delta - total_dollar_delta
    adjust_etf_quantity = int(round(adjust_dollar_delta / etf_price))

    current_etf_quantity = get_etf_quantity(context.etf_code)
    target_etf_quantity = max(0, current_etf_quantity + adjust_etf_quantity)
    adjust_etf_quantity = target_etf_quantity - current_etf_quantity

    if abs(adjust_etf_quantity) > 0:
        direction = '买入' if adjust_etf_quantity > 0 else '卖出'
        try:
            if adjust_etf_quantity > 0:
                order_shares(context.etf_code, adjust_etf_quantity)
                log_info(f'执行Delta对冲：买入 {adjust_etf_quantity} 股科创50ETF')
            else:
                order_shares(context.etf_code, adjust_etf_quantity)
                log_info(f'执行Delta对冲：卖出 {abs(adjust_etf_quantity)} 股科创50ETF')

            context.etf_hedge_quantity = target_etf_quantity
        except Exception as e:
            log_error(f'Delta对冲执行失败: {e}')

    display_greeks_summary(context, bar_dict)
    log_info('===== Delta对冲执行完毕 =====')
