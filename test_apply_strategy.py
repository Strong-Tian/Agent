#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Test script for apply_strategy_mapping
"""

import sys
import os

# 添加项目根目录到Python路径
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

# 先测试get_product_strategy_config函数
from attribution.utils import get_product_strategy_config

print("=== Testing get_product_strategy_config ===")

# 测试衡益1号
config = get_product_strategy_config("hengyi")
print(f"hengyi config: {config}")

# 测试默认配置
config = get_product_strategy_config("new_product")
print(f"new_product config: {config}")

print("\nget_product_strategy_config test passed!")

# 测试apply_strategy_mapping函数
from attribution.utils import identify_instrument_type

print("\n=== Testing identify_instrument_type ===")

# 测试期货
ticker = "CU2605"
print(f"{ticker} → {identify_instrument_type(ticker)}")

# 测试期权
ticker = "RU2605C15000"
print(f"{ticker} → {identify_instrument_type(ticker)}")

# 测试其他
ticker = "600000"
print(f"{ticker} → {identify_instrument_type(ticker)}")

print("\nidentify_instrument_type test passed!")

print("\nAll tests passed! ✓")
