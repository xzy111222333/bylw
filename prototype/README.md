## 研究系统原型

原型读取650条脱敏评语，提供数据浏览、批准分类标准导入、实验配置、方法执行、结果核验和实验留痕。它不把模型建议混入人工参考答案。

启动：在仓库根目录执行 `\.venv\Scripts\python.exe prototype\run-local.py`，然后打开 `http://127.0.0.1:5173/`。

方法执行输入：训练样本和预测样本均为JSONL。训练行包含 `id`、`text`、`label`，预测行包含 `id`、`text`。规则文件是类别编号到短语数组的JSON对象。当前执行器支持关键词规则、三种字符TF-IDF分类器和多数投票组合。

测试：`\.venv\Scripts\python.exe -m unittest discover -s prototype\backend -p "test_*.py" -v`，`cd prototype\frontend; npm run build`，`cd prototype\frontend; npm run test:e2e`。

没有独立人工参考判断时，系统只保存预测、参数、哈希和重复运行一致率，不计算准确率、F1或方法排名。
