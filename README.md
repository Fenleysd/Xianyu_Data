# 闲鱼数据采集项目

本项目用于批量采集闲鱼店铺与商品数据，主要基于 Playwright 实现。

## 首次运行

第一次使用时，请先运行：

```bash
python test_cookie_login.py
```

作用：

- 打开闲鱼页面，手动完成登录
- 保存本地登录状态到 `xianyu_state.json`
- 后续主脚本会优先复用这个登录状态

说明：

- 仓库中的 `xianyu_cookies.json` 已清空为安全占位内容
- 仓库中的 `xianyu_state.json` 已清空为无登录态占位内容
- 如果没有 `images/` 或 `slider_debug/` 目录，脚本会在运行时自动创建

## 环境准备

建议先安装依赖：

```bash
pip install selenium requests pandas openpyxl playwright
playwright install
```

主要运行参数在 `config.py` 中维护，重点包括：

- `EXCEL_INPUT_FILE`：输入 Excel 路径
- `EXCEL_OUTPUT_FILE`：输出 Excel 基准路径
- `THREAD_COUNT`：并发线程数
- `HEADLESS`：是否无头运行
- `ENABLE_IMAGE_DOWNLOAD`：是否下载商品图片

## 主要脚本

### 1. `xianyu_product_scraper_playwright.py`

用途：按店铺批量抓取商品链接。

输入：

- `config.EXCEL_INPUT_FILE` 指向的 Excel
- Excel 至少需要前 2 列
- 第 1 列：店铺名称
- 第 2 列：店铺链接

输出：

- 在 `config.EXCEL_OUTPUT_FILE` 所在目录生成带时间戳的结果文件
- 输出文件名格式通常为：`原文件名_YYYYMMDD_HHMM.xlsx`
- 输出列为：
  - `shop_name`
  - `shop_url`
  - `product_link`
- 日志输出到 `logs/`
- 若触发滑块调试，调试文件输出到 `slider_debug/`

### 2. `xianyu_product_detail_scraper_playwright.py`

用途：按商品链接批量抓取商品详情。

输入：

- `config.EXCEL_INPUT_FILE` 指向的 Excel
- Excel 至少需要前 3 列
- 第 1 列：店铺名称
- 第 2 列：店铺链接
- 第 3 列：商品链接

输出：

- 在 `config.EXCEL_OUTPUT_FILE` 所在目录生成详情结果文件
- 输出文件名格式通常为：`原文件名_详情_YYYYMMDD_HHMM.xlsx`
- 输出列为：
  - `shop_name`
  - `shop_url`
  - `product_link`
  - `title`
  - `description`
  - `want_count`
  - `view_count`
  - `image_paths`
- 失败商品会额外输出到 `config.FAILED_PRODUCTS_OUTPUT_FILE`
- 当 `ENABLE_IMAGE_DOWNLOAD=True` 时，商品图片会下载到 `images/`
- 日志输出到 `logs/`
- 若触发滑块调试，调试文件输出到 `slider_debug/`

### 3. `xianyu_scraper.py`

用途：按店铺抓取店铺累计卖出数量。

输入：

- `config.EXCEL_INPUT_FILE` 指向的 Excel
- Excel 至少需要前 2 列
- 第 1 列：店铺名称
- 第 2 列：店铺链接

输出：

- 在 `config.EXCEL_OUTPUT_FILE` 所在目录生成带时间戳的结果文件
- 输出文件名格式通常为：`原文件名_YYYYMMDD_HHMM.xlsx`
- 输出列为：
  - `shop_name`
  - `shop_url`
  - `sales_count`
- 日志输出到 `logs/`
- 若触发滑块调试，调试文件输出到 `slider_debug/`

### 4. `xianyu_shop_summary_scraper_playwright.py`

用途：根据商品链接反查店铺摘要信息。

输入：

- `config.EXCEL_INPUT_FILE` 指向的 Excel
- 脚本按无表头方式读取数据，并跳过第一行
- 默认从第 2 列读取商品链接

输出：

- 在输入 Excel 同目录生成结果文件：`店铺采集_YYYYMMDD_HHMM.xlsx`
- 输出列为：
  - `shop_name`
  - `shop_url`
  - `sold_count`
  - `on_sale_count`
- 失败商品链接会额外输出到 `config.FAILED_PRODUCTS_OUTPUT_FILE`
- 如果本地存在 `抓取店铺名称和链接/已有店铺` 目录，脚本会按店铺 ID 去重
- 日志输出到 `logs/`
- 若触发滑块调试，调试文件输出到 `slider_debug/`

## 其他辅助脚本

### `test_cookie_login.py`

用途：首次登录、检查登录态、重新保存 `xianyu_state.json`。

典型使用：

```bash
python test_cookie_login.py
```

如需强制走纯手动登录模式：

```bash
python test_cookie_login.py --manual
```

### `test_cookie_open.py`

用途：用于本地验证当前登录态是否还能正常打开目标页面。

## 建议流程

1. 先在 `config.py` 中设置输入输出路径与并发参数
2. 首次运行先执行 `python test_cookie_login.py`
3. 需要店铺商品链接时运行 `python xianyu_product_scraper_playwright.py`
4. 需要商品详情时运行 `python xianyu_product_detail_scraper_playwright.py`
5. 需要店铺累计销量时运行 `python xianyu_scraper.py`
6. 需要店铺摘要时运行 `python xianyu_shop_summary_scraper_playwright.py`

## 仓库说明

仓库默认不提交以下运行产物：

- `logs/`
- `images/`
- `slider_debug/`
- `tools/`
- `venv/`
- 各类运行时导出的 Excel 文件

如需更换代理、输入文件、输出文件、线程数等，请统一在 `config.py` 中修改。
