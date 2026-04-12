# Ricequant API 文档规则说明

1. 本项目包含 Ricequant SDK 文档索引（为 docs/document_index.md）；
2. 所有 Ricequant 相关开发，必须先查阅文档索引里的链接；
3. 使用 URL 访问官方文档，仅读取与当前任务相关部分内容。
4. 不允许凭经验推断 API 行为，必须以文档内容为准；
5. 如果索引中缺失说明，需要先询问用户确认；
6. 输出代码必须遵循 Python 风格、错误处理和模块化结构，必须选用Python3.6+语法；
7. agent 可以在查看文档之后（需要时）直接在终端尝试调用 rqdatac 的API 以了解和确认使用方法，如 python -c "import rqdatac; rqdatac.init(); print(rqdatac.all_instruments())" 或 python -c "import rqdatac; rqdatac.init(); help(rqdatac.get_trading_dates)"。