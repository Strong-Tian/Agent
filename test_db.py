#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Test database operations
"""

from core.database import product_db
import pandas as pd
import numpy as np

def test_strategy_daily_nav():
    """Test strategy daily nav table operations"""
    
    print("Testing strategy_daily_nav table...")
    
    # Create sample data
    dates = pd.date_range(start='2026-03-01', end='2026-03-20', freq='B')
    df_sample = pd.DataFrame({
        'date': dates.strftime('%Y-%m-%d'),
        '股票多头': 1.0 + np.cumsum(np.random.normal(0.0005, 0.01, len(dates))),
        '债券增强': 1.0 + np.cumsum(np.random.normal(0.0003, 0.005, len(dates)))
    })
    
    # Check if table exists
    table_exists = product_db.table_exists('strategy_daily_nav')
    print(f"Table exists: {table_exists}")
    
    if not table_exists:
        # Create table with date as primary key
        create_table_sql = """
            CREATE TABLE strategy_daily_nav (
                date TEXT PRIMARY KEY
            )
        """
        product_db.execute(create_table_sql)
        print("Table created successfully")
    
    # Insert sample data
    product_db.upsert_to_sqlite(df_sample, 'strategy_daily_nav', mode='replace')
    print("Sample data inserted successfully")
    
    # Query the data
    df_query = product_db.select_table("SELECT * FROM strategy_daily_nav")
    print(f"\nQuery result ({len(df_query)} rows):")
    print(df_query.head())
    
    return True

if __name__ == "__main__":
    try:
        test_strategy_daily_nav()
        print("\n✅ All tests passed!")
    except Exception as e:
        print(f"\n❌ Test failed: {e}")
        import traceback
        traceback.print_exc()