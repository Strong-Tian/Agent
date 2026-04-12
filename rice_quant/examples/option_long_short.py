from rqalpha_plus.apis import *
from rqalpha import run
import rqdatac
import pandas as pd

__config__ = {
    'base': {
        'strategy_file': r"D:\Projects\Agent\rice_quant\examples\option_long_short.py",
        'start_date': '20260210',
        'end_date': '20260310',
        'frequency': '1m',
        'accounts': {
            'future': 1000000
        }
    },
    'mod': {
        'option': {
            'enabled': True,
            'exercise_slippage': 0.05
        },
        'sys_simulation': {
            'enabled': True,
            'matching_type': 'current_bar',
            'volume_limit': False,
            'volume_percent': 0
        },
        'sys_analyser': {
            'plot': True
        }
    }
}


def init(context):
    # 初始化rqdatac
    try:
        rqdatac.init()
        print('rqdatac初始化成功')
    except Exception as e:
        print(f'rqdatac初始化失败: {e}')

    context.au_options = rqdatac.options.get_contracts("AU", maturity="2603")
    context.trading_dates = get_trading_dates('20260201', '20260310')


def before_trading(context):
    print(f'\n===== BEFORE TRADING: {context.now} =====')
    # 重置开仓标志，每天重新检测
    context.position_opened = False

    if not context.au_options:
        print('无期权合约，跳过 before_trading')
        return

    print(f'期权合约数量: {len(context.au_options)}')

    # 获取期权的市场数据
    fields = ['close', 'volume', 'open_interest', 'volume']

    try:
        # 使用当前日期作为参数
        current_date = context.now.strftime('%Y%m%d')
        print(f'获取日期: {current_date}')

        # 尝试获取前一天的数据
        previous_date = current_date
        print(f'尝试获取前一天数据: {previous_date}')

        option_data = get_price(context.au_options, start_date=previous_date, end_date=previous_date, fields=fields)

        # 存储初始隐含波动率和其他数据
        context.initial_iv = {}
        context.option_data = {}

        if not option_data.empty:
            print(f'获取到期权数据，形状: {option_data.shape}')
            # 检查数据结构
            print(f'数据类型: {type(option_data)}')
            if isinstance(option_data, pd.DataFrame):
                print(f'列名: {option_data.columns.tolist()}')

            if isinstance(option_data, pd.DataFrame) and 'order_book_id' in option_data.columns:
                # 按合约分组处理
                for option in context.au_options[:5]:  # 只处理前5个合约以减少输出
                    try:
                        opt_data = option_data[option_data['order_book_id'] == option]
                        if not opt_data.empty:
                            iv = opt_data['implied_volatility'].iloc[-1]
                            if not pd.isna(iv):
                                context.initial_iv[option] = iv
                                context.option_data[option] = {
                                    'close': opt_data['close'].iloc[-1],
                                    'volume': opt_data['volume'].iloc[-1],
                                    'open_interest': opt_data['open_interest'].iloc[-1],
                                    'implied_volatility': iv
                                }
                                print(f'合约 {option} 初始IV: {iv}')
                    except Exception as e:
                        print(f'处理合约 {option} 出错: {e}')
            else:
                # 传统的 MultiIndex 结构
                for option in context.au_options[:5]:  # 只处理前5个合约以减少输出
                    try:
                        iv = option_data.loc[option]['implied_volatility'].iloc[-1]
                        if not pd.isna(iv):
                            context.initial_iv[option] = iv
                            context.option_data[option] = {
                                'close': option_data.loc[option]['close'].iloc[-1],
                                'volume': option_data.loc[option]['volume'].iloc[-1],
                                'open_interest': option_data.loc[option]['open_interest'].iloc[-1],
                                'implied_volatility': iv
                            }
                            print(f'合约 {option} 初始IV: {iv}')
                    except Exception as e:
                        print(f'处理合约 {option} 出错: {e}')
        else:
            print('未获取到期权数据')
    except Exception as e:
        print(f'获取期权数据出错: {e}')
        context.initial_iv = {}
        context.option_data = {}

    # 获取黄金现货价格作为平值参考
    try:
        previous_date = (context.now - timedelta(days=1)).strftime('%Y%m%d')
        gold_price = get_price('AU9999', start_date=previous_date, end_date=previous_date, fields=['close'])
        if not gold_price.empty:
            if isinstance(gold_price, pd.DataFrame) and 'close' in gold_price.columns:
                context.gold_price = gold_price['close'].iloc[-1]
            else:
                context.gold_price = gold_price['close'].iloc[-1]
            print(f'黄金现货价格: {context.gold_price}')
        else:
            context.gold_price = None
            print('未获取到黄金现货价格')
    except Exception as e:
        print(f'获取黄金现货价格出错: {e}')
        context.gold_price = None
    
    print(f'******* BEFORE TRADING *******')
    print(f'初始隐含波动率计算完成，有效合约数: {len(context.initial_iv)}')


def handle_bar(context, bar_dict):
    if not context.au_options or not context.initial_iv:
        return
    
    # 检查是否已经开仓
    if hasattr(context, 'position_opened') and context.position_opened:
        return
    
    # 获取当前期权的隐含波动率
    current_iv = {}
    fields = ['implied_volatility']
    
    try:
        current_data = get_price(list(context.initial_iv.keys()), start_date=context.now, end_date=context.now, fields=fields, frequency='1m')
        
        if not current_data.empty:
            # 检查数据结构
            if isinstance(current_data, pd.DataFrame) and 'order_book_id' in current_data.columns:
                # 按合约分组处理
                for option in context.initial_iv:
                    try:
                        opt_data = current_data[current_data['order_book_id'] == option]
                        if not opt_data.empty:
                            iv = opt_data['implied_volatility'].iloc[-1]
                            if not pd.isna(iv):
                                current_iv[option] = iv
                    except:
                        pass
            else:
                # 传统的 MultiIndex 结构
                for option in context.initial_iv:
                    try:
                        iv = current_data.loc[option]['implied_volatility'].iloc[-1]
                        if not pd.isna(iv):
                            current_iv[option] = iv
                    except:
                        pass
    except Exception as e:
        print(f'获取当前隐含波动率出错: {e}')
        return
    
    # 计算隐含波动率变化
    iv_increase = {}
    for option, initial in context.initial_iv.items():
        if option in current_iv and initial > 0:
            increase = (current_iv[option] - initial) / initial
            iv_increase[option] = increase
    
    # 检查是否有期权隐含波动率上升超过10%
    if any(increase > 0.1 for increase in iv_increase.values()):
        print(f'******* 隐含波动率上升超过10% *******')
        
        # 选择平值上下10%范围内的期权
        if context.gold_price:
            at_the_money = context.gold_price
            lower_bound = at_the_money * 0.9
            upper_bound = at_the_money * 1.1
            
            # 筛选符合条件的期权
            candidate_options = []
            for option in context.au_options:
                try:
                    # 提取行权价
                    # 尝试不同的合约代码格式解析
                    if 'C' in option:
                        strike_part = option.split('C')[-1]
                    elif 'P' in option:
                        strike_part = option.split('P')[-1]
                    else:
                        # 尝试其他格式
                        continue
                    
                    # 清理行权价部分，移除可能的非数字字符
                    strike_str = ''.join(filter(lambda x: x.isdigit() or x == '.', strike_part))
                    if strike_str:
                        strike_price = float(strike_str)
                        if lower_bound <= strike_price <= upper_bound:
                            # 检查成交量和持仓量
                            if option in context.option_data:
                                volume = context.option_data[option]['volume']
                                open_interest = context.option_data[option]['open_interest']
                                if volume > 0 and open_interest > 0:
                                    candidate_options.append((option, volume + open_interest))
                except Exception as e:
                    print(f'解析期权合约 {option} 出错: {e}')
                    pass
            
            # 按成交量和持仓量之和排序，选择前几个合约
            candidate_options.sort(key=lambda x: x[1], reverse=True)
            selected_options = [opt for opt, _ in candidate_options[:4]]  # 选择前4个合约
            
            # 分离看涨和看跌期权
            call_options = [opt for opt in selected_options if 'C' in opt]
            put_options = [opt for opt in selected_options if 'P' in opt]
            
            # 开双卖头寸
            if call_options and put_options:
                # 选择成交量和持仓量最好的看涨和看跌期权
                best_call = call_options[0]
                best_put = put_options[0]
                
                try:
                    # 开空仓
                    sell_open(best_call, 1)  # 卖出看涨期权
                    sell_open(best_put, 1)   # 卖出看跌期权
                    
                    print(f'开双卖期权头寸:')
                    print(f'卖出看涨期权: {best_call}')
                    print(f'卖出看跌期权: {best_put}')
                    
                    # 标记已开仓
                    context.position_opened = True
                except Exception as e:
                    print(f'开仓出错: {e}')


def after_trading(context):
    pass


if __name__ == "__main__":
    # rqsdk update-data --minbar --tick AU2604 --with-derivatives --smart

    print("开始运行回测...")
    try:
        # 执行回测
        result_dict = run(__config__)
        print("回测完成！")

        # result_dict 通常包含回测结果的数据（如账户详情、交易记录等），具体结构视版本而定
        # 如果配置了 plot=True，回测结束后会自动弹出 matplotlib 窗口显示图表

    except Exception as e:
        print(f"回测过程中发生错误: {e}")
        import traceback

        traceback.print_exc()