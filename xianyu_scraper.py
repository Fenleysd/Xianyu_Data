from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError
import time
import json
from datetime import datetime
from typing import Optional, Dict, List
import pandas as pd
import config
import logging
import os
import re
import threading
import queue
import random
from xianyu_slider_solver import handle_slider_if_present


class ThreadFilter(logging.Filter):
    """自定义日志过滤器，添加线程ID信息"""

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
    log_file = os.path.join(log_dir, f'xianyu_scraper_{timestamp}.log')

    logger = logging.getLogger('XianyuScraper')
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
    file_handler.addFilter(ThreadFilter())

    console_handler = logging.StreamHandler()
    console_handler.setLevel(getattr(logging, config.LOG_LEVEL))
    console_handler.setFormatter(formatter)
    console_handler.addFilter(ThreadFilter())

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)

    logger.info(f"日志文件: {log_file}")

    return logger


def load_cookies(filepath: str) -> Optional[List]:
    """从文件加载Cookie"""
    if not os.path.exists(filepath):
        return None
    try:
        with open(filepath, 'r', encoding='utf-8') as f:
            cookies = json.load(f)
        return cookies
    except Exception as e:
        logging.getLogger('XianyuScraper').warning(f"加载Cookie失败: {e}")
        return None


def get_storage_state_path() -> Optional[str]:
    """获取可用的 storage_state 文件路径（优先 xianyu_state.json）"""
    state_file = "xianyu_state.json"
    if not os.path.exists(state_file):
        return None

    try:
        if os.path.getsize(state_file) <= 0:
            logging.getLogger('XianyuScraper').warning("storage_state 文件为空，将回退到 Cookie")
            return None
    except Exception as e:
        logging.getLogger('XianyuScraper').warning(f"检查 storage_state 文件失败: {e}")
        return None

    return state_file


class XianyuScraper:
    """闲鱼爬虫 - Playwright版（直连模式）"""

    def __init__(self, headless: bool = True, logger: Optional[logging.Logger] = None):
        self.headless = headless
        self.playwright = None
        self.browser = None
        self.context = None
        self.page = None
        self.logger = logger or logging.getLogger('XianyuScraper')

    def _init_browser(self):
        """初始化Playwright浏览器"""
        self.playwright = sync_playwright().start()
        self.browser = self.playwright.chromium.launch(
            headless=self.headless,
            args=[
                '--disable-blink-features=AutomationControlled'
            ]
        )
        self.logger.info("浏览器启动成功")

    def _create_context(self):
        """创建Context"""
        self.logger.info("创建Context")

        context_options = {
            "viewport": {"width": 1920, "height": 1080},
            "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "locale": 'zh-CN',
            "timezone_id": 'Asia/Shanghai'
        }

        # 启用登录态时：优先使用 storage_state（xianyu_state.json），回退到 Cookie
        if config.USE_COOKIE_LOGIN:
            state_path = get_storage_state_path()
            if state_path:
                context_options["storage_state"] = state_path
                self.logger.info(f"已加载 storage_state: {state_path}")
                self.context = self.browser.new_context(**context_options)
            else:
                self.context = self.browser.new_context(**context_options)
                cookies = load_cookies(config.COOKIE_FILE)
                if cookies:
                    self.context.add_cookies(cookies)
                    self.logger.info(f"未找到可用 storage_state，已回退加载 {len(cookies)} 条Cookie")
                else:
                    self.logger.warning("未找到可用 storage_state，且Cookie文件不存在或加载失败，将使用未登录状态")
        else:
            self.context = self.browser.new_context(**context_options)

        self.page = self.context.new_page()
        self.page.set_default_timeout(config.PAGE_LOAD_TIMEOUT * 1000)
        self.logger.info("Context和Page创建成功")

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

    def _handle_login_popup(self, wait_time: Optional[int] = None) -> bool:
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


    def visit_shop_page(self, shop_url: str, shop_name: str) -> Optional[Dict]:
        """访问店铺页面，点击第一个链接，在新标签页抓取店铺总销量"""
        try:
            self.logger.info(f"访问店铺页面: {shop_url}")
            self.page.goto(shop_url, wait_until='commit', timeout=15000)
            self.logger.info("页面加载请求已发起")

            time.sleep(2)

            # 如果启用Cookie登录，跳过普通登录弹窗检测（但滑块仍可能出现）
            if config.USE_COOKIE_LOGIN:
                self.logger.info("Cookie登录模式已启用，跳过普通登录弹窗检测")
            elif config.ENABLE_LOGIN_POPUP_DETECTION:
                self.logger.info("开始轮询检测登录弹窗...")
                for i in range(30):
                    if self._try_close_popup_directly():
                        self.logger.info(f"第{i+1}次检测发现弹窗并关闭")
                        break
                    time.sleep(1)
            else:
                self.logger.info("登录弹窗检测已禁用")

            banned_selector = ".error-container--gR09QzY4"
            try:
                banned_element = self.page.locator(banned_selector).first
                if banned_element.count() > 0 and banned_element.is_visible():
                    self.logger.warning("检测到店铺封号页面（error-container）")
                    data = {
                        'shop_name': shop_name,
                        'shop_url': shop_url,
                        'sales_count': '0'
                    }
                    self.logger.info(f"店铺 {shop_name} 被封号，销量记为0")
                    return data
                else:
                    self.logger.debug("未检测到封号页面（元素不可见）")
            except Exception as e:
                self.logger.debug(f"检测封号页面异常: {e}")

            # 检查是否有在售商品
            self.logger.info("检查店铺是否有在售商品...")
            sales_available_count = self._check_sales_available()
            if sales_available_count is not None and sales_available_count <= 0:
                self.logger.info(f"店铺没有在售商品，销量记为0")
                data = {
                    'shop_name': shop_name,
                    'shop_url': shop_url,
                    'sales_count': '0'
                }
                return data

            self.logger.info("查找第一个商品链接元素...")
            product_selectors = [
                "//*[@id=\"content\"]/div[2]/div/div/div/div[4]/div[2]/div/div[1]/a",
                "#content > div.personal--b5L38iZ7 > div > div > div > div.container--G4WCI4_c > div:nth-child(2) > div > div:nth-child(1) > a",
                "//a[contains(@href, 'item?id=')]",
                "//a[contains(@href, 'item') and not(contains(@href, 'login'))]",
                "//a[contains(@class, 'item-link')]",
                "//div[contains(@class, 'item-card')]//a",
                "//a[@class='content-card']",
                "//a[contains(@class, 'search-item')]"
            ]

            first_link = None
            href = None
            slider_not_found_count = 0

            while not first_link and slider_not_found_count < 3:
                for i, selector in enumerate(product_selectors, 1):
                    self.logger.debug(f"尝试查找商品链接（第 {i}/{len(product_selectors)} 次）: {selector}")
                    try:
                        if selector.startswith('//'):
                            link_element = self.page.locator(f"xpath={selector}").first
                        else:
                            link_element = self.page.locator(selector).first

                        if link_element.count() > 0:
                            href = link_element.get_attribute('href')
                            self.logger.info(f"找到链接: {href}")

                            if href and 'item?id=' in href and 'login' not in href and 'site' not in href:
                                self.logger.info(f"确认为商品链接: {href}")
                                first_link = link_element
                                break
                            else:
                                self.logger.debug("不是商品链接，继续查找...")
                                href = None
                                continue
                    except Exception as e:
                        self.logger.debug(f"未找到链接: {selector} (原因: {str(e)})")
                        continue

                if first_link:
                    break

                self.logger.warning("首次采集未拿到商品链接，尝试检测并处理滑块验证")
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
                    self.logger.info("滑块处理完成，重新尝试查找商品链接")
                else:
                    self.logger.warning("滑块处理未通过，继续尝试采集")

                self.page.wait_for_timeout(800)

            if not first_link:
                self.logger.error("未找到任何商品链接")
                return None

            self.logger.info("点击链接，等待新标签页打开...")

            new_page = None
            try:
                with self.page.expect_popup(timeout=10000) as popup_info:
                    first_link.click()
                new_page = popup_info.value
                self.logger.info(f"检测到新标签页已打开，URL: {new_page.url}")
            except Exception as e:
                self.logger.warning(f"expect_popup 失败: {e}")
                self.logger.info("尝试手动等待并查找新标签页...")
                current_page_count = len(self.context.pages)
                time.sleep(2)
                pages = self.context.pages
                if len(pages) > current_page_count:
                    new_page = pages[-1]
                    self.logger.info(f"手动检测到新标签页已打开，URL: {new_page.url}")

            if new_page:
                new_page.bring_to_front()
                self.page = new_page
                self.logger.info("成功切换到新标签页")
            else:
                self.logger.error("未能检测到新标签页打开")
                return None

            # 如果启用Cookie登录，跳过普通登录弹窗检测（但滑块仍可能出现）
            if config.USE_COOKIE_LOGIN:
                self.logger.info("Cookie登录模式已启用，跳过普通登录弹窗检测")
            elif config.ENABLE_LOGIN_POPUP_DETECTION:
                self.logger.info("开始轮询检测登录弹窗...")
                for i in range(30):
                    if self._try_close_popup_directly():
                        self.logger.info(f"第{i+1}次检测发现弹窗并关闭")
                        break
                    time.sleep(1)
            else:
                self.logger.info("登录弹窗检测已禁用")

            sales_xpath = "//span[contains(text(), '卖出')] | //div[contains(text(), '卖出')]"
            self.logger.info("开始抓取店铺总销量...")
            sales_text = self._extract_text(sales_xpath)
            sales_count = self._extract_number_from_text(sales_text, r'卖出(\d+)件宝贝')

            slider_not_found_count = 0
            while not sales_count and slider_not_found_count < 3:
                self.logger.warning("首次采集未拿到销量，尝试检测并处理滑块验证")
                slider_result = handle_slider_if_present(
                    self.page,
                    logger=self.logger,
                    max_attempts=3,
                    detect_timeout_ms=1200,
                    poll_ms=250,
                )

                if slider_result == "not_found":
                    slider_not_found_count += 1
                    self.logger.info(f"未检测到滑块（{slider_not_found_count}/3）")
                elif slider_result == "solved":
                    slider_not_found_count = 0
                    self.logger.info("滑块处理完成，重新尝试抓取销量")
                else:
                    self.logger.warning("滑块处理未通过，继续尝试采集")

                self.page.wait_for_timeout(800)
                sales_text = self._extract_text(sales_xpath)
                sales_count = self._extract_number_from_text(sales_text, r'卖出(\d+)件宝贝')

            self.logger.info(f"销售文本: {sales_text}")
            self.logger.info(f"提取的销售数量: {sales_count}")

            data = {
                'shop_name': shop_name,
                'shop_url': shop_url,
                'sales_count': sales_count
            }

            self.logger.info(f"抓取到数据: {json.dumps(data, ensure_ascii=False, indent=2)}")

            self.logger.info("关闭新标签页，切回原窗口...")
            if new_page and not new_page.is_closed():
                new_page.close()
            if len(self.context.pages) > 0:
                self.page = self.context.pages[0]
                self.logger.info("已关闭新标签页，切回原窗口")

            return data

        except Exception as e:
            self.logger.error(f"访问店铺页面异常: {e}")
            return None

    def _check_sales_available(self) -> Optional[int]:
        """检查店铺是否有在售商品，返回在售商品数量，0表示无在售商品，None表示无法判断"""
        try:
            # 尝试多种选择器查找"在售"标签
            sales_tab_selectors = [
                '//*[@id="content"]/div[2]/div/div/div/div[4]/div[1]/div/div[1]/div[2]',
                "//div[contains(@class, 'tabItem')]//div[contains(text(), '在售')]",
                "//div[contains(@class, 'tabItem')] | //div[contains(text(), '在售')]",
                "div.tabItem--HiFOTMcp",
                "//div[contains(text(), '在售')]",
            ]

            for selector in sales_tab_selectors:
                try:
                    self.logger.debug(f"尝试查找在售标签: {selector}")
                    if selector.startswith('//'):
                        element = self.page.locator(f"xpath={selector}").first
                    else:
                        element = self.page.locator(selector).first

                    if element.count() > 0:
                        text = element.inner_text().strip()
                        self.logger.debug(f"找到在售标签文本: {text}")

                        # 提取"在售"后面的数字
                        match = re.search(r'在售(\d+)', text)
                        if match:
                            count = int(match.group(1))
                            self.logger.info(f"店铺有在售商品，数量: {count}")
                            return count
                        elif '在售' in text:
                            # 只有"在售"两个字，没有数字，说明没有在售商品
                            self.logger.info("店铺在售标签无数字，判断为无在售商品")
                            return 0
                except Exception as e:
                    self.logger.debug(f"查找在售标签失败: {selector} (原因: {str(e)})")
                    continue

            # 无法判断，返回None，继续后续逻辑
            self.logger.warning("无法确定是否有在售商品，继续尝试采集")
            return None

        except Exception as e:
            self.logger.error(f"检查在售商品异常: {e}")
            return None

    def _extract_text(self, xpath: str) -> str:
        """提取元素文本"""
        try:
            element = self.page.locator(f"xpath={xpath}").first
            if element.count() > 0:
                return element.inner_text().strip()
            return ""
        except Exception:
            return ""

    def _extract_number_from_text(self, text: str, pattern: str) -> str:
        """从文本中提取数字"""
        if not text:
            return ""
        try:
            match = re.search(pattern, text)
            if match:
                return match.group(1)
        except Exception as e:
            self.logger.debug(f"提取数字失败: {e}")
        return ""

    def start_browser(self):
        """启动浏览器"""
        if self.browser:
            self.logger.info("浏览器已存在，先关闭现有浏览器...")
            self.close_browser()

        self.logger.info("初始化浏览器...")
        self._init_browser()
        self._create_context()
        self.logger.info("浏览器和Context启动成功")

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

    def scrape_shop(self, shop_name: str, shop_url: str) -> Optional[Dict]:
        """爬取店铺数据（简化版：一步完成）"""
        if not self.browser:
            self.start_browser()

        data = self.visit_shop_page(shop_url, shop_name)

        if data:
            self.logger.info(f"店铺 {shop_name} 数据抓取成功")

        return data


def scrape_with_retry(shop_name: str, shop_url: str, logger: logging.Logger) -> Optional[Dict]:
    """带重试机制的采集函数"""
    logger.info(f"开始采集店铺: {shop_url}")

    scraper = None

    for attempt in range(config.MAX_RETRY + 1):
        try:
            if not scraper:
                scraper = XianyuScraper(
                    headless=config.HEADLESS,
                    logger=logger
                )
                scraper.start_browser()

            data = scraper.scrape_shop(shop_name, shop_url)
            if data:
                logger.info(f"店铺 {shop_url} 采集成功")
                scraper.close_browser()
                return data
            else:
                logger.warning(f"店铺 {shop_url} 未获取到数据")

        except Exception as e:
            logger.error(f"店铺 {shop_url} 第 {attempt + 1} 次采集失败: {e}")
            if scraper:
                scraper.close_browser()
                scraper = None
            continue

    if scraper:
        scraper.close_browser()

    logger.error(f"店铺 {shop_url} 重试 {config.MAX_RETRY} 次后仍然失败，跳过")
    return None


def worker_thread(task_queue: queue.Queue, result_queue: queue.Queue, failed_queue: queue.Queue, logger: logging.Logger, thread_id: int):
    """工作线程函数，每个线程独立处理店铺采集任务"""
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

            shop_name, shop_url = task

            logger.info(f"线程 {thread_id} 处理店铺: {shop_name}")

            data = None

            for attempt in range(config.MAX_RETRY + 1):
                try:
                    if not scraper:
                        scraper = XianyuScraper(
                            headless=config.HEADLESS,
                            logger=logger
                        )
                        scraper.start_browser()

                    data = scraper.scrape_shop(shop_name, shop_url)

                    if data:
                        logger.info(f"店铺 {shop_url} 采集成功")
                        break
                    else:
                        logger.warning(f"店铺 {shop_url} 未获取到数据（尝试 {attempt + 1}/{config.MAX_RETRY + 1}）")
                except Exception as e:
                    logger.error(f"店铺 {shop_url} 第 {attempt + 1} 次采集失败: {e}")
                    if scraper:
                        scraper.close_browser()
                        scraper = None

            if data:
                result_queue.put(data)
                logger.info(f"线程 {thread_id} 成功处理店铺 {shop_url}")
            else:
                failed_queue.put((shop_name, shop_url))
                logger.warning(f"线程 {thread_id} 处理店铺 {shop_url} 失败")

            task_queue.task_done()

            # 添加随机延迟，避免请求过快
            delay = random.uniform(config.MIN_DELAY, config.MAX_DELAY)
            logger.debug(f"线程 {thread_id} 延迟: {delay:.2f}秒")
            time.sleep(delay)

        except queue.Empty:
            logger.info(f"线程 {thread_id} 任务队列为空，准备退出")
            break
        except Exception as e:
            logger.error(f"线程 {thread_id} 发生异常: {e}")
            try:
                task_queue.task_done()
            except:
                pass

    if scraper:
        scraper.close_browser()

    logger.info(f"线程 {thread_id} 结束")


def main():
    """主函数"""
    logger = setup_logger()
    logger.info("=" * 50)
    logger.info("闲鱼爬虫程序启动（多线程模式）- Playwright版（直连模式）")
    logger.info("=" * 50)

    logger.info(f"线程数: {config.THREAD_COUNT}")
    logger.info(f"最大重试次数: {config.MAX_RETRY}")
    logger.info(f"延迟范围: {config.MIN_DELAY}-{config.MAX_DELAY}秒")

    excel_file = config.EXCEL_INPUT_FILE
    
    # 生成带时间戳的输出文件名
    timestamp = datetime.now().strftime('%Y%m%d_%H%M')
    output_dir = os.path.dirname(config.EXCEL_OUTPUT_FILE)
    output_filename = os.path.basename(config.EXCEL_OUTPUT_FILE)
    filename_base, ext = os.path.splitext(output_filename)
    output_file = os.path.join(output_dir, f"{filename_base}_{timestamp}{ext}")
    
    logger.info(f"输出文件: {output_file}")

    try:
        df = pd.read_excel(excel_file)
        logger.info(f"读取到 {len(df)} 条店铺数据")

        if len(df.columns) < 2:
            logger.error("Excel文件至少需要2列：店铺名称和店铺链接")
            return

        task_queue = queue.Queue()
        result_queue = queue.Queue()
        failed_queue = queue.Queue()

        for index, row in df.iterrows():
            shop_name = row.iloc[0]
            shop_url = row.iloc[1]
            task_queue.put((shop_name, shop_url))

        for _ in range(config.THREAD_COUNT):
            task_queue.put(None)

        threads = []
        for i in range(config.THREAD_COUNT):
            thread = threading.Thread(target=worker_thread, args=(task_queue, result_queue, failed_queue, logger, i+1))
            thread.start()
            threads.append(thread)

        for thread in threads:
            thread.join()

        all_results = []
        while not result_queue.empty():
            all_results.append(result_queue.get())

        failed_shops = []
        while not failed_queue.empty():
            failed_shops.append(failed_queue.get())

        if all_results:
            result_df = pd.DataFrame(all_results)
            result_df.to_excel(output_file, index=False)
            logger.info(f"\n{'='*50}")
            logger.info(f"爬取完成！共成功抓取 {len(all_results)} 条店铺销量数据")
            logger.info(f"结果已保存到: {output_file}")

            if failed_shops:
                logger.info(f"\n失败的店铺数量: {len(failed_shops)}")
                for shop_name, shop_url in failed_shops:
                    logger.warning(f"失败店铺: {shop_name} - {shop_url}")

            logger.info(f"{'='*50}")
        else:
            logger.warning("\n未抓取到任何数据")

            if failed_shops:
                logger.info(f"\n失败的店铺数量: {len(failed_shops)}")
                for shop_name, shop_url in failed_shops:
                    logger.warning(f"失败店铺: {shop_name} - {shop_url}")

    except FileNotFoundError:
        logger.error(f"Excel文件不存在: {excel_file}")
    except Exception as e:
        logger.error(f"程序异常: {e}")
        import traceback
        traceback.print_exc()
    finally:
        logger.info("闲鱼爬虫程序结束")
        logger.info("=" * 50)


if __name__ == "__main__":
    main()
