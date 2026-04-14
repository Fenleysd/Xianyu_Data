"""
闲鱼爬虫配置文件
"""

# 浏览器配置
HEADLESS = False  # 是否无头模式（True:不显示浏览器窗口，False:显示浏览器窗口）
PAGE_LOAD_TIMEOUT = 30  # 页面加载超时时间（秒）

# 访问延迟配置（秒）
MIN_DELAY = 1  # 最小延迟
MAX_DELAY = 3  # 最大延迟

# 滚动加载配置
SCROLL_WAIT_TIME = 3  # 滚动后等待加载时间（秒）

# 弹窗处理配置
ENABLE_LOGIN_POPUP_DETECTION = False  # 是否检测并关闭登录弹窗

# Cookie 登录配置
USE_COOKIE_LOGIN = True  # 是否使用 Cookie 登录
COOKIE_FILE = "xianyu_cookies.json"  # Cookie文件路径

# 文件配置
# EXCEL_INPUT_FILE = "product_links_result0125.xlsx"  # 输入 Excel 文件路径
EXCEL_INPUT_FILE = r"E:\project\xianyu\抓取店铺总出售数量增长\0402\资料0316 - 副本.xlsx"
EXCEL_OUTPUT_FILE = EXCEL_INPUT_FILE  # 输出 Excel 文件路径

# 多线程配置
THREAD_COUNT = 3  # 并发线程数（浏览器实例数）
MAX_RETRY = 1  # 最大重试次数

# 商品详情抓取配置
FAILED_PRODUCTS_OUTPUT_FILE = "采集失败的链接.xlsx"  # 采集失败的商品链接输出文件
ENABLE_IMAGE_DOWNLOAD = True  # 是否下载图片（True:下载图片，False:不下载图片）
IMAGE_SAVE_DIR = "images"  # 主图保存目录
MAX_IMAGE_RETRY = 3  # 主图下载最大重试次数
SELECTOR_WAIT_TIMEOUT = 18  # wait_for_selector 超时时间（秒）

# 日志配置
LOG_DIR = "logs"  # 日志文件保存目录
LOG_LEVEL = "INFO"  # 日志级别：DEBUG, INFO, WARNING, ERROR
