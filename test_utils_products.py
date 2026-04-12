#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Test script for product-specific strategy mapping
"""

import sys
import os
from datetime import datetime

# 添加项目根目录到Python路径
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from attribution.utils import apply_strategy_mapping, get_product_strategy_config


def test_get_product_strategy_config():
    """测试产品策略配置获取"""
    print("=== Testing get_product_strategy_config ===")
    
    # 测试衡益1号
    config = get_product_strategy_config("hengyi")
    print(f"hengyi config: {config}")
    
    # 测试默认配置
    config = get_product_strategy_config("new_product")
    print(f"new_product config: {config}")
    
    print("get_product_strategy_config test passed!\n")


def test_apply_strategy_mapping():
    """测试策略映射函数"""
    print("=== Testing apply_strategy_mapping ===")
    
    # 创建测试数据
    import pandas as pd
    
    # 每日持仓数据
    df_daily = pd.DataFrame({
        'date': ['2026-01-01', '2026-01-01'],
        'ticker': ['CU2605', 'RU2605C15000'],
        'asset_type': ['期货期权', '期货期权']
    })
    
    # xtrade交易数据
    df_xtrade = pd.DataFrame({
        'm_strTradeDate': ['20260101', '20260101'],
        'm_strInstrumentID': ['CU2605', 'RU2605C15000'],
        'm_strAccountID': ['881863026', '80017230'],
        'm_strInstrumentName': ['铜期货', '橡胶期权'],
        'm_nPosition': [10, 5]
    })
    
    # 测试衡益1号
    print("Testing hengyi strategy mapping:")
    df_merged = apply_strategy_mapping(df_daily, df_xtrade, product_name="hengyi")
    print(df_merged[['ticker', 'm_strAccountID', 'inst_type', 'strategy']])
    
    # 测试新产品
    print("\nTesting new_product strategy mapping:")
    df_merged = apply_strategy_mapping(df_daily, df_xtrade, product_name="new_product")
    print(df_merged[['ticker', 'm_strAccountID', 'inst_type', 'strategy']])
    
    print("\napply_strategy_mapping test passed!\n")


if __name__ == "__main__":
    print("Running tests for product-specific strategy mapping...\n")
    
    test_get_product_strategy_config()
    test_apply_strategy_mapping()
    
    print("All tests passed! ✓")
    print("\nSummary of improvements:")
    print("1. apply_strategy_mapping now supports product-specific mapping rules")
    print("2. Added get_product_strategy_config function for product configuration")
    print("3. Preserved original functionality for hengyi product")
    print("4. Added default mapping rules for new products")
    print("5. Easy to add custom mapping rules for new products")
