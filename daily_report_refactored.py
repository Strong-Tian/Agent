#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Product Daily Report Generator
Refactored to support multiple products
"""

import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from datetime import datetime, date, timedelta
from core.database import product_db
from core.perf import perf_core, get_recent_perf
import warnings
import platform
import base64
import os
warnings.filterwarnings('ignore')
os_name = platform.system()

if os_name == 'Windows':
    # 设置中文字体（Windows 常用黑体 SimHei 或微软雅黑 Microsoft YaHei）
    plt.rcParams['font.sans-serif'] = ['SimHei']  # 或者 ['Microsoft YaHei']
elif os_name == 'Darwin':
    # Mac 环境中文字体
    plt.rcParams['font.sans-serif'] = ['Arial Unicode MS']

plt.rcParams['axes.unicode_minus'] = False


class ProductReportGenerator:
    """Base class for generating product reports"""
    
    def __init__(self, product_name, report_date, annual_factor=252):
        self.product_name = product_name
        self.report_date = report_date
        self.annual_factor = annual_factor
        self.strategies = []
        self.product_config = self._get_product_config()
        
    def _get_product_config(self):
        """Get product-specific configuration"""
        configs = {
            "hengyi": {
                "display_name": "衡益1号",
                "strategies": ['期权平价套利策略', '期权多空策略', '资产配置策略', '私募组合'],
                "table_prefix": "hengyi"
            }
        }
        return configs.get(self.product_name, {
            "display_name": self.product_name,
            "strategies": [],
            "table_prefix": self.product_name
        })
    
    def image_to_base64(self, image_path):
        """Convert image to base64 string"""
        with open(image_path, 'rb') as img_file:
            base64_str = base64.b64encode(img_file.read()).decode('utf-8')
        return f'data:image/png;base64,{base64_str}'
    
    def format_money_num(self, x):
        if pd.isna(x):
            return ""
        return "{:,.2f}".format(float(x))
    
    # ----------------------
    # Data Extraction
    # ----------------------
    
    def extract_pnl_data(self, table_name: str):
        """Extract daily PNL data from product.db"""
        
        # Get last 30 days of PNL data
        query = f"""
            SELECT * FROM {table_name} WHERE date <= '{self.report_date.strftime("%Y-%m-%d")}'
            ORDER BY date ASC
        """
        df_pnl = product_db.select_table(query)
        df_pnl.index = pd.to_datetime(df_pnl['date'])
        df_pnl['year'] = df_pnl.index.year
        df_pnl = df_pnl.sort_index(ascending=True)
        
        return df_pnl
    
    # ----------------------
    # Performance Calculation
    # ----------------------
    def calculate_performance_metrics(self, nav_series):
        """Calculate performance metrics using perf_core"""
        return perf_core(nav_series, annual_factor=self.annual_factor)
    
    def calculate_recent_returns(self, nav_series):
        """Calculate recent returns"""
        return get_recent_perf(nav_series.to_frame())
    
    # ----------------------
    # Visualization
    # ----------------------
    def plot_net_value_curve(self, df_stats, df_strategies=None):
        """Plot net value curve with benchmark comparison"""
        
        fig, ax = plt.subplots(figsize=(12, 6))
        
        # Plot product net value
        ax.plot(df_stats.index, df_stats['nav'], label=self.product_config['display_name'], linewidth=2, color='#1f77b4')
        
        # Plot benchmark (if available)
        # For demonstration, we'll use a synthetic benchmark
        benchmark = 1.0 + np.cumsum(np.random.normal(0.0003, 0.008, len(df_stats)))
        ax.plot(df_stats.index, benchmark, label='基准指数', linewidth=2, color='#ff7f0e', linestyle='--')
        
        # Plot strategies if available
        if df_strategies is not None:
            for strategy in df_strategies.columns:
                if strategy == 'date':
                    continue
                ax.plot(df_strategies.index, df_strategies[strategy], label=strategy, linewidth=1.5, alpha=0.7)
        
        ax.set_title(f'{self.product_config["display_name"]} 净值走势图', fontsize=14, fontweight='bold')
        ax.set_xlabel('日期', fontsize=12)
        ax.set_ylabel('净值', fontsize=12)
        ax.grid(True, alpha=0.3)
        ax.legend()
        
        # Format x-axis dates
        ax.xaxis.set_major_formatter(mdates.DateFormatter('%Y-%m-%d'))
        ax.xaxis.set_major_locator(mdates.MonthLocator(interval=2))
        plt.xticks(rotation=45)
        
        plt.tight_layout()
        return fig
    
    def plot_strategy_comparison(self, df_strategies):
        """Plot strategy comparison chart"""
        
        fig, ax = plt.subplots(figsize=(12, 6))
        
        for strategy in df_strategies.columns:
            ax.plot(df_strategies.index, df_strategies[strategy], label=strategy, linewidth=2)
        
        ax.set_title('各子策略净值对比', fontsize=14, fontweight='bold')
        ax.set_xlabel('日期', fontsize=12)
        ax.set_ylabel('累计净值', fontsize=12)
        ax.grid(True, alpha=0.3)
        ax.legend()
        
        ax.xaxis.set_major_formatter(mdates.DateFormatter('%Y-%m-%d'))
        ax.xaxis.set_major_locator(mdates.MonthLocator(interval=2))
        plt.xticks(rotation=45)
        
        plt.tight_layout()
        return fig
    
    def plot_pnl_breakdown(self, df_pnl):
        """Plot PNL breakdown chart：总PNL折线图 + 策略收益堆叠柱状图"""

        fig, ax = plt.subplots(figsize=(14, 9))  # 适当加宽画布
        total_pnl_col = self.product_config['display_name']

        # ===================== 1. 绘制堆叠柱状图（所有策略收益）=====================
        strategies = [col for col in df_pnl.columns
                      if col not in ['date', total_pnl_col]
                      and df_pnl[col].dtype in [np.number, np.float64]]

        bottom_df = df_pnl[strategies].cumsum(axis=1).shift(axis=1, fill_value=0)

        for i, strategy in enumerate(strategies):
            ax.bar(
                df_pnl.index,
                df_pnl[strategy],
                label=strategy,
                bottom=bottom_df[strategy],
                alpha=0.7
            )

        # ===================== 2. 绘制总PNL折线图 =====================
        ax.plot(
            df_pnl.index, df_pnl[total_pnl_col],
            label=total_pnl_col, linewidth=3, color='black', linestyle='-', zorder=5
        )

        # ===================== 3. 优化横轴日期显示 =====================
        # 设置日期格式
        ax.xaxis.set_major_formatter(mdates.DateFormatter('%m-%d'))
        # 每7天显示一个主刻度
        ax.xaxis.set_major_locator(mdates.DayLocator(interval=7))
        # 每天显示一个次刻度（可选）
        ax.xaxis.set_minor_locator(mdates.DayLocator())
        # 旋转标签，避免重叠
        plt.setp(ax.get_xticklabels(), rotation=45, ha='right', fontsize=10)

        # ===================== 图表样式设置 =====================
        ax.set_title(f'{self.product_config["display_name"]} 近 30 天产品收益拆解', fontsize=16, fontweight='bold')
        ax.set_xlabel('日期', fontsize=12)
        ax.set_ylabel('PNL (元)', fontsize=12)
        ax.grid(True, alpha=0.3)
        ax.legend(loc='upper left', fontsize=10)

        plt.tight_layout()
        return fig
    
    # ----------------------
    # Report Generation
    # ----------------------
    def generate_monthly_pnl_table(self, df_pnl):
        """Generate monthly PNL aggregation DataFrame"""
        # Resample data to monthly frequency and sum PNL
        monthly_pnl = df_pnl.resample('M').sum()
        
        # Reset index to get month as a column
        monthly_pnl.reset_index(inplace=True)
        
        # Format date column
        monthly_pnl['date'] = monthly_pnl['date'].dt.strftime('%Y-%m')
        
        # Rename columns
        monthly_pnl.rename(columns={'date': '月份'}, inplace=True)
        
        # Reorder columns
        columns_order = ['月份', self.product_config['display_name']] + self.product_config['strategies']
        monthly_pnl = monthly_pnl[columns_order]

        monthly_pnl.to_excel(f"{self.product_name}_monthly_pnl.xlsx")
        
        return monthly_pnl
    
    def generate_performance_comparison_table(self, strategy_name: str, strategy_navs, benchmark_navs):
        strategy_nav = strategy_navs[strategy_name]
        benchmark_nav = benchmark_navs[strategy_name]

        monthly_strategy_nav = strategy_nav.resample("ME").last()
        monthly_benchmark_nav = benchmark_nav.resample("ME").last()

        strategy_monthly_returns = monthly_strategy_nav.pct_change(1)
        benchmark_monthly_returns = monthly_benchmark_nav.pct_change(1)

        # 填充首位
        strategy_monthly_returns.iloc[0] = (monthly_strategy_nav.iloc[0] / monthly_strategy_nav.iloc[0] - 1)
        benchmark_monthly_returns.iloc[0] = (monthly_benchmark_nav.iloc[0] / monthly_benchmark_nav.iloc[0] - 1)

        # 构建DataFrame
        df = pd.DataFrame({
            'year': strategy_monthly_returns.index.year,
            'month': strategy_monthly_returns.index.month,
            'strategy_return': strategy_monthly_returns.values,
            'benchmark_return': benchmark_monthly_returns.values
        })

        # 按年份分组
        years = df['year'].unique()
        data = []

        for year in years:
            year_df = df[df['year'] == year]
            # 策略行
            strategy_row = [f"{year} - 策略"]
            for month in range(1, 13):
                return_val = year_df[year_df['month'] == month]['strategy_return'].values
                if len(return_val) > 0:
                    strategy_row.append(f"{return_val[0]:.2%}")
                else:
                    strategy_row.append("-")
            data.append(strategy_row)

            # 基准行
            benchmark_row = [f"{year} - 基准"]
            for month in range(1, 13):
                return_val = year_df[year_df['month'] == month]['benchmark_return'].values
                if len(return_val) > 0:
                    benchmark_row.append(f"{return_val[0]:.2%}")
                else:
                    benchmark_row.append("-")
            data.append(benchmark_row)

        # 创建最终DataFrame
        columns = ['产品净值表现'] + [str(i) for i in range(1, 13)]
        result_df = pd.DataFrame(data, columns=columns)

        return result_df
    
    def generate_daily_report(self):
        """Generate complete daily report"""
        
        print(f"Generating daily report for {self.product_config['display_name']} on {self.report_date}...")
        
        # Step 1: Extract data
        df_stats = self.extract_pnl_data(table_name=f"{self.product_config['table_prefix']}_strategy_navs")
        df_navs = df_stats.pivot(columns="strategy_name", values="nav")
        product_nav = df_navs[self.product_config['display_name']]

        product_nav.plot(figsize=(12, 6))
        plt.savefig(f"{self.product_name}_历史日度净值.png")

        df_benchmark = self.extract_pnl_data(table_name=f"{self.product_config['table_prefix']}_benchmark_navs")
        df_benchmark_navs = df_benchmark.pivot(columns="strategy_name", values="nav")
        product_benchmark_nav = df_benchmark_navs[self.product_config['display_name']]
        
        # Step 2: Calculate performance metrics
        product_perf = self.calculate_performance_metrics(product_nav)
        
        # Step 3: Extract strategy data
        strategies = self.product_config['strategies']
        
        # Step 4: Calculate strategy metrics
        strategy_metrics = {}
        for strategy in strategies:
            strategy_nav = df_navs[strategy]
            strategy_nav = strategy_nav.dropna()
            strategy_metrics[strategy] = self.calculate_performance_metrics(strategy_nav)

        strategy_metrics[self.product_config['display_name']] = product_perf
        
        # Step 5: Extract PNL data
        df_pnl = df_stats.pivot(columns="strategy_name", values="pnl")
        
        # Step 6: Generate visualizations
        pnl_fig = self.plot_pnl_breakdown(df_pnl)
        
        # Save figures
        pnl_fig.savefig(f'{self.product_name}_pnl_breakdown.png', dpi=300, bbox_inches='tight')
        
        # Step 7: Load attribution images
        
        # Convert images to base64
        base64_images = {}
        for name in ["整体产品"] + strategies:
            path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "attribution", f"{self.product_config['display_name']} - {name} 累计净值与基准比较.png")
            if os.path.exists(path):
                base64_images[name] = self.image_to_base64(path)
            else:
                print(f"Warning: Image {path} not found")
                base64_images[name] = ''

        # Prepare base64 variables for f-string
        base64_product_nav = base64_images['整体产品']
        base64_pcp_nav = base64_images.get('期权平价套利策略', '')
        base64_option_ls_nav = base64_images.get('期权多空策略', '')
        base64_pf_ls_nav = base64_images.get('私募组合', '')
        base64_pnl_breakdown = self.image_to_base64(f'{self.product_name}_pnl_breakdown.png')

        monthly_pnl = self.generate_monthly_pnl_table(df_pnl)
        styled_monthly_pnl = monthly_pnl.style.hide(axis="index").format(
                formatter=self.format_money_num,
                subset=monthly_pnl.select_dtypes(include=['number']).columns
            )
        
        # Step 8: Compile HTML report content
        report_content = f"""
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>产品日报 - {self.product_config['display_name']}</title>
    <style>
        body {{
            font-family: 'Microsoft YaHei', sans-serif;
            margin: 0;
            padding: 20px;
            background-color: #f5f5f5;
        }}
        .container {{
            max-width: 1200px;
            margin: 0 auto;
            background-color: white;
            padding: 30px;
            border-radius: 8px;
            box-shadow: 0 2px 10px rgba(0,0,0,0.1);
        }}
        h1 {{
            color: #2c3e50;
            text-align: center;
            margin-bottom: 30px;
            font-size: 24px;
        }}
        h2 {{
            color: #34495e;
            margin-top: 40px;
            margin-bottom: 20px;
            font-size: 20px;
            border-bottom: 2px solid #3498db;
            padding-bottom: 10px;
        }}
        h3 {{
            color: #34495e;
            margin-top: 30px;
            margin-bottom: 15px;
            font-size: 18px;
        }}
        .report-info {{
            background-color: #ecf0f1;
            padding: 15px;
            border-radius: 5px;
            margin-bottom: 30px;
            font-size: 14px;
        }}
        .report-info p {{
            margin: 5px 0;
        }}
        table {{
            width: 100%;
            border-collapse: collapse;
            margin-bottom: 20px;
            font-size: 14px;
        }}
        table, th, td {{
            border: 1px solid #ddd;
        }}
        th, td {{
            padding: 12px;
            text-align: left;
        }}
        th {{
            background-color: #3498db;
            color: white;
            font-weight: bold;
        }}
        tr:nth-child(even) {{
            background-color: #f9f9f9;
        }}
        tr:hover {{
            background-color: #f5f5f5;
        }}
        /* Ensure proportional width for columns */
        table.performance-comparison th:first-child,
        table.performance-comparison td:first-child {{
            width: calc(100% * 1.5 / 13.5); /* 1.5x wider than month columns */
            text-align: left;
        }}
        table.performance-comparison th:nth-child(n+2),
        table.performance-comparison td:nth-child(n+2) {{
            width: calc(100% / 13.5); /* Month columns have equal width */
            text-align: center;
        }}
        .chart-container {{
            text-align: center;
            margin: 30px 0;
        }}
        .chart-container img {{
            max-width: 100%;
            height: auto;
            border: 1px solid #ddd;
            border-radius: 5px;
            box-shadow: 0 2px 5px rgba(0,0,0,0.1);
        }}
        .data-note {{
            background-color: #f8f9fa;
            padding: 15px;
            border-left: 4px solid #3498db;
            margin-top: 30px;
            font-size: 14px;
            color: #666;
        }}
    </style>
</head>
<body>
    <div class="container">
        <h1>产品日报 - {self.product_config['display_name']}</h1>
        
        <div class="report-info">
            <p><strong>报告日期:</strong> {self.report_date}</p>
            <p><strong>更新时间:</strong> {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>
        </div>

        <h2>第一部分：产品最新净值表现</h2>
        
        <h3>1. 产品总体净值展示</h3>
        
        <h4>关键指标</h4>
        <table>
            <tr>
                <th>指标</th>
                <th>数值</th>
            </tr>
            <tr>
                <td>最新净值</td>
                <td>{product_nav.iloc[-1]:.4f}</td>
            </tr>
            <tr>
                <td>当日涨跌幅</td>
                <td>{(product_nav.iloc[-1]/product_nav.iloc[-2]-1):.2%}</td>
            </tr>
            <tr>
                <td>近一周收益率</td>
                <td>{(product_nav.iloc[-1]/product_nav.iloc[-6]-1):.2%}</td>
            </tr>
            <tr>
                <td>近一月收益率</td>
                <td>{(product_nav.iloc[-1]/product_nav.iloc[-22]-1):.2%}</td>
            </tr>
            <tr>
                <td>YTD收益率</td>
                <td>{(product_nav.iloc[-1]/product_nav.loc[pd.Timestamp("2025-12-31")]-1):.2%}</td>
            </tr>
        </table>
        
        <h4>详细绩效指标</h4>
        <table>
            <tr>
                <th>指标</th>
                <th>数值</th>
            </tr>
            <tr>
                <td>起始时间</td>
                <td>{product_perf['起始时间']}</td>
            </tr>
            <tr>
                <td>截止时间</td>
                <td>{product_perf['截止时间']}</td>
            </tr>
            <tr>
                <td>年化收益率</td>
                <td>{product_perf['年化收益率']:.2%}</td>
            </tr>
            <tr>
                <td>年化波动率</td>
                <td>{product_perf['年化波动率']:.2%}</td>
            </tr>
            <tr>
                <td>夏普比率</td>
                <td>{product_perf['夏普比率']:.3f}</td>
            </tr>
            <tr>
                <td>索提诺比率</td>
                <td>{product_perf['索提诺比率']:.3f}</td>
            </tr>
            <tr>
                <td>最大回撤</td>
                <td>{product_perf['最大回撤']:.2%}</td>
            </tr>
            <tr>
                <td>回撤修复天数</td>
                <td>{product_perf['回撤修复天数']:.0f}</td>
            </tr>
            <tr>
                <td>卡玛比率</td>
                <td>{product_perf['卡玛比率']:.3f}</td>
            </tr>
        </table>

        <h2>第二部分：净值走势图</h2>
        <div class="chart-container">
            <img src="{base64_product_nav}" alt="产品净值表现">
        </div>
        
        <table class="performance-comparison">
            {self.generate_performance_comparison_table(strategy_name=self.product_config['display_name'], strategy_navs=df_navs, benchmark_navs=df_benchmark_navs).to_html(index=False, classes='performance-comparison', border=0)}
        </table>
        
        <h2>第三部分：产品及子策略净值表现展示</h2>
        
        <h3>各子策略关键指标</h3>
        <table>
            <tr>
                <th>子策略名称</th>
                <th>年化收益率</th>
                <th>年化波动率</th>
                <th>夏普比率</th>
                <th>最大回撤</th>
                <th>卡玛比率</th>
            </tr>
"""
        
        # Add strategy metrics rows
        for name, metrics in strategy_metrics.items():
            report_content += f"""
            <tr>
                <td>{name}</td>
                <td>{metrics['年化收益率']:.2%}</td>
                <td>{metrics['年化波动率']:.2%}</td>
                <td>{metrics['夏普比率']:.3f}</td>
                <td>{metrics['最大回撤']:.2%}</td>
                <td>{metrics['卡玛比率']:.3f}</td>
            </tr>
"""
        
        report_content += f"""
        </table>
        
"""
        
        # Add strategy charts
        for strategy in strategies:
            if strategy in base64_images:
                report_content += f"""
        <div class="chart-container">
            <img src="{base64_images[strategy]}" alt="子策略-{strategy}">
        </div>
"""
        
        report_content += f"""
        <h2>第四部分：产品收益拆解</h2>
        
        <h3>最近20天日度PNL数据</h3>
        <table>
            <tr>
                <th>日期</th>
                <th>总PNL</th>
"""
        
        # Add strategy columns
        for strategy in strategies:
            report_content += f"                <th>{strategy}</th>\n"
        
        report_content += f"            </tr>"
        
        # Add PNL data rows
        for date, row in df_pnl.iloc[-20:].iterrows():
            report_content += f"            <tr>\n                <td>{date.strftime('%Y-%m-%d')}</td>\n"
            report_content += f"                <td>{row.get('total_pnl', row.get(self.product_config['display_name'], 0)):,.2f}</td>\n"
            for strategy in strategies:
                report_content += f"                <td>{row.get(strategy, 0):,.2f}</td>\n"
            report_content += f"            </tr>\n"
        
        report_content += f"""
        </table>
        
        <h3>收益拆解走势图</h3>
        <div class="chart-container">
            <img src="{base64_pnl_breakdown}" alt="收益拆解走势图">
        </div>
        
        <h3>各策略月度收益汇总</h3>
        <table>
            {styled_monthly_pnl.to_html(index=False, border=0)}
        </table>
               
        <div class="data-note">
            <strong>数据说明：</strong>
            <ul>
                <li>本报告数据来源于产品估值表和交易系统</li>
                <li>绩效指标计算基于净值序列，年化因子为{self.annual_factor}</li>
                <li>策略收益拆分基于归因系统计算结果</li>
            </ul>
        </div>
    </div>
</body>
</html>
"""
        
        # Save HTML report
        with open(f"{self.product_name}_日度报告_{self.report_date.strftime('%Y-%m-%d')}.html", 'w', encoding='utf-8') as f:
            f.write(report_content)
        
        print(f"Report generated successfully: {self.product_name}_日度报告_{self.report_date.strftime('%Y-%m-%d')}.html")


# Example usage
if __name__ == "__main__":
    # Generate report for hengyi
    report_date = datetime.now()
    generator = ProductReportGenerator("hengyi", report_date)
    generator.generate_daily_report()
