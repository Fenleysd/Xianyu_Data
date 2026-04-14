"""
闲鱼爬虫配置文件
"""

# 浏览器配置
HEADLESS = False                # 是否无头模式（True:不显示浏览器窗口，False:显示浏览器窗口）
PAGE_LOAD_TIMEOUT = 30             # 页面加载超时时间（秒）

# 访问延迟配置（秒）
MIN_DELAY = 1                     # 最小延迟
MAX_DELAY = 3                      # 最大延迟

# 滚动加载配置
SCROLL_WAIT_TIME = 3               # 滚动后等待加载时间（秒）

# 弹窗处理配置
ENABLE_LOGIN_POPUP_DETECTION = False   # 是否检测并关闭登录弹窗
POPUP_WAIT_TIME = 12                 # 等待弹窗出现的最长时间（秒）

# Cookie登录配置（保留给其他脚本使用）
USE_COOKIE_LOGIN = True             # 是否使用Cookie登录
COOKIE_FILE = "xianyu_cookies.json"  # Cookie文件路径

# 代理配置
ENABLE_PROXY = False                                      # 是否启用代理
PROXY_PROVIDER = "tianqi"                             # 代理供应商：shenlong / tianqi
PROXY_MIN_REMAINING_SECONDS = 10                          # 代理剩余有效时间阈值（秒）

# 神龙IP代理配置
SHENLONG_PROXY_API_URL = "http://api.shenlongip.com/ip" # 神龙IP提取接口
SHENLONG_PROXY_KEY = ""                                 # 产品key
SHENLONG_PROXY_SIGN = ""                                # 用户签名
SHENLONG_PROXY_ISP = "电信"                             # 运营商：电信/联通/移动
SHENLONG_PROXY_PROTOCOL = 2                               # 协议：1=HTTP, 2=HTTPS
SHENLONG_PROXY_MR = 1                                     # 去重：1=去重
SHENLONG_PROXY_PATTERN = "json"                         # 返回格式：json
SHENLONG_PROXY_NEED = 1100                                # 提取产品编号（按供应商后台填写）
SHENLONG_PROXY_COUNT = 1                                  # 提取数量
SHENLONG_PROXY_TIMEOUT = 10                               # 获取代理接口超时（秒）
SHENLONG_PROXY_MAX_FETCH_RETRIES = 5                      # 获取可用代理的最大重试次数
SHENLONG_PROXY_RETRY_INTERVAL = 0.5                       # 重试间隔（秒）

# 天启IP代理配置（保留）
TIANQI_PROXY_API_URL = "http://api.tianqiip.com/getip"   # 天启IP提取接口
TIANQI_PROXY_SECRET = ""                 # 提取秘钥
TIANQI_PROXY_SIGN = ""   # 用户签名
TIANQI_PROXY_YYS = "电信"                                # 运营商：电信/联通/移动
TIANQI_PROXY_PORT = 2                                     # 协议：1=HTTP, 2=HTTPS, 3=SOCKS5
TIANQI_PROXY_TIME = 3                                     # IP使用时长（3/5/10/15）
TIANQI_PROXY_TIMEOUT = 10                                 # 获取代理接口超时（秒）

# 文件配置
# EXCEL_INPUT_FILE = "product_links_result0125.xlsx"    # 输入Excel文件路径
EXCEL_INPUT_FILE = r"E:\project\xianyu\抓取店铺总出售数量增长\0402\资料0316 - 副本.xlsx"
EXCEL_OUTPUT_FILE = EXCEL_INPUT_FILE  # 输出Excel文件路径

# 多线程配置
THREAD_COUNT = 3                  # 并发线程数（浏览器实例数）
MAX_RETRY = 1                      # 最大重试次数
PRODUCT_TASK_TIMEOUT_SECONDS = 120  # 单个商品采集最大耗时（秒）
PAGE_RECOVER_RETRY = 1              # 页面卡顿时 reload 恢复次数

# 商品详情抓取配置
PRODUCT_DETAIL_OUTPUT_FILE = "资料店铺_20260226_0011product_details.xlsx"  # 商品详情输出文件
FAILED_PRODUCTS_OUTPUT_FILE = "采集失败的链接.xlsx"  # 采集失败的商品链接输出文件
ENABLE_IMAGE_DOWNLOAD = True     # 是否下载图片（True:下载图片，False:不下载图片）
ENABLE_TITLE_DESC_EXTRACTION = True  # 是否采集标题和描述（True:采集，False:不采集）
IMAGE_SAVE_DIR = "images"         # 主图保存目录
MAX_IMAGE_RETRY = 3               # 主图下载最大重试次数
SELECTOR_WAIT_TIMEOUT = 18        # wait_for_selector 超时时间（秒）

# 日志配置
LOG_DIR = "logs"                    # 日志文件保存目录
LOG_LEVEL = "INFO"                  # 日志级别：DEBUG, INFO, WARNING, ERROR
