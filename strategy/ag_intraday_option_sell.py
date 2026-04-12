import os
import sys
import math
import time
from datetime import datetime
import numpy as np

import rqalpha_plus
import rqalpha_mod_option

from rqalpha.apis import (
    subscribe, all_instruments, instruments, history_bars,
    sell_open, buy_close, get_positions,
    logger
)
from rqalpha.const import POSITION_DIRECTION

try:
    import rqdatac
except ImportError:
    rqdatac = None

def norm_cdf(x):
    return (1.0 + math.erf(x / math.sqrt(2.0))) / 2.0

def black76_price(F, K, T, r, vol, option_type='C'):
    if T <= 0:
        return max(F - K, 0) if option_type == 'C' else max(K - F, 0)
    if vol <= 0:
        vol = 0.0001
    
    d1 = (math.log(F / K) + 0.5 * vol**2 * T) / (vol * math.sqrt(T))
    d2 = d1 - vol * math.sqrt(T)
    
    discount = math.exp(-r * T)
    
    if option_type == 'C':
        price = discount * (F * norm_cdf(d1) - K * norm_cdf(d2))
    else:
        price = discount * (K * norm_cdf(-d2) - F * norm_cdf(-d1))
    return price

def get_implied_volatility_black76(target_price, F, K, T, r=0.03, option_type='C'):
    if T <= 0 or target_price <= 0:
        return 0.0

    if option_type == 'C' and target_price < (F - K) * math.exp(-r * T):
        return 0.0
    if option_type == 'P' and target_price < (K - F) * math.exp(-r * T):
        return 0.0

    low_vol, high_vol = 0.001, 5.0
    for _ in range(50):
        mid_vol = (low_vol + high_vol) / 2.0
        price = black76_price(F, K, T, r, mid_vol, option_type)
        if price < target_price:
            low_vol = mid_vol
        else:
            high_vol = mid_vol
            
        if high_vol - low_vol < 1e-4:
            break
            
    return (low_vol + high_vol) / 2.0

__config__ = {
    "base": {
        "start_date": "20250101",
        "end_date": "20250110", 
        "frequency": "1m",
        "accounts": {
            "future": 1000000,
            "stock": 0
        }
    },
    # 开启期权分钟线缓存
    "data_source": {
        "enable_option_minbar_store": True,  # 核心开关
        "cache_minbar": True                 # 全局分钟线缓存
    },
    "mod": {
        "option": {
            "enabled": True
        },
        "sys_simulation": {
            "enabled": True,
            "matching_type": "next_bar", 
            "volume_limit": False
        },
        "sys_analyser": {
            "plot": True,
            "report_save_path": "strategy_report",
            "output_file": "ag_intraday_result.pkl",
            "plot_save_file": "strategy_report/ag_intraday_perf.png"
        },
        "rqfactor": {
            "enabled": False
        },
        "ricequant_data": {
            "enabled": True
        }
    }
}

def init(context):
    logger.info('======= 策略初始化 =======')
    context.day_start_iv = {}
    context.target_options = []
    
    # 记录开仓信息的字典：{opt_code: opening_price}
    context.open_record = {}
    context.has_traded_today = {}
    context.counter = 0

def before_trading(context):
    context.target_options = []
    context.day_start_iv = {}
    context.has_traded_today = {}
    
    t_start = time.time()
    
    today = context.now.date()
    today_str = today.strftime('%Y-%m-%d')
    
    logger.info(f"====== {today_str} 早盘扫描白银(AG)期权 ======")
    
    try:
        # 尝试通过rqdatac获取如果是Pro环境
        if rqdatac:
            ag_codes = rqdatac.options.get_contracts('AG', trading_date=today_str)
            if ag_codes is not None and len(ag_codes) > 0:
                all_insts = instruments(ag_codes)
            else:
                return
        else:
            # 否则从本地全市场抽取
            df = all_instruments(type='Option')
            if df is None or len(df) == 0:
                return
            codes = df.index.tolist() if 'order_book_id' not in df.columns else df['order_book_id'].tolist()
            all_insts = instruments(codes)
    except Exception as e:
        logger.error(f"获取期权合约信息失败: {e}")
        return
    
    if not all_insts:
        return
        
    ag_opts = []
    for inst in all_insts:
        if hasattr(inst, 'underlying_symbol') and isinstance(inst.underlying_symbol, str):
            if inst.underlying_symbol.upper().startswith("AG"):
                listed_dt = getattr(inst, 'listed_date', '1900-01-01')
                delisted_dt = getattr(inst, 'de_listed_date', '2999-12-31')
                
                if hasattr(listed_dt, 'strftime'):
                    listed_dt = listed_dt.strftime('%Y-%m-%d')
                if hasattr(delisted_dt, 'strftime'):
                    delisted_dt = delisted_dt.strftime('%Y-%m-%d')
                    
                if listed_dt <= today_str and delisted_dt >= today_str:
                    ag_opts.append(inst)
                    
    if not ag_opts:
        return
        
    ag_opts.sort(key=lambda x: getattr(x, 'maturity_date', '2999-12-31'))
    nearest_maturity = getattr(ag_opts[0], 'maturity_date', '2999-12-31')
    nearest_opts = [opt for opt in ag_opts if getattr(opt, 'maturity_date', '') == nearest_maturity]
    
    t_inst = time.time()
    logger.info(f"最近交割月: {nearest_maturity}, 共有 {len(nearest_opts)} 只活跃期权合约")
    
    for opt_inst in nearest_opts:
        opt_code = opt_inst.order_book_id
        
        vol_bars = history_bars(opt_code, 1, '1d', 'volume')
        oi_bars = history_bars(opt_code, 1, '1d', 'open_interest')
        
        if vol_bars is None or len(vol_bars) == 0 or oi_bars is None or len(oi_bars) == 0:
            continue
            
        prev_vol = vol_bars[0]
        prev_oi = oi_bars[0]
        
        if prev_vol > 1000 and prev_oi > 1000:
            und_code = getattr(opt_inst, 'underlying_order_book_id', opt_inst.underlying_symbol)
            und_bars = history_bars(und_code, 1, '1d', 'close')
            opt_close_bars = history_bars(opt_code, 1, '1d', 'close')
            
            if und_bars is None or len(und_bars) == 0 or opt_close_bars is None or len(opt_close_bars) == 0:
                continue
                
            und_close = und_bars[0]
            opt_close = opt_close_bars[0]
            
            mat_val = getattr(opt_inst, 'maturity_date')
            if hasattr(mat_val, 'date'):
                mat_date = mat_val.date()
            elif isinstance(mat_val, str):
                mat_date = datetime.strptime(mat_val.replace('-', ''), "%Y%m%d").date()
            else:
                mat_date = today
            days_to_mat = max((mat_date - today).days, 1) # Prevent 0
            T = days_to_mat / 365.0
            
            opt_type = 'C' if getattr(opt_inst, 'option_type', 'C').upper().startswith('C') else 'P'
            K = getattr(opt_inst, 'strike_price', und_close)
            
            iv = get_implied_volatility_black76(
                target_price=opt_close,
                F=und_close,
                K=K,
                T=T,
                r=0.0,
                option_type=opt_type
            )
            
            if iv > 0.001:
                # 检查虚值程度 (Moneyness)
                is_otm = (opt_type == 'C' and K > und_close) or (opt_type == 'P' and K < und_close)
                # 计算对数 Moneyness，绝对值需 > 1.8 * 年化波动率
                moneyness = abs(math.log(K / und_close)) / np.sqrt(T) / iv
                
                if is_otm and moneyness > 1.8:
                    # 估算卖空保证金占用金额（使用通用商品期权公式估算）
                    und_inst = instruments(und_code)
                    margin_rate = getattr(und_inst, 'margin_rate', 0.12) # 白银期默认约12%
                    multiplier = getattr(opt_inst, 'contract_multiplier', 15)
                    
                    future_margin = und_close * margin_rate
                    otm_amount = (K - und_close) if opt_type == 'C' else (und_close - K)
                    
                    # 卖方期权每单位保证金 = 期权结算价 + Max(期货保证金 - 0.5 * 虚值额, 0.5 * 期货保证金)
                    per_unit_margin = opt_close + max(future_margin - 0.5 * otm_amount, 0.5 * future_margin)
                    total_margin = per_unit_margin * multiplier
                    
                    # 开仓期待年化收益
                    premium_income = opt_close * multiplier
                    annualized_return = (premium_income / total_margin) * (365 / days_to_mat) if total_margin > 0 else 0
                    
                    logger.info(f"[{opt_code}] 符合条件 | IV: {iv:.2%} | Moneyness: {moneyness:.2%} (阈值 {1.8*iv:.2%}) | "
                                f"预估保证金占用: {total_margin:.2f}元 | 开仓待实现年化收益: {annualized_return:.2%}")
                                
                    context.day_start_iv[opt_code] = iv
                    context.target_options.append(opt_code)
                    subscribe(opt_code)
                    subscribe(und_code) 
            
    t_end = time.time()
    logger.info(f"[耗时统计] 早盘扫描与盘前准备总耗时: {t_end - t_start:.3f}s (合约基础匹配: {t_inst - t_start:.3f}s, 量仓过滤与定价测算: {t_end - t_inst:.3f}s)")
    logger.info(f"成功筛选出 {len(context.target_options)} 只符合量仓和Moneyness(深度虚值)的期权")

def handle_bar(context, bar_dict):
    t_start = time.time()
    today = context.now.date()
    context.counter += 1
    
    positions = get_positions()
    for pos in positions:
        if pos.direction == POSITION_DIRECTION.SHORT and pos.quantity > 0:
            opt_code = pos.order_book_id
            
            if opt_code not in context.open_record:
                continue
                
            open_premium = context.open_record[opt_code]['price']
            
            current_bar = bar_dict[opt_code]
            if not current_bar:
                continue
                
            current_premium = current_bar.close 
            
            # 止盈：< 开仓的 20%
            if current_premium < (open_premium * 0.2):
                logger.info(f"[{opt_code}] 触发止盈条件: 当前期权费 {current_premium} < 0.2 * 开仓费 {open_premium}。在下一根K线平仓")
                buy_close(opt_code, pos.quantity)
                del context.open_record[opt_code]
                continue
            
            # 止损：> 开仓的 2倍
            if current_premium > (open_premium * 2.0):
                logger.info(f"[{opt_code}] 触发止损条件: 当前期权费 {current_premium} > 2.0 * 开仓费 {open_premium}。在下一根K线平仓")
                buy_close(opt_code, pos.quantity)
                del context.open_record[opt_code]
                continue
                
            # 持有年化低于 4% 止盈逻辑
            inst = instruments(opt_code)
            und_code = getattr(inst, 'underlying_order_book_id', getattr(inst, 'underlying_symbol', ''))
            und_bar = bar_dict[und_code] if und_code in bar_dict else None
            if und_bar:
                und_close = und_bar.close
                und_inst = instruments(und_code)
                margin_rate = getattr(und_inst, 'margin_rate', 0.12)
                multiplier = getattr(inst, 'contract_multiplier', 15)
                K = getattr(inst, 'strike_price', und_close)
                opt_type = 'C' if getattr(inst, 'option_type', 'C').upper().startswith('C') else 'P'
                
                future_margin = und_close * margin_rate
                otm_amount = (K - und_close) if opt_type == 'C' else (und_close - K)
                per_unit_margin = current_premium + max(future_margin - 0.5 * otm_amount, 0.5 * future_margin)
                total_margin = per_unit_margin * multiplier
                
                mat_val = getattr(inst, 'maturity_date')
                mat_date = mat_val.date() if hasattr(mat_val, 'date') else datetime.strptime(mat_val.replace('-', ''), "%Y%m%d").date() if isinstance(mat_val, str) else today
                days_to_mat = max((mat_date - today).days, 1)
                
                current_annual_return = (current_premium * multiplier / total_margin) * (365 / days_to_mat) if total_margin > 0 else 0
                if current_annual_return < 0.04:
                    logger.info(f"[{opt_code}] 触发持有收益过低止损: 剩余持仓年化 {current_annual_return:.2%} < 4%。在下一根K线平仓")
                    buy_close(opt_code, pos.quantity)
                    del context.open_record[opt_code]
                    continue
    
    t_pos = time.time()
    
    try:
        current_margin = context.portfolio.accounts['FUTURE'].margin
    except Exception:
        current_margin = sum(pos.margin for pos in get_positions() if hasattr(pos, 'margin'))
    total_val = context.portfolio.total_value
    if total_val > 0 and (current_margin / total_val) > 0.7:
        if context.counter % 60 == 0:  # 降低报错频率
            logger.info("当前保证金占用超过总权益 70%，暂停寻找新开仓机会。")
        return
        
    candidates = []
    from rqalpha.api import current_snapshot

    for opt_code in context.target_options:
        if opt_code in context.open_record or context.has_traded_today.get(opt_code, False):
            continue
            
        day_start_iv = context.day_start_iv.get(opt_code)
        if not day_start_iv:
            continue
            
        opt_bar = bar_dict[opt_code]
        inst = instruments(opt_code)
        und_code = getattr(inst, 'underlying_order_book_id', getattr(inst, 'underlying_symbol', ''))
        und_bar = bar_dict[und_code] if und_code in bar_dict else None
        
        if not opt_bar or not und_bar:
            continue
            
        opt_close = opt_bar.close
        und_close = und_bar.close
        
        mat_val = getattr(inst, 'maturity_date')
        if hasattr(mat_val, 'date'):
            mat_date = mat_val.date()
        elif isinstance(mat_val, str):
            mat_date = datetime.strptime(mat_val.replace('-', ''), "%Y%m%d").date()
        else:
            mat_date = today
        days_to_mat = max((mat_date - today).days, 1)
        T = days_to_mat / 365.0
        
        opt_type = 'C' if getattr(inst, 'option_type', 'C').upper().startswith('C') else 'P'
        K = getattr(inst, 'strike_price', und_close)
        
        cur_iv = get_implied_volatility_black76(
            target_price=opt_close,
            F=und_close,
            K=K,
            T=T,
            r=0.0,
            option_type=opt_type
        )
        
        # 绝对增加 0.20
        if cur_iv > day_start_iv + 0.20:
            open_price = opt_bar.close
            try:
                vwap_val = opt_bar.vwap() if callable(opt_bar.vwap) else opt_bar.vwap
                if vwap_val is not None and not math.isnan(vwap_val) and vwap_val > 0:
                    open_price = vwap_val
                else:
                    snap = current_snapshot(opt_code)
                    if snap and getattr(snap, 'b1', 0) > 0:
                        open_price = snap.b1
            except Exception:
                pass
                
            und_inst = instruments(und_code)
            margin_rate = getattr(und_inst, 'margin_rate', 0.12)
            multiplier = getattr(inst, 'contract_multiplier', 15)
            future_margin = und_close * margin_rate
            otm_amount = (K - und_close) if opt_type == 'C' else (und_close - K)
            per_unit_margin = open_price + max(future_margin - 0.5 * otm_amount, 0.5 * future_margin)
            total_margin = per_unit_margin * multiplier
            annual_ret = (open_price * multiplier / total_margin) * (365 / days_to_mat) if total_margin > 0 else 0
            
            candidates.append({
                'opt_code': opt_code,
                'iv': cur_iv,
                'day_start_iv': day_start_iv,
                'open_price': open_price,
                'annual_ret': annual_ret,
                'total_margin': total_margin
            })

    if candidates:
        candidates.sort(key=lambda x: x['annual_ret'], reverse=True)
        best = candidates[0]
        opt_code = best['opt_code']
        logger.info(f"[{opt_code}] 探测到IV飙升 ({best['iv']:.4f} > {best['day_start_iv']:.4f} + 0.2)。"
                    f"横向比较中该合约期初预计年化最高 ({best['annual_ret']:.2%})，预计占据保证金: {best['total_margin']:.2f}")
        logger.info(f"==== 选用开仓价格 (VWAP / Bid1兜底): {best['open_price']} ====")
        sell_open(opt_code, 1)
        context.open_record[opt_code] = {
            'price': best['open_price'],
            'date': today
        }
        context.has_traded_today[opt_code] = True
        
    t_end = time.time()
    if (t_end - t_start) > 0.1 or context.counter % 120 == 0:
        logger.info(f"[耗时统计] handle_bar当前分钟运算开销: {t_end - t_start:.4f}s (平仓遍历: {t_pos - t_start:.4f}s, 开仓寻优: {t_end - t_pos:.4f}s)")

def after_trading(context):
    pass

if __name__ == "__main__":
    try:
        import rqdatac
        # 在这里直接写你的 用户名 + 密码
        rqdatac.init(
            username="18930125896",      # 你的米筐用户名
            password="JpuVtCcE9hMSSj5",     # 你的米筐密码
            uri="rqdatad-pro.ricequant.com:16011"  # 专业版地址（不用改）
        )
        print("✅ RQData 显性登录成功！")
    except Exception as e:
        print(f"❌ RQData 登录失败：{e}")

    from rqalpha import run_func
    print("====== 开始运行白银期权日内空头策略回测 ======")
    run_func(
        init=init,
        before_trading=before_trading,
        handle_bar=handle_bar,
        after_trading=after_trading,
        config=__config__
    )
