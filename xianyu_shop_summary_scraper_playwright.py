import re
import time
import json
import random
from datetime import datetime
from typing import Optional, Dict, List
from urllib.parse import urlparse, parse_qs

import pandas as pd
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError

import config
import logging
import os
import threading
import queue

from xianyu_slider_solver import handle_slider_if_present


class ProductDeletedException(Exception):
    """商品已被删除或下架异常"""
    pass


def load_cookies(filepath: str) -> Optional[List[Dict]]:
    """从文件加载Cookie"""
    if not os.path.exists(filepath):
        return None
    try:
        with open(filepath, 'r', encoding='utf-8') as f:
            cookies = json.load(f)
        return cookies
    except Exception as e:
        logging.getLogger('XianyuShopSummaryScraper').warning(f"加载Cookie失败: {e}")
        return None


def get_valid_state_file_path(filepath: str = "xianyu_state.json") -> Optional[str]:
    """获取可用的storage_state文件路径，不可用则返回None"""
    try:
        if not os.path.exists(filepath):
            return None
        if os.path.getsize(filepath) == 0:
            return None
        return os.path.abspath(filepath)
    except Exception as e:
        logging.getLogger('XianyuShopSummaryScraper').warning(f"检查storage_state失败: {e}")
        return None


# ==================== User-Agent池 ====================
USER_AGENT_POOL = [
    # Chrome 120+ Windows
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    # Chrome 120+ Mac
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36",
    # Edge Windows
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36 Edg/122.0.0.0",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36 Edg/121.0.0.0",
]


def get_random_user_agent() -> str:
    """随机获取User-Agent"""
    return random.choice(USER_AGENT_POOL)


# ==================== WebGL指纹伪装脚本 ====================
WEBGL_SPOOF_SCRIPT = """
() => {
    // WebGL指纹伪装
    const getParameterProxyHandler = {
        apply: function(target, thisArg, args) {
            const param = args[0];
            const gl = thisArg;
            
            // UNMASKED_VENDOR_WEBGL
            if (param === 37445) {
                return 'Google Inc. (NVIDIA)';
            }
            // UNMASKED_RENDERER_WEBGL
            if (param === 37446) {
                const renderers = [
                    'ANGLE (NVIDIA, NVIDIA GeForce GTX 1060 Direct3D11 vs_5_0 ps_5_0, D3D11)',
                    'ANGLE (NVIDIA, NVIDIA GeForce GTX 1650 Direct3D11 vs_5_0 ps_5_0, D3D11)',
                    'ANGLE (NVIDIA, NVIDIA GeForce RTX 2060 Direct3D11 vs_5_0 ps_5_0, D3D11)',
                    'ANGLE (NVIDIA, NVIDIA GeForce GTX 1080 Direct3D11 vs_5_0 ps_5_0, D3D11)',
                    'ANGLE (Intel, Intel(R) UHD Graphics 630 Direct3D11 vs_5_0 ps_5_0, D3D11)',
                ];
                return renderers[Math.floor(Math.random() * renderers.length)];
            }
            return target.apply(thisArg, args);
        }
    };
    
    // 劫持WebGL getParameter
    if (WebGLRenderingContext.prototype.getParameter) {
        WebGLRenderingContext.prototype.getParameter = new Proxy(
            WebGLRenderingContext.prototype.getParameter,
            getParameterProxyHandler
        );
    }
    
    if (typeof WebGL2RenderingContext !== 'undefined' && WebGL2RenderingContext.prototype.getParameter) {
        WebGL2RenderingContext.prototype.getParameter = new Proxy(
            WebGL2RenderingContext.prototype.getParameter,
            getParameterProxyHandler
        );
    }
    
    // Canvas指纹噪声注入
    const originalToDataURL = HTMLCanvasElement.prototype.toDataURL;
    HTMLCanvasElement.prototype.toDataURL = function(type) {
        // 添加轻微噪声
        if (this.width > 0 && this.height > 0) {
            const ctx = this.getContext('2d');
            if (ctx) {
                const imageData = ctx.getImageData(0, 0, this.width, this.height);
                const data = imageData.data;
                // 添加随机噪声（不影响视觉效果）
                for (let i = 0; i < data.length; i += 4) {
                    // 随机改变1-2个像素的最低位
                    if (Math.random() < 0.001) {
                        data[i] = data[i] ^ 1;
                        data[i + 1] = data[i + 1] ^ 1;
                    }
                }
                ctx.putImageData(imageData, 0, 0);
            }
        }
        return originalToDataURL.apply(this, arguments);
    };
    
    // 隐藏webdriver属性
    Object.defineProperty(navigator, 'webdriver', {
        get: () => undefined
    });
    
    // 伪装plugins
    Object.defineProperty(navigator, 'plugins', {
        get: () => [
            { name: 'Chrome PDF Plugin', filename: 'internal-pdf-viewer', description: 'Portable Document Format' },
            { name: 'Chrome PDF Viewer', filename: 'mhjfbmdgcfjbbpaeojofohoefgiehjai', description: '' },
            { name: 'Native Client', filename: 'internal-nacl-plugin', description: '' }
        ]
    });
    
    // 伪装languages
    Object.defineProperty(navigator, 'languages', {
        get: () => ['zh-CN', 'zh', 'en-US', 'en']
    });
    
    // 伪装platform
    Object.defineProperty(navigator, 'platform', {
        get: () => 'Win32'
    });
    
    // 伪装hardwareConcurrency
    Object.defineProperty(navigator, 'hardwareConcurrency', {
        get: () => 8
    });
    
    // 伪装deviceMemory
    Object.defineProperty(navigator, 'deviceMemory', {
        get: () => 8
    });
    
    // 隐藏自动化特征
    window.chrome = {
        runtime: {}
    };
    
    // 覆盖permissions查询
    const originalQuery = window.navigator.permissions.query;
    window.navigator.permissions.query = (parameters) => (
        parameters.name === 'notifications' ?
            Promise.resolve({ state: Notification.permission }) :
            originalQuery(parameters)
    );
    
    console.log('[Anti-Detection] WebGL fingerprint spoofing applied');
}
"""


SHOP_NAME_XPATH = '//*[@id="content"]/div[2]/div[1]/a/div/div[2]/div[1]/div[1]'
SHOP_SOLD_COUNT_XPATH = '//*[@id="content"]/div[2]/div[1]/a/div/div[2]/div[2]/div[7]'
SHOP_CARD_IMAGE_XPATH = '//*[@id="content"]/div[2]/div[1]/a/div/div[1]/img'
ON_SALE_OUTER_XPATH = '//*[@id="content"]/div[2]/div/div/div/div[4]/div[1]/div/div[1]/div[2]'
ON_SALE_OUTER_CSS = '#content > div.personal--b5L38iZ7 > div > div > div > div.container--G4WCI4_c > div.tabWrap--X_QWjLaj > div > div.filterTab--Mo6nzA8v > div:nth-child(2)'



class ThreadIPFilter(logging.Filter):
    """自定义日志过滤器，添加线程ID"""

    def filter(self, record):
        thread_id = threading.current_thread().name
        record.thread_id = thread_id
        return True


def setup_logger() -> logging.Logger:
    """配置日志系统，返回logger实例"""
    log_dir = config.LOG_DIR
    if not os.path.exists(log_dir):
        os.makedirs(log_dir)

    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    log_file = os.path.join(log_dir, f'xianyu_shop_summary_scraper_{timestamp}.log')

    logger = logging.getLogger('XianyuShopSummaryScraper')
    logger.setLevel(getattr(logging, config.LOG_LEVEL))

    if logger.handlers:
        logger.handlers.clear()

    formatter = logging.Formatter(
        '%(asctime)s - [%(thread_id)s] - %(levelname)s - %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )

    file_handler = logging.FileHandler(log_file, encoding='utf-8')
    file_handler.setLevel(getattr(logging, config.LOG_LEVEL))
    file_handler.setFormatter(formatter)
    file_handler.addFilter(ThreadIPFilter())

    console_handler = logging.StreamHandler()
    console_handler.setLevel(getattr(logging, config.LOG_LEVEL))
    console_handler.setFormatter(formatter)
    console_handler.addFilter(ThreadIPFilter())

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)

    logger.info(f"日志文件: {log_file}")

    return logger


class XianyuShopSummaryScraper:
    """闲鱼店铺摘要采集 - Playwright版（直连模式）"""

    def __init__(self, headless: bool = True, logger: Optional[logging.Logger] = None):
        self.headless = headless
        self.playwright = None
        self.browser = None
        self.context = None
        self.page = None
        self.logger = logger or logging.getLogger('XianyuShopSummaryScraper')

    def _init_browser(self):
        """初始化Playwright浏览器"""
        self.playwright = sync_playwright().start()
        self.browser = self.playwright.chromium.launch(
            headless=self.headless,
            args=['--disable-blink-features=AutomationControlled']
        )
        self.logger.info("浏览器启动成功")

    def _create_context(self):
        """创建Context（直连模式）"""
        user_agent = get_random_user_agent()
        self.logger.info(f"创建Context，User-Agent: {user_agent[:50]}...")

        state_file = get_valid_state_file_path("xianyu_state.json") if config.USE_COOKIE_LOGIN else None

        context_kwargs = {
            "viewport": {"width": 1920, "height": 1080},
            "user_agent": user_agent,
            "locale": 'zh-CN',
            "timezone_id": 'Asia/Shanghai',
            "geolocation": {'latitude': 31.2304, 'longitude': 121.4737},
            "permissions": ['geolocation']
        }

        if config.USE_COOKIE_LOGIN and state_file:
            context_kwargs["storage_state"] = state_file
            self.logger.info(f"优先使用storage_state登录态: {state_file}")

        self.context = self.browser.new_context(**context_kwargs)

        if config.USE_COOKIE_LOGIN and not state_file:
            cookies = load_cookies(config.COOKIE_FILE)
            if cookies:
                self.context.add_cookies(cookies)
                self.logger.info(f"storage_state不可用，已回退加载 {len(cookies)} 条Cookie")
            else:
                self.logger.warning("storage_state和Cookie均不可用，将使用未登录状态")

        self.page = self.context.new_page()
        self.page.set_default_timeout(config.PAGE_LOAD_TIMEOUT * 1000)

        self.context.add_init_script(WEBGL_SPOOF_SCRIPT)
        self.logger.info("Context和Page创建成功（已注入反检测脚本）")

    def _try_close_popup_directly(self) -> bool:
        """直接尝试关闭弹窗，不预先检测"""
        self.logger.debug("直接尝试关闭弹窗...")

        close_selectors = [
            "body > div:nth-child(12) > div > div.ant-modal-wrap.login-modal-wrap--Tb8DyHnb > div > div:nth-child(1) > div > div > div.closeIconBg--cubvOqVh > img",
            "div.closeIconBg--cubvOqVh > img",
            "div.closeIconBg--cubvOqVh",
            "div.ant-modal-wrap img[class*='close']",
            ".ant-modal-close",
            "div[class*='closeIconBg'] img",
            "div[class*='closeIconBg']",
            "div[class*='ant-modal-wrap'] img[class*='close']",
            "[class='ant-modal-close']",
            "button:has-text('关闭')",
            "div.close-btn",
            "span.close",
        ]

        for i, selector in enumerate(close_selectors, 1):
            try:
                self.logger.debug(f"尝试关闭弹窗（第 {i}/{len(close_selectors)} 次）: {selector}")
                self.page.wait_for_selector(selector, timeout=3000, state="attached")
                self.page.click(selector, timeout=3000)
                self.logger.info(f"成功关闭弹窗（使用: {selector}）")
                time.sleep(1)
                return True
            except PlaywrightTimeoutError:
                self.logger.debug(f"未找到关闭按钮: {selector}")
                continue
            except Exception as e:
                self.logger.debug(f"关闭弹窗异常: {selector} (原因: {str(e)})")
                continue

        return False

    def _check_popup_exists(self) -> bool:
        """检测是否存在弹窗"""
        self.logger.debug("检测弹窗是否存在...")

        selectors = [
            "div[class*='login-modal']",
            "div[class*='ant-modal-wrap']",
            ":text('登录')",
            ":text('请登录')",
            ":text('扫码登录')",
        ]

        for selector in selectors:
            try:
                count = self.page.locator(selector).count()
                if count > 0:
                    for i in range(count):
                        element = self.page.locator(selector).nth(i)
                        if element.is_visible():
                            self.logger.debug(f"检测到弹窗元素: {selector}")
                            return True
            except Exception as e:
                self.logger.debug(f"检测弹窗异常: {selector} (原因: {str(e)})")
                continue

        self.logger.debug("未检测到弹窗")
        return False

    def _force_close_popup(self) -> None:
        """强制关闭弹窗"""
        try:
            self.page.evaluate("""
                () => {
                    var modals = document.querySelectorAll('.ant-modal-wrap, [class*="login-modal"], [class*="popup"], [class*="dialog"]');
                    for (var i = 0; i < modals.length; i++) {
                        modals[i].style.display = 'none';
                        modals[i].remove();
                    }
                    
                    var masks = document.querySelectorAll('.ant-modal-mask');
                    for (var i = 0; i < masks.length; i++) {
                        masks[i].style.display = 'none';
                        masks[i].remove();
                    }
                    
                    document.body.style.overflow = '';
                    document.body.style.pointerEvents = '';
                }
            """)
            self.logger.info("已强制移除所有弹窗")
        except Exception as e:
            self.logger.error(f"强制关闭弹窗失败: {e}")

    def _handle_login_popup(self) -> bool:
        """处理登录弹窗 - 优化版"""
        self.logger.info("检查并处理登录弹窗...")

        try:
            if self._try_close_popup_directly():
                self.logger.info("弹窗已关闭")
                time.sleep(1)
                return True

            if self._check_popup_exists():
                self.logger.warning("检测到弹窗但关闭失败，尝试强制关闭")
                self._force_close_popup()
                time.sleep(1)

            self.logger.info("弹窗处理完成")
            return True
        except Exception as e:
            self.logger.error(f"处理弹窗异常: {e}")
            return False

    def _extract_first_number(self, text: str) -> Optional[int]:
        if not text:
            return None
        match = re.search(r"(\d+)", text)
        if match:
            return int(match.group(1))
        return None

    def _extract_on_sale_count(self, container_text: str) -> Optional[int]:
        if not container_text:
            return None
        match = re.search(r"在售\s*(\d+)", container_text)
        if match:
            return int(match.group(1))
        return self._extract_first_number(container_text)

    def _extract_on_sale_count_from_popup(self, popup) -> tuple[Optional[int], bool]:
        try:
            container = popup.locator(".filterTab--Mo6nzA8v").first
            if container.count() == 0:
                self.logger.warning("未找到在售数量容器节点")
                return None, False

            for _ in range(6):
                try:
                    text = container.inner_text().strip()
                except Exception:
                    text = ""

                if text and "在售" in text:
                    parsed = self._extract_on_sale_count(text)
                    if parsed is not None:
                        self.logger.info(f"在售数量解析成功: {parsed}")
                        return parsed, True

                time.sleep(0.5)

            self.logger.warning("未找到在售数量节点")
            return None, True
        except Exception as e:
            self.logger.warning(f"解析在售数量异常: {e}")
            return None, False

    def _scrape_shop_summary(self, product_url: str) -> Optional[Dict]:
        self.page.goto(product_url, wait_until='commit', timeout=15000)
        self.logger.info("页面加载请求已发起")
        time.sleep(1)

        shop_name = None
        sold_count = None
        on_sale_count = None
        shop_url = None

        try:
            shop_name_el = self.page.locator(f"xpath={SHOP_NAME_XPATH}").first
            if shop_name_el.count() > 0:
                shop_name = shop_name_el.inner_text().strip()
        except Exception:
            shop_name = None

        try:
            sold_el = self.page.locator(f"xpath={SHOP_SOLD_COUNT_XPATH}").first
            if sold_el.count() > 0:
                sold_text = sold_el.inner_text().strip()
                sold_count = self._extract_first_number(sold_text)
        except Exception:
            sold_count = None

        try:
            img_el = self.page.locator(f"xpath={SHOP_CARD_IMAGE_XPATH}").first
            if img_el.count() > 0:
                self.logger.info("准备点击店铺卡片图片，打开店铺主页弹窗")
                with self.page.expect_popup(timeout=10000) as popup_info:
                    img_el.click()
                popup = popup_info.value
                self.logger.info("店铺主页弹窗已打开，等待加载")
                popup.wait_for_load_state('domcontentloaded', timeout=15000)
                popup.wait_for_timeout(500)
                if popup.is_closed():
                    self.logger.warning("店铺主页弹窗已关闭，无法继续提取")
                else:
                    shop_url = popup.url
                    self.logger.info(f"店铺主页URL: {shop_url}")

                    try:
                        popup.wait_for_selector(".filterTab--Mo6nzA8v", timeout=3000)
                    except Exception:
                        self.logger.warning("等待在售容器节点超时")

                    on_sale_count, has_container = self._extract_on_sale_count_from_popup(popup)

                    if not popup.is_closed():
                        popup.close()

                    if not has_container:
                        self.logger.warning("未找到在售容器节点，本条数据丢弃")
                        return None
            else:
                self.logger.warning("未找到店铺卡片图片元素，无法打开店铺主页")
        except PlaywrightTimeoutError:
            self.logger.warning("打开店铺主页弹窗超时")
            on_sale_count = None
        except Exception as e:
            self.logger.warning(f"打开店铺主页弹窗异常: {e}")
            on_sale_count = None

        if not shop_name and sold_count is None and on_sale_count is None and shop_url is None:
            return None

        return {
            "shop_name": shop_name,
            "shop_url": shop_url,
            "sold_count": sold_count,
            "on_sale_count": on_sale_count,
        }

    def extract_shop_summary(self, product_url: str) -> Optional[Dict]:
        """提取单个商品对应的店铺摘要信息"""
        try:
            delay = random.uniform(config.MIN_DELAY, config.MAX_DELAY)
            self.logger.info(f"访问前延迟: {delay:.2f}秒")
            time.sleep(delay)

            self.logger.info(f"访问商品链接: {product_url}")
            self.page.goto(product_url, wait_until='commit', timeout=15000)
            self.logger.info("页面加载请求已发起")
            time.sleep(1)

            if config.USE_COOKIE_LOGIN:
                self.logger.info("Cookie登录模式已启用，跳过普通登录弹窗检测")
            elif config.ENABLE_LOGIN_POPUP_DETECTION:
                self.logger.info("开始轮询检测登录弹窗...")
                for i in range(30):
                    if self._try_close_popup_directly():
                        self.logger.info(f"第{i + 1}次检测发现弹窗并关闭")
                        break
                    time.sleep(1)
            else:
                self.logger.info("登录弹窗检测已禁用")

            result = self._scrape_shop_summary(product_url)

            slider_not_found_count = 0
            total_slider_rounds = 0
            max_total_slider_rounds = 6
            while not result and total_slider_rounds < max_total_slider_rounds:
                total_slider_rounds += 1
                self.logger.warning(
                    f"首次采集未拿到店铺数据，尝试检测并处理滑块验证（总轮次 {total_slider_rounds}/{max_total_slider_rounds}）"
                )
                slider_result = handle_slider_if_present(
                    self.page,
                    logger=self.logger,
                    max_attempts=4,
                    detect_timeout_ms=1200,
                    poll_ms=250,
                    debug_on_fail=True,
                    debug_dir="slider_debug",
                )

                if slider_result == "not_found":
                    slider_not_found_count += 1
                    self.logger.info(f"未检测到滑块（{slider_not_found_count}/3）")
                elif slider_result == "solved":
                    slider_not_found_count = 0
                    self.logger.info("滑块处理完成，重新尝试提取店铺信息")
                else:
                    self.logger.warning("滑块处理未通过，关闭并重启浏览器后继续采集该商品")
                    try:
                        self.close_browser()
                    except Exception as e:
                        self.logger.warning(f"关闭浏览器异常: {e}")
                    self.start_browser()
                    self.page.goto(product_url, wait_until='commit', timeout=15000)
                    time.sleep(1)

                if slider_not_found_count >= 3:
                    self.logger.warning("连续多次未检测到滑块，停止滑块轮询")
                    break

                self.page.wait_for_timeout(800)
                result = self._scrape_shop_summary(product_url)

            if not result:
                self.logger.error("提取店铺摘要失败")
                return None

            self.logger.info("店铺摘要提取完成")
            return result

        except Exception as e:
            self.logger.error(f"提取店铺摘要异常: {e}")
            return None

    def start_browser(self):
        """启动浏览器"""
        if self.browser:
            self.logger.info("浏览器已存在，先关闭现有浏览器...")
            self.close_browser()

        self.logger.info("初始化浏览器...")
        self._init_browser()
        self._create_context()
        self.logger.info("浏览器和Context启动成功")

    def close_context(self):
        """仅关闭Context（保留浏览器进程）"""
        if self.context:
            self.logger.info("关闭Context...")
            self.context.close()
            self.context = None
            self.page = None
            self.logger.info("Context已关闭")

    def close_browser(self):
        """关闭浏览器"""
        if self.browser:
            self.logger.info("正在关闭浏览器...")
            if self.context:
                self.context.close()
                self.context = None
                self.page = None
            self.browser.close()
            if self.playwright:
                self.playwright.stop()
            self.browser = None
            self.playwright = None
            self.logger.info("浏览器已关闭")


def scrape_with_retry(product_url: str, logger: logging.Logger) -> Optional[Dict]:
    """带重试机制的采集函数"""
    logger.info(f"开始采集商品: {product_url}")

    scraper = None

    for attempt in range(config.MAX_RETRY + 1):
        try:
            if not scraper:
                scraper = XianyuShopSummaryScraper(
                    headless=config.HEADLESS,
                    logger=logger
                )
                scraper.start_browser()

            data = scraper.extract_shop_summary(product_url)
            if data:
                logger.info(f"商品 {product_url} 采集成功")
                scraper.close_browser()
                scraper = None
                return data
            else:
                logger.warning(f"商品 {product_url} 未获取到数据")

        except ProductDeletedException:
            logger.info(f"商品已删除，跳过: {product_url}")
            if scraper:
                scraper.close_browser()
                scraper = None
            return None
        except Exception as e:
            logger.error(f"商品 {product_url} 第 {attempt + 1} 次采集失败: {e}")
            if scraper:
                scraper.close_browser()
                scraper = None
            continue

    if scraper:
        scraper.close_browser()

    logger.error(f"商品 {product_url} 重试 {config.MAX_RETRY} 次后仍然失败，跳过")
    return None


def worker_thread(task_queue: queue.Queue, result_queue: queue.Queue, failed_queue: queue.Queue, logger: logging.Logger, thread_id: int, existing_shop_ids: set, processed_shop_ids: set, processed_lock: threading.Lock):
    """工作线程函数，每个线程独立处理商品采集任务"""
    threading.current_thread().name = f"Thread-{thread_id}"
    logger.info(f"线程 {thread_id} 启动")

    scraper = None

    while True:
        try:
            task = task_queue.get(timeout=10)
            if task is None:
                logger.info(f"线程 {thread_id} 收到退出信号")
                task_queue.task_done()
                break

            product_url = task

            logger.info(f"线程 {thread_id} 处理商品: {product_url}")

            data = None

            for attempt in range(config.MAX_RETRY + 1):
                try:
                    if not scraper:
                        scraper = XianyuShopSummaryScraper(
                            headless=config.HEADLESS,
                            logger=logger
                        )
                        scraper.start_browser()

                    data = scraper.extract_shop_summary(product_url)

                    if data:
                        logger.info(f"商品 {product_url} 采集成功")
                        break
                    else:
                        logger.warning(f"商品 {product_url} 未获取到数据（尝试 {attempt + 1}/{config.MAX_RETRY + 1}）")
                except ProductDeletedException:
                    logger.info(f"商品已删除，跳过: {product_url}")
                    data = None
                    break
                except Exception as e:
                    logger.error(f"商品 {product_url} 第 {attempt + 1} 次采集失败: {e}")
                    if scraper:
                        scraper.close_browser()
                        scraper = None

            if data:
                shop_id = _extract_shop_id_from_url(data.get("shop_url"))
                if shop_id:
                    with processed_lock:
                        if shop_id in existing_shop_ids or shop_id in processed_shop_ids:
                            logger.info(f"线程 {thread_id} 丢弃重复店铺: {shop_id} -> {data.get('shop_url')}")
                            data = None
                        else:
                            processed_shop_ids.add(shop_id)

            if data:
                result_queue.put(data)
                logger.info(f"线程 {thread_id} 成功处理商品 {product_url}")
            else:
                failed_queue.put(product_url)
                logger.warning(f"线程 {thread_id} 处理商品 {product_url} 失败")

            task_queue.task_done()

        except queue.Empty:
            logger.info(f"线程 {thread_id} 任务队列为空，准备退出")
            break
        except Exception as e:
            logger.error(f"线程 {thread_id} 发生异常: {e}")
            try:
                task_queue.task_done()
            except Exception:
                pass

    if scraper:
        scraper.close_browser()

    logger.info(f"线程 {thread_id} 结束")


def _read_links_from_excel(path: str) -> List[str]:
    df = pd.read_excel(path, header=None)
    if len(df) > 0:
        df = df.iloc[1:]
    links = []
    for _, row in df.iterrows():
        link = row.iloc[1] if len(row) > 1 else None
        if isinstance(link, str) and link.strip():
            links.append(link.strip())
    return links


def _extract_shop_id_from_url(url: Optional[str]) -> Optional[str]:
    if not url:
        return None
    try:
        parsed = urlparse(url)
        query = parse_qs(parsed.query)
        user_ids = query.get("userId") or query.get("userid")
        if user_ids:
            return str(user_ids[0]).strip()
    except Exception:
        pass
    match = re.search(r"[?&]userId=(\d+)", url)
    if match:
        return match.group(1)
    return None


def _load_existing_shop_ids(folder: str, logger: logging.Logger) -> set:
    existing_ids = set()
    if not os.path.isdir(folder):
        logger.warning(f"已有店铺目录不存在: {folder}")
        return existing_ids

    for filename in os.listdir(folder):
        if not filename.lower().endswith(".xlsx"):
            continue
        file_path = os.path.join(folder, filename)
        try:
            df = pd.read_excel(file_path, header=None)
            if len(df) > 0:
                df = df.iloc[1:]
            for _, row in df.iterrows():
                link = row.iloc[1] if len(row) > 1 else None
                if isinstance(link, str) and link.strip():
                    shop_id = _extract_shop_id_from_url(link.strip())
                    if shop_id:
                        existing_ids.add(shop_id)
        except Exception as e:
            logger.warning(f"读取已有店铺文件失败: {file_path} ({e})")
            continue

    logger.info(f"已加载已有店铺ID数量: {len(existing_ids)}")
    return existing_ids


def main():
    """主函数"""
    logger = setup_logger()
    logger.info("=" * 50)
    logger.info("闲鱼店铺摘要采集程序启动（多线程模式）- Playwright版（直连模式）")
    logger.info("=" * 50)

    logger.info(f"线程数: {config.THREAD_COUNT}")
    logger.info(f"最大重试次数: {config.MAX_RETRY}")

    excel_file = config.EXCEL_INPUT_FILE

    timestamp = datetime.now().strftime('%Y%m%d_%H%M')
    output_dir = os.path.dirname(excel_file)
    output_file = os.path.join(output_dir, f"店铺采集_{timestamp}.xlsx")

    try:
        links = _read_links_from_excel(excel_file)
        logger.info(f"读取到 {len(links)} 条商品链接")

        if not links:
            logger.error("Excel文件内没有可用链接")
            return

        existing_shop_dir = os.path.join("抓取店铺名称和链接", "已有店铺")
        existing_shop_ids = _load_existing_shop_ids(existing_shop_dir, logger)
        filtered_out_existing = []

        if existing_shop_ids:
            logger.info(f"已有店铺ID示例: {', '.join(list(existing_shop_ids)[:10])}")

        task_queue = queue.Queue()
        result_queue = queue.Queue()
        failed_queue = queue.Queue()

        processed_shop_ids = set()
        processed_lock = threading.Lock()

        for link in links:
            task_queue.put(link)

        for _ in range(config.THREAD_COUNT):
            task_queue.put(None)

        threads = []
        for i in range(config.THREAD_COUNT):
            thread = threading.Thread(
                target=worker_thread,
                args=(
                    task_queue,
                    result_queue,
                    failed_queue,
                    logger,
                    i + 1,
                    existing_shop_ids,
                    processed_shop_ids,
                    processed_lock,
                )
            )
            thread.start()
            threads.append(thread)

        for thread in threads:
            thread.join()

        all_results = []
        while not result_queue.empty():
            all_results.append(result_queue.get())

        failed_products = []
        while not failed_queue.empty():
            failed_products.append(failed_queue.get())

        filtered_results = []
        for item in all_results:
            shop_id = _extract_shop_id_from_url(item.get("shop_url"))
            if shop_id and shop_id in existing_shop_ids:
                filtered_out_existing.append(shop_id)
                logger.info(f"过滤已存在店铺: {shop_id} -> {item.get('shop_url')}")
                continue
            filtered_results.append(item)

        if filtered_results:
            result_df = pd.DataFrame(filtered_results, columns=[
                'shop_name',
                'shop_url',
                'sold_count',
                'on_sale_count'
            ])
            result_df.to_excel(output_file, index=False)
            logger.info(f"\n{'=' * 50}")
            logger.info(f"采集完成！共成功抓取 {len(filtered_results)} 条店铺摘要")
            logger.info(f"结果已保存到: {output_file}")
            logger.info(f"{'=' * 50}")
        else:
            logger.warning("\n未抓取到任何数据")

        if failed_products:
            logger.info(f"\n失败的商品数量: {len(failed_products)}")
            failed_df = pd.DataFrame(failed_products, columns=['商品链接'])
            failed_output_file = config.FAILED_PRODUCTS_OUTPUT_FILE
            failed_df.to_excel(failed_output_file, index=False)
            logger.info(f"失败商品链接已保存到: {failed_output_file}")

        if filtered_out_existing:
            unique_existing = sorted(set(filtered_out_existing))
            logger.info(f"\n已存在店铺ID数量: {len(unique_existing)}，本次采集已丢弃")
            logger.info(f"已存在店铺ID列表: {', '.join(unique_existing)}")

    except FileNotFoundError:
        logger.error(f"Excel文件不存在: {excel_file}")
    except Exception as e:
        logger.error(f"程序异常: {e}")
        import traceback
        traceback.print_exc()
    finally:
        logger.info("闲鱼店铺摘要采集程序结束")
        logger.info("=" * 50)


if __name__ == "__main__":
    main()
