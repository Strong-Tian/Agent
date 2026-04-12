from datetime import datetime

from rqalpha.apis import get_position, get_positions
from rqalpha.const import POSITION_DIRECTION

try:
    import rqdatac
except ImportError:
    rqdatac = None

from strategy.logger import log_info, log_warning, log_error


def get_instrument(option_code):
    if not option_code or rqdatac is None:
        return None
    try:
        instruments = rqdatac.instruments(option_code)
        if isinstance(instruments, list) and len(instruments) > 0:
            return instruments[0]
        elif hasattr(instruments, 'iloc') and len(instruments) > 0:
            return instruments.iloc[0]
        return instruments
    except Exception as e:
        log_warning(f'获取期权合约信息失败 {option_code}: {e}')
        return None


def get_option_type(option_code):
    inst = get_instrument(option_code)
    if inst and hasattr(inst, 'option_type'):
        return inst.option_type
    return 'C'


def get_strike_price(option_code):
    inst = get_instrument(option_code)
    if inst and hasattr(inst, 'strike_price'):
        return inst.strike_price
    return None


def parse_maturity_date(maturity_date):
    if maturity_date is None:
        return None
    if isinstance(maturity_date, str):
        clean_date = maturity_date.replace('-', '').replace('/', '')
        return datetime.strptime(clean_date, '%Y%m%d').date()
    if hasattr(maturity_date, 'date'):
        return maturity_date.date()
    if hasattr(maturity_date, 'strftime'):
        return maturity_date
    return None


def get_option_days_to_expiry(option_code, trading_date):
    if not option_code:
        return None
    try:
        inst = get_instrument(option_code)
        if inst and hasattr(inst, 'maturity_date') and inst.maturity_date:
            maturity_dt = parse_maturity_date(inst.maturity_date)
            trading_dt = datetime.strptime(trading_date, '%Y%m%d').date()
            if maturity_dt and trading_dt:
                return (maturity_dt - trading_dt).days
    except Exception as e:
        log_warning(f'计算期权剩余到期天数失败 {option_code}: {e}')
    return None


def is_option_expired(option_code, trading_date):
    days = get_option_days_to_expiry(option_code, trading_date)
    return days is not None and days <= 0


def get_etf_quantity(etf_code):
    try:
        positions = get_positions()
        quantity = 0
        for pos in positions:
            obid = getattr(pos, 'order_book_id', None)
            direction = getattr(pos, 'direction', None)
            qty = getattr(pos, 'quantity', 0)
            if obid == etf_code:
                if direction == POSITION_DIRECTION.LONG:
                    quantity += qty
                elif direction == POSITION_DIRECTION.SHORT:
                    quantity -= qty
        return quantity
    except Exception:
        try:
            etf_position_long = get_position(etf_code, POSITION_DIRECTION.LONG)
            etf_position_short = get_position(etf_code, POSITION_DIRECTION.SHORT)
            quantity = 0
            if etf_position_long:
                quantity += etf_position_long.quantity
            if etf_position_short:
                quantity -= etf_position_short.quantity
            return quantity
        except Exception:
            return 0


def get_etf_price_from_position(etf_code):
    try:
        positions = get_positions()
        for pos in positions:
            obid = getattr(pos, 'order_book_id', None)
            direction = getattr(pos, 'direction', None)
            qty = getattr(pos, 'quantity', 0)
            mv = getattr(pos, 'market_value', 0)
            if obid == etf_code and direction == POSITION_DIRECTION.LONG:
                if qty > 0 and mv > 0:
                    return mv / qty
    except Exception:
        pass
    try:
        etf_position_long = get_position(etf_code, POSITION_DIRECTION.LONG)
        if etf_position_long and etf_position_long.quantity > 0 and etf_position_long.market_value > 0:
            return etf_position_long.market_value / etf_position_long.quantity
    except Exception:
        pass
    return 1.0


def get_option_quantity(option_code):
    if not option_code:
        return 0
    try:
        positions = get_positions()
        for pos in positions:
            obid = getattr(pos, 'order_book_id', None)
            direction = getattr(pos, 'direction', None)
            qty = getattr(pos, 'quantity', 0)
            if obid == option_code and direction == POSITION_DIRECTION.SHORT:
                return qty
    except Exception:
        pass
    try:
        position = get_position(option_code, POSITION_DIRECTION.SHORT)
        if position:
            return position.quantity
    except Exception:
        pass
    return 0


def get_atm_options(context, bar_dict):
    try:
        etf_price = bar_dict[context.etf_code].close
    except Exception as e:
        log_error(f'获取ETF价格失败: {e}')
        return None, None

    try:
        trading_date = context.now.strftime('%Y%m%d')

        call_options = rqdatac.options.get_contracts(
            underlying=context.etf_code,
            option_type='C',
            trading_date=trading_date,
            strike=etf_price
        )

        put_options = rqdatac.options.get_contracts(
            underlying=context.etf_code,
            option_type='P',
            trading_date=trading_date,
            strike=etf_price
        )

        if call_options is None or put_options is None:
            log_warning('未获取到有效的期权合约数据')
            return None, None

        if len(call_options) == 0 or len(put_options) == 0:
            log_warning('未找到足够的期权合约')
            return None, None

        def filter_and_select(options, option_type):
            valid_options = []
            for opt in options:
                days = get_option_days_to_expiry(opt, trading_date)
                if days is not None and days > 7:
                    valid_options.append({'code': opt, 'days_to_expiry': days})

            if len(valid_options) == 0:
                log_warning(f'过滤{option_type}期权后没有有效合约')
                return None

            min_days = min(o['days_to_expiry'] for o in valid_options)
            short_term = [o for o in valid_options if o['days_to_expiry'] == min_days]

            selected = short_term[0]['code']
            return selected

        call_atm = filter_and_select(call_options, '看涨')
        put_atm = filter_and_select(put_options, '看跌')

        if call_atm is None or put_atm is None:
            log_warning('未能选中有效期权')
            return None, None

        return call_atm, put_atm
    except Exception as e:
        log_error(f'获取平值期权失败: {e}')
        return None, None
