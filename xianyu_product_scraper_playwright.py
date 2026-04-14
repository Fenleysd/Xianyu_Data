from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError
import time
import json
from datetime import datetime
import random
from typing import Optional, Dict, List
import pandas as pd
import config
import logging
import os
import threading
import queue
from xianyu_slider_solver import handle_slider_if_present


def load_cookies(filepath: str) -> Optional[List[Dict]]:
    """从文件加载Cookie"""
    if not os.path.exists(filepath):
        return None
    try:
        with open(filepath, 'r', encoding='utf-8') as f:
            cookies = json.load(f)
        return cookies
    except Exception as e:
        logging.getLogger('XianyuProductScraper').warning(f"加载Cookie失败: {e}")
        return None


def get_storage_state_path() -> Optional[str]:
    """获取可用的 storage_state 文件路径（优先 xianyu_state.json）"""
    state_file = "xianyu_state.json"
    if not os.path.exists(state_file):
        return None

    try:
        if os.path.getsize(state_file) <= 0:
            logging.getLogger('XianyuProductScraper').warning("storage_state 文件为空，将回退到 Cookie")
            return None
    except Exception as e:
        logging.getLogger('XianyuProductScraper').warning(f"检查 storage_state 文件失败: {e}")
        return None

    return state_file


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
    log_file = os.path.join(log_dir, f'xianyu_product_scraper_{timestamp}.log')
    
    logger = logging.getLogger('XianyuProductScraper')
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


class XianyuProductScraper:
    """闲鱼商品链接爬虫 - Playwright版（直连模式）"""
    
    def __init__(self, headless: bool = True, logger: Optional[logging.Logger] = None):
        self.headless = headless
        self.playwright = None
        self.browser = None
        self.context = None
        self.page = None
        self.logger = logger or logging.getLogger('XianyuProductScraper')
        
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
        """创建Context（直连模式）"""
        self.logger.info("创建Context（直连模式）")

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

    
    def click_onsale_button(self) -> bool:
        """点击在售按钮"""
        try:
            onsale_selectors = [
                "#content >> text=在售",
                "button:has-text('在售')",
                "div:has-text('在售')",
                "span:has-text('在售')",
                "a:has-text('在售')",
            ]
            
            self.logger.info(f"查找'在售'按钮...")
            
            for i, selector in enumerate(onsale_selectors, 1):
                try:
                    self.logger.debug(f"尝试第 {i}/{len(onsale_selectors)} 个选择器: {selector}")
                    self.page.click(selector, timeout=3000)
                    self.logger.info(f"找到'在售'按钮（使用选择器 {i}），点击成功")
                    time.sleep(2)
                    return True
                except PlaywrightTimeoutError:
                    continue
            
            self.logger.warning(f"未找到'在售'按钮，可能页面结构已变化或已在'在售'页面")
            return True
        except Exception as e:
            self.logger.error(f"点击'在售'按钮失败: {e}")
            return False
    
    def _count_product_links(self) -> int:
        """统计当前页面的商品链接数量"""
        try:
            links = []
            elements = self.page.locator("a[href*='item?id=']").all()
            for element in elements:
                href = element.get_attribute('href')
                if href and 'login' not in href and 'site' not in href:
                    links.append(href)
            return len(set(links))
        except Exception as e:
            self.logger.debug(f"统计商品链接数量失败: {e}")
            return 0
    
    def scroll_to_bottom(self, max_no_increase_count: int = 3) -> None:
        """滚动到底部，直到连续多次滚动后商品链接数量不再增加"""
        self.logger.info(f"开始滚动加载所有商品（最多连续 {max_no_increase_count} 次无增加即停止）...")

        no_increase_count = 0
        scroll_round = 0
        last_link_count = self._count_product_links()
        self.logger.info(f"初始商品链接数量: {last_link_count}")

        while no_increase_count < max_no_increase_count:
            scroll_round += 1
            self.logger.info(f"滚动第 {scroll_round} 次...")

            self.page.evaluate("window.scrollTo(0, document.body.scrollHeight);")
            self.page.wait_for_load_state("networkidle", timeout=10000)
            time.sleep(config.SCROLL_WAIT_TIME)

            current_link_count = self._count_product_links()

            if current_link_count > last_link_count:
                increase = current_link_count - last_link_count
                self.logger.info(f"商品链接增加: {last_link_count} -> {current_link_count} (+{increase})")
                no_increase_count = 0
            else:
                no_increase_count += 1
                self.logger.info(f"商品链接数量未变化: {current_link_count}（连续 {no_increase_count}/{max_no_increase_count} 次无增加）")

            last_link_count = current_link_count

        self.logger.info(f"滚动完成，共滚动 {scroll_round} 次，最终商品链接数量: {last_link_count}")
    
    def extract_all_product_links(self) -> List[str]:
        """提取所有商品链接"""
        try:
            self.logger.info("开始提取所有商品链接...")
            
            links = []
            elements = self.page.locator("a[href*='item?id=']").all()
            
            for element in elements:
                href = element.get_attribute('href')
                if href and 'login' not in href and 'site' not in href:
                    links.append(href)
            
            links = list(set(links))
            
            self.logger.info(f"共提取到 {len(links)} 个商品链接")
            self.logger.debug(f"商品链接: {json.dumps(links, ensure_ascii=False, indent=2)}")
            
            return links
        except Exception as e:
            self.logger.error(f"提取商品链接失败: {e}")
            return []
    
    def get_shop_product_links(self, shop_url: str, shop_name: str) -> Optional[List[Dict]]:
        """获取店铺的所有商品链接"""
        try:
            self.logger.info(f"访问店铺页面: {shop_url}")
            self.page.goto(shop_url)
            self.page.wait_for_load_state("networkidle", timeout=30000)
            time.sleep(2)

            # 如果启用了Cookie登录，跳过普通登录弹窗检测（但滑块仍可能出现）
            if config.USE_COOKIE_LOGIN:
                self.logger.info("已启用Cookie登录，跳过普通登录弹窗检测")
            elif config.ENABLE_LOGIN_POPUP_DETECTION:
                self._handle_login_popup()
            else:
                self.logger.info("登录弹窗检测已禁用")
            
            banned_selector = ".error-container--gR09QzY4"
            try:
                banned_count = self.page.locator(banned_selector).count()
                if banned_count > 0:
                    banned_element = self.page.locator(banned_selector).first
                    if banned_element.is_visible():
                        self.logger.warning("检测到店铺封号页面")
                        return None
                    else:
                        self.logger.debug("未检测到封号页面")
                else:
                    self.logger.debug("未检测到封号页面")
            except Exception:
                self.logger.debug("未检测到封号页面")
            
            if not self.click_onsale_button():
                self.logger.error("点击'在售'按钮失败，视为采集失败")
                return None
            
            self.scroll_to_bottom()
            
            product_links = self.extract_all_product_links()

            slider_not_found_count = 0
            while not product_links and slider_not_found_count < 3:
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
                    self.logger.info("滑块处理完成，重新尝试采集商品链接")
                else:
                    self.logger.warning("滑块处理未通过，继续尝试采集")

                self.page.wait_for_timeout(800)
                self.scroll_to_bottom()
                product_links = self.extract_all_product_links()
            
            if not product_links:
                self.logger.warning("未提取到任何商品链接")
                return None
            
            results = []
            for link in product_links:
                results.append({
                    'shop_name': shop_name,
                    'shop_url': shop_url,
                    'product_link': link
                })
            
            self.logger.info(f"店铺 {shop_name} 共获取 {len(results)} 个商品链接")
            
            return results
            
        except Exception as e:
            self.logger.error(f"获取店铺商品链接异常: {e}")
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
    
    def scrape_shop(self, shop_name: str, shop_url: str) -> Optional[List[Dict]]:
        """爬取店铺商品链接"""
        self.logger.info("直连模式")
        
        if not self.browser:
            self.start_browser()
        
        data = self.get_shop_product_links(shop_url, shop_name)
        
        if data:
            self.logger.info(f"店铺 {shop_name} 数据抓取成功")
            
            delay = random.uniform(config.MIN_DELAY, config.MAX_DELAY)
            self.logger.info(f"抓取完成，等待 {delay:.1f} 秒...")
            time.sleep(delay)
            self.logger.info("等待完成")
        
        return data


def scrape_with_retry(shop_name: str, shop_url: str, logger: logging.Logger) -> Optional[List[Dict]]:
    """带重试机制的采集函数"""
    logger.info(f"开始采集店铺: {shop_name}")
    
    scraper = None
    
    for attempt in range(config.MAX_RETRY + 1):
        try:
            if not scraper:
                scraper = XianyuProductScraper(
                    headless=config.HEADLESS, 
                    logger=logger
                )
                scraper.start_browser()
            
            data = scraper.get_shop_product_links(shop_url, shop_name)
            if data:
                logger.info(f"店铺 {shop_name} 采集成功，获取 {len(data)} 个商品链接")
                scraper.close_browser()
                scraper = None
                return data
            else:
                logger.warning(f"店铺 {shop_name} 未获取到数据")
                
        except Exception as e:
            logger.error(f"店铺 {shop_name} 第 {attempt + 1} 次采集失败: {e}")
            if scraper:
                scraper.close_browser()
                scraper = None
            continue
    
    if scraper:
        scraper.close_browser()
    
    logger.error(f"店铺 {shop_name} 重试 {config.MAX_RETRY} 次后仍然失败，跳过")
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
                        scraper = XianyuProductScraper(
                            headless=config.HEADLESS, 
                            logger=logger
                        )
                        scraper.start_browser()
                    
                    data = scraper.get_shop_product_links(shop_url, shop_name)
                    
                    if data:
                        logger.info(f"店铺 {shop_name} 采集成功，获取 {len(data)} 个商品链接")
                        break
                    else:
                        logger.warning(f"店铺 {shop_name} 未获取到数据（尝试 {attempt + 1}/{config.MAX_RETRY + 1}）")
                except Exception as e:
                    logger.error(f"店铺 {shop_name} 第 {attempt + 1} 次采集失败: {e}")
                    if scraper:
                        scraper.close_browser()
                        scraper = None
            
            if data:
                for item in data:
                    result_queue.put(item)
                logger.info(f"线程 {thread_id} 成功处理店铺 {shop_name}")
            else:
                failed_queue.put((shop_name, shop_url))
                logger.warning(f"线程 {thread_id} 处理店铺 {shop_name} 失败")
            
            task_queue.task_done()
            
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
    logger.info("闲鱼商品链接爬虫程序启动（多线程模式）- Playwright版（直连模式）")
    logger.info("=" * 50)
    
    logger.info(f"线程数: {config.THREAD_COUNT}")
    logger.info(f"最大重试次数: {config.MAX_RETRY}")
    
    excel_file = config.EXCEL_INPUT_FILE
    
    # 生成带时间戳的输出文件名
    timestamp = datetime.now().strftime('%Y%m%d_%H%M')
    output_dir = os.path.dirname(config.EXCEL_OUTPUT_FILE)
    output_filename = os.path.basename(config.EXCEL_OUTPUT_FILE)
    filename_base, ext = os.path.splitext(output_filename)
    output_file = os.path.join(output_dir, f"{filename_base}_{timestamp}{ext}")
    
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
            logger.info(f"爬取完成！共成功抓取 {len(all_results)} 条商品链接")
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
        logger.info("闲鱼商品链接爬虫程序结束")
        logger.info("=" * 50)


if __name__ == "__main__":
    main()
