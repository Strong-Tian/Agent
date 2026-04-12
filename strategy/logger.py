import logging
import os


logger = None


def setup_logger(context):
    global logger

    report_dir = "strategy_report"
    if not os.path.exists(report_dir):
        os.makedirs(report_dir)

    log_date = context.now.strftime('%Y%m%d')
    log_filename = os.path.join(report_dir, f"strategy_log_{log_date}.log")

    if os.path.exists(log_filename):
        try:
            with open(log_filename, 'w', encoding='utf-8') as f:
                f.write('')
        except Exception:
            pass

    logger = logging.getLogger("star50_option_strategy")
    logger.setLevel(logging.INFO)

    if logger.handlers:
        logger.handlers.clear()

    file_handler = logging.FileHandler(log_filename, encoding='utf-8')
    file_handler.setLevel(logging.INFO)

    formatter = logging.Formatter(
        '%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    return logger


def log_info(message):
    if logger:
        logger.info(message)
    print(message)


def log_warning(message):
    if logger:
        logger.warning(message)
    print(f"警告: {message}")


def log_error(message):
    if logger:
        logger.error(message)
    print(f"错误: {message}")
