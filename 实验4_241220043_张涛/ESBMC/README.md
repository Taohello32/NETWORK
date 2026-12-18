# ESBMC 形式化验证说明

本项目为 Python CLI + JSON 文件系统。ESBMC 对 Python 动态类型、JSON 文件 I/O
和 difflib 等标准库的形式化建模支持有限，完整验证成本高。

依据实验说明“无法使用形式化工具时另选一个静态分析工具”，本实验以
Pylint/Bandit 作为替代静态分析，结果见：

- ../project/analyze/Pylint/
- ../project/analyze/Bandit/

本目录下的 true_positive.json / false_positive.json 为替代工具的汇总记录。
