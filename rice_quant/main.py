from rqalpha import run
import rqdatac
import os

rqdatac.init()



# 1. 准备配置字典
# 对应命令行: rqalpha-plus run -f ... -s ... -e ... -fq ... --plot --account stock 100000
config = {
    "base": {
        # 策略文件路径 (-f)
        "strategy_file": r"D:\Projects\Agent\rice_quant\examples\option_long_short.py",
        # 开始日期 (-s)
        "start_date": "20260210",
        # 结束日期 (-e)
        "end_date": "20260310",
        # 频率 (-fq): 1m 代表分钟线，1d 代表日线
        "frequency": "1m",
        # 账户类型及初始资金 (--account stock 100000)
        # 格式：{账户类型: 初始资金}
        "accounts": {
            # "stock": 1000000
            "future": 1000000
        },
        # (可选) 基准标的，默认为 '000300.XSHG' (沪深300)，可根据需要修改
        # "benchmark": "000300.XSHG",

        # (可选) 如果数据 bundle 不在默认位置，需指定
        # "data_bundle_path": "~/.rqalpha/data_bundle",
    },
    "extra": {
        # 是否绘制图表 (--plot)
        "plot": True,
        # 日志级别 (info, warning, error, etc.)
        "log_level": "info",
        # (可选) 用户自定义系统模块加载路径
        # "user_system_log_disabled": False,
    },
    "mod": {
        # 启用哪些模块，通常默认即可，如果需要特定功能可在此配置
        # 例如启用分析模块以生成详细报告
        "sys_analyser": {
            "enabled": True,
            # 输出报告目录
            # "output_file": "report.pkl",
            # 是否生成绘图数据 (配合 extra.plot=True 使用)
            "plot": True
        },
        "sys_progress": {
            "enabled": True,
            "show": True  # 显示进度条
        }
    }
}

# 2. 运行回测
if __name__ == "__main__":
    print("开始运行回测...")
    try:
        # 执行回测
        result_dict = run(config)
        print("回测完成！")

        # result_dict 通常包含回测结果的数据（如账户详情、交易记录等），具体结构视版本而定
        # 如果配置了 plot=True，回测结束后会自动弹出 matplotlib 窗口显示图表

    except Exception as e:
        print(f"回测过程中发生错误: {e}")
        import traceback

        traceback.print_exc()
