# 山寨币异动雷达 V1

## 功能
- 第一轮读取 Binance 全部可交易 USDT 现货交易对的 24 小时行情。
- 对筛选后的高活跃/高异动交易对做 1 小时 K 线深度分析。
- 计算潜在吸筹、拉升突破、出货风险三个启发式分数。
- 对有 Binance USD-M 合约的交易对尝试读取当前 OI 与资金费率。
- 可选接入 CoinGlass API：跨交易所聚合 OI、资金费率、Binance 账户多空比、币种聚合清算历史。

## 重要说明
1. 这不是识别庄家的确定性工具，评分只是筛选线索。
2. 全市场第一轮初筛覆盖全部符合条件的 USDT 现货对；受接口频率和运行时间影响，K 线深度分析只覆盖设置中的前 N 个。
3. CoinGlass API 需要用户自己订阅并取得 API Key。官方文档说明最低 Hobbyist 计划为每月 35 美元（月付），每分钟 30 次请求；不同计划可调用的接口、周期和历史范围不同。清算热力图属于 Professional 等更高权限，本 V1 不伪装成已接入热力图。
4. 没有 CoinGlass Key 时，Binance 数据功能仍可运行。
5. V1 的 Binance OI 当前读取的是当前值，不会假装成 OI 历史变化；表格中的 OI变化暂留空。
6. CoinGlass 查询仅在用户选择单币并点击按钮时触发，避免全市场逐币请求造成额度耗尽。

## 在 Streamlit Community Cloud 部署
1. 将 ZIP 解压。
2. 在 GitHub 新建一个干净仓库，例如 `altcoin-hunter-v1`。
3. 上传 `app.py`、`scanner.py`、`requirements.txt`、`README.md`。
4. 在 Streamlit Community Cloud 创建 App，选择该仓库的 `app.py`。
5. 打开网页后点击“开始全市场扫描”。

## CoinGlass API
在应用左侧输入 CoinGlass API Key。不要把 API Key 写进代码或公开仓库。
官方文档：https://docs.coinglass.com/reference/getting-started-with-your-api
