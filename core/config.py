import os


DATA_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data")

PRODUCT_DB_PATH = os.path.join(DATA_DIR, "product.db")
