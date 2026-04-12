import csv
import os

from rqalpha.apis import get_position, get_positions
from rqalpha.const import POSITION_DIRECTION

try:
    import rqdatac
except ImportError:
    rqdatac = None

from strategy.logger import log_info, log_warning, log_error
from strategy.option_utils import (
    is_option_expired,
    get_option_type,
    get_etf_quantity,
    get_etf_price_from_position,
)


def _get_option_greeks_from_rqdatac(option_codes, trading_date):
    if not option_codes or rqdatac is None:
        return None
    try:
        return rqdatac.options.get_greeks(
            option_codes,
            trading_date,
            trading_date,
            fields=['delta', 'gamma', 'theta', 'vega']
        )
    except Exception:
        return None


def _get_single_option_greeks(greeks_data, option_code):
    if greeks_data is None or len(greeks_data) == 0:
        return None
    try:
        if option_code in greeks_data.index.get_level_values('order_book_id'):
            row = greeks_data.loc[
                (greeks_data.index.get_level_values('order_book_id') == option_code)
            ].iloc[0]
            return {
                'delta': row['delta'],
                'gamma': row['gamma'],
                'theta': row['theta'],
                'vega': row['vega']
            }
    except Exception:
        pass
    return None


def _estimate_greeks(option_code):
    option_type = get_option_type(option_code)
    return {
        'delta': 0.5 if option_type == 'C' else -0.5,
        'gamma': 0.0,
        'theta': 0.0,
        'vega': 0.0
    }


def _collect_option_positions(context, trading_date):
    option_codes = []
    option_positions = {}

    try:
        positions = get_positions()
        for pos in positions:
            try:
                if hasattr(pos, "direction") and pos.direction == POSITION_DIRECTION.SHORT:
                    opt_code = getattr(pos, "order_book_id", None)
                    if opt_code and not is_option_expired(opt_code, trading_date):
                        if hasattr(pos, "quantity") and pos.quantity > 0:
                            option_codes.append(opt_code)
                            option_positions[opt_code] = pos
            except Exception:
                pass
        return option_codes, option_positions
    except Exception as e:
        pass

    if context.current_call_option:
        opt_code = context.current_call_option
        try:
            if not is_option_expired(opt_code, trading_date):
                position = None
                try:
                    position = get_position(opt_code, POSITION_DIRECTION.SHORT)
                except Exception:
                    pass
                if position and hasattr(position, "quantity") and position.quantity > 0:
                    option_codes.append(opt_code)
                    option_positions[opt_code] = position
        except Exception:
            pass

    if context.current_put_option:
        opt_code = context.current_put_option
        try:
            if not is_option_expired(opt_code, trading_date):
                position = None
                try:
                    position = get_position(opt_code, POSITION_DIRECTION.SHORT)
                except Exception:
                    pass
                if position and hasattr(position, "quantity") and position.quantity > 0:
                    option_codes.append(opt_code)
                    option_positions[opt_code] = position
        except Exception:
            pass

    return option_codes, option_positions


def calculate_all_greeks(context, bar_dict, display=True):
    greeks_dict = {
        'total_delta': 0.0,
        'total_dollar_delta': 0.0,
        'total_gamma': 0.0,
        'total_dollar_gamma': 0.0,
        'total_theta': 0.0,
        'total_vega': 0.0,
        'total_dollar_theta': 0.0,
        'total_dollar_vega': 0.0
    }

    try:
        etf_price = bar_dict[context.etf_code].close
    except Exception as e:
        log_error(f'获取ETF价格失败: {e}')
        return greeks_dict

    trading_date = context.now.strftime('%Y%m%d')
    option_codes, option_positions = _collect_option_positions(context, trading_date)

    if not option_codes:
        return greeks_dict

    try:
        greeks_data = _get_option_greeks_from_rqdatac(option_codes, trading_date)
        greeks_available = greeks_data is not None and len(greeks_data) > 0
        if not greeks_available and display:
            log_warning(f'未获取到有效的Greeks数据（日期: {trading_date}），使用后备方案')

        for option_code in option_codes:
            try:
                position = option_positions.get(option_code)
                if not position or position.quantity <= 0:
                    continue

                g = _get_single_option_greeks(greeks_data, option_code)
                if g is None:
                    g = _estimate_greeks(option_code)

                multiplier = context.contract_multiplier
                qty = position.quantity

                dollar_delta = -g['delta'] * multiplier * etf_price * qty
                dollar_gamma = -g['gamma'] * multiplier * etf_price * etf_price * qty
                dollar_theta = -g['theta'] * multiplier * qty / 250
                dollar_vega = -g['vega'] * multiplier * qty * 0.01

                greeks_dict['total_delta'] += -g['delta'] * qty
                greeks_dict['total_dollar_delta'] += dollar_delta
                greeks_dict['total_gamma'] += -g['gamma'] * qty
                greeks_dict['total_dollar_gamma'] += dollar_gamma
                greeks_dict['total_theta'] += -g['theta'] * qty
                greeks_dict['total_vega'] += -g['vega'] * qty
                greeks_dict['total_dollar_theta'] += dollar_theta
                greeks_dict['total_dollar_vega'] += dollar_vega
            except Exception as e:
                log_error(f'处理期权 {option_code} 失败: {e}')

        etf_quantity = get_etf_quantity(context.etf_code)
        if etf_quantity != 0:
            etf_dollar_delta = etf_quantity * etf_price
            greeks_dict['total_delta'] += etf_quantity
            greeks_dict['total_dollar_delta'] += etf_dollar_delta

        if display:
            log_info(f'===== 组合总Greeks =====')
            log_info(f'总Dollar Delta: {greeks_dict["total_dollar_delta"]:,.0f}元')
            log_info(f'总Dollar Gamma: {greeks_dict["total_dollar_gamma"]:,.0f}元')
            log_info(f'总Dollar Theta: {greeks_dict["total_dollar_theta"]:,.0f}元')
            log_info(f'总Dollar Vega: {greeks_dict["total_dollar_vega"]:,.0f}元')
            log_info(f'========================')

    except Exception as e:
        log_error(f'计算Greeks失败: {e}')

    return greeks_dict


def display_greeks_summary(context, bar_dict):
    greeks_dict = calculate_all_greeks(context, bar_dict, display=False)
    log_info(f'总Dollar Delta: {greeks_dict["total_dollar_delta"]:,.0f}元')
    log_info(f'总Dollar Gamma: {greeks_dict["total_dollar_gamma"]:,.0f}元')
    log_info(f'总Dollar Theta: {greeks_dict["total_dollar_theta"]:,.0f}元')
    log_info(f'总Dollar Vega: {greeks_dict["total_dollar_vega"]:,.0f}元')


def collect_daily_greeks(context):
    trading_date = context.now.strftime('%Y-%m-%d')
    trading_date_str = context.now.strftime('%Y%m%d')

    greeks_dict = {
        'total_dollar_delta': 0.0,
        'total_dollar_gamma': 0.0,
        'total_dollar_theta': 0.0,
        'total_dollar_vega': 0.0
    }

    etf_quantity = get_etf_quantity(context.etf_code)
    etf_price = get_etf_price_from_position(context.etf_code)

    option_codes, option_positions = _collect_option_positions(context, trading_date_str)

    if option_codes:
        try:
            greeks_data = _get_option_greeks_from_rqdatac(option_codes, trading_date_str)
            greeks_available = greeks_data is not None and len(greeks_data) > 0

            for option_code in option_codes:
                position = option_positions.get(option_code)
                if not position or position.quantity <= 0:
                    continue

                g = _get_single_option_greeks(greeks_data, option_code)
                if g is None:
                    g = _estimate_greeks(option_code)

                multiplier = context.contract_multiplier
                qty = position.quantity

                greeks_dict['total_dollar_delta'] += -g['delta'] * multiplier * etf_price * qty
                greeks_dict['total_dollar_gamma'] += -g['gamma'] * multiplier * etf_price * etf_price * qty
                greeks_dict['total_dollar_theta'] += -g['theta'] * multiplier * qty / 250
                greeks_dict['total_dollar_vega'] += -g['vega'] * multiplier * qty * 0.01

            if etf_quantity != 0:
                greeks_dict['total_dollar_delta'] += etf_quantity * etf_price

        except Exception as e:
            log_error(f'计算Greeks用于CSV输出失败: {e}')

    context.greeks_data_list.append({
        'date': trading_date,
        'dollar_delta': greeks_dict['total_dollar_delta'],
        'dollar_gamma': greeks_dict['total_dollar_gamma'],
        'dollar_theta': greeks_dict['total_dollar_theta'],
        'dollar_vega': greeks_dict['total_dollar_vega']
    })


def collect_daily_account(context):
    trading_date = context.now.strftime('%Y-%m-%d')
    portfolio = context.portfolio

    margin = 0.0
    sell_margin = 0.0
    try:
        stock_account = portfolio.stock_account
        margin = stock_account.margin
        sell_margin = stock_account.sell_margin
    except Exception:
        pass

    context.account_data_list.append({
        'date': trading_date,
        'total_value': portfolio.total_value,
        'cash': portfolio.cash,
        'frozen_cash': portfolio.frozen_cash,
        'margin': margin,
        'sell_margin': sell_margin,
        'market_value': portfolio.market_value
    })


def write_data_to_csv(context):
    report_dir = "strategy_report"

    if context.greeks_data_list:
        greeks_csv_path = os.path.join(report_dir, "greeks.csv")
        try:
            with open(greeks_csv_path, 'w', newline='', encoding='utf-8') as f:
                writer = csv.writer(f)
                writer.writerow(['date', 'dollar_delta', 'dollar_gamma', 'dollar_theta', 'dollar_vega'])
                for data in context.greeks_data_list:
                    writer.writerow([
                        data['date'],
                        f'{data["dollar_delta"]:.2f}',
                        f'{data["dollar_gamma"]:.2f}',
                        f'{data["dollar_theta"]:.2f}',
                        f'{data["dollar_vega"]:.2f}'
                    ])
            log_info(f'Greeks数据已写入: {greeks_csv_path}，共 {len(context.greeks_data_list)} 条记录')
        except Exception as e:
            log_error(f'写入Greeks数据失败: {e}')

    if context.account_data_list:
        account_csv_path = os.path.join(report_dir, "account.csv")
        try:
            with open(account_csv_path, 'w', newline='', encoding='utf-8') as f:
                writer = csv.writer(f)
                writer.writerow(['date', 'total_value', 'cash', 'frozen_cash', 'margin', 'sell_margin', 'market_value'])
                for data in context.account_data_list:
                    writer.writerow([
                        data['date'],
                        f'{data["total_value"]:.2f}',
                        f'{data["cash"]:.2f}',
                        f'{data["frozen_cash"]:.2f}',
                        f'{data["margin"]:.2f}',
                        f'{data["sell_margin"]:.2f}',
                        f'{data["market_value"]:.2f}'
                    ])
            log_info(f'账户信息已写入: {account_csv_path}，共 {len(context.account_data_list)} 条记录')
        except Exception as e:
            log_error(f'写入账户信息失败: {e}')
