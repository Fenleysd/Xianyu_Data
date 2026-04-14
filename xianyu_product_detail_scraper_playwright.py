import requests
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
import re
import threading
import queue
import hashlib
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
        logging.getLogger('XianyuProductDetailScraper').warning(f"加载Cookie失败: {e}")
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
        logging.getLogger('XianyuProductDetailScraper').warning(f"检查storage_state失败: {e}")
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
    log_file = os.path.join(log_dir, f'xianyu_product_detail_scraper_{timestamp}.log')
    
    logger = logging.getLogger('XianyuProductDetailScraper')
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


class XianyuProductDetailScraper:
    """闲鱼商品详情爬虫 - Playwright版（直连模式）"""
    
    def __init__(self, headless: bool = True, logger: Optional[logging.Logger] = None):
        self.headless = headless
        self.playwright = None
        self.browser = None
        self.context = None
        self.page = None
        self.logger = logger or logging.getLogger('XianyuProductDetailScraper')
        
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
        user_agent = get_random_user_agent()
        self.logger.info(f"创建Context，User-Agent: {user_agent[:50]}...")

        state_file = get_valid_state_file_path("xianyu_state.json") if config.USE_COOKIE_LOGIN else None

        context_kwargs = {
            "viewport": {"width": 1920, "height": 1080},
            "user_agent": user_agent,
            "locale": 'zh-CN',
            "timezone_id": 'Asia/Shanghai',
            "geolocation": {'latitude': 31.2304, 'longitude': 121.4737},  # 上海坐标
            "permissions": ['geolocation']
        }

        # 如果启用登录态，优先使用storage_state
        if config.USE_COOKIE_LOGIN and state_file:
            context_kwargs["storage_state"] = state_file
            self.logger.info(f"优先使用storage_state登录态: {state_file}")

        self.context = self.browser.new_context(**context_kwargs)

        # storage_state不可用时，回退到Cookie文件
        if config.USE_COOKIE_LOGIN and not state_file:
            cookies = load_cookies(config.COOKIE_FILE)
            if cookies:
                self.context.add_cookies(cookies)
                self.logger.info(f"storage_state不可用，已回退加载 {len(cookies)} 条Cookie")
            else:
                self.logger.warning("storage_state和Cookie均不可用，将使用未登录状态")

        self.page = self.context.new_page()
        self.page.set_default_timeout(config.PAGE_LOAD_TIMEOUT * 1000)
        
        # 注入WebGL指纹伪装脚本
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

    
    def get_title_and_description(self) -> Optional[Dict[str, str]]:
        """提取商品标题和描述"""
        old_title_xpath = '//*[@id="content"]/div[2]/div[2]/div[2]/div[3]/div[1]/div/span/span[1]/span'
        old_container_xpath = '//*[@id="content"]/div[2]/div[2]/div[2]/div[3]/div[1]/div'
        new_title_xpath = '//*[@id="content"]/div[2]/div[2]/div[2]/div[4]/div[1]/div/span[1]'
        new_container_xpath = '//*[@id="content"]/div[2]/div[2]/div[2]/div[4]/div[1]/div'
        backup_title_xpath = '//*[@id="content"]/div[2]/div[2]/div[2]/div[3]/div[1]/div/span'
        backup_container_xpath = '//*[@id="content"]/div[2]/div[2]/div[2]/div[3]/div[1]/div'
        
        xpath_pairs = [
            (old_title_xpath, old_container_xpath, "旧XPath"),
            (new_title_xpath, new_container_xpath, "新XPath"),
            (backup_title_xpath, backup_container_xpath, "备用XPath")
        ]
        
        for title_xpath, container_xpath, xpath_type in xpath_pairs:
            try:
                self.logger.info(f"提取标题，尝试{xpath_type}: {title_xpath}")
                
                # 检查页面是否仍然有效
                if not self.page or self.page.is_closed():
                    self.logger.error("页面已关闭，无法继续提取")
                    raise Exception("页面已关闭")
                
                # 提取标题（主图已加载，页面数据已渲染，直接获取不等待）
                title_element = self.page.locator(title_xpath).first
                if title_element.count() == 0:
                    raise PlaywrightTimeoutError("元素不存在")
                title = title_element.inner_text().strip()
                
                self.logger.info(f"{xpath_type}标题: {title}")
                
                # 检查页面是否仍然有效
                if not self.page or self.page.is_closed():
                    self.logger.error("页面已关闭，无法继续提取")
                    raise Exception("页面已关闭")
                
                # 描述：获取容器内所有文本，移除标题（直接获取不等待）
                container = self.page.locator(container_xpath).first
                if container.count() == 0:
                    raise PlaywrightTimeoutError("元素不存在")
                full_text = container.inner_text()
                
                # 移除标题部分（只替换第一个匹配）
                description = full_text.replace(title, '', 1).strip()
                
                # 清理多余的空白和换行
                description = ' '.join(description.split())
                
                self.logger.info(f"{xpath_type}描述长度: {len(description)} 字符")
                
                # 如果描述过短或无效，使用标题填充
                if len(description) < 3:
                    self.logger.warning(f"{xpath_type}描述过短（{len(description)}字符），使用标题填充描述")
                    description = title
                
                return {
                    'title': title,
                    'description': description
                }
            except PlaywrightTimeoutError:
                self.logger.warning(f"{xpath_type}提取超时，尝试下一个XPath")
                continue
            except Exception as e:
                error_msg = str(e)
                if "closed" in error_msg.lower():
                    self.logger.error(f"{xpath_type}提取时页面已关闭: {e}")
                    raise Exception("页面已关闭，需要重试")
                self.logger.warning(f"{xpath_type}提取失败: {e}，尝试下一个XPath")
                continue
        
        self.logger.error("所有XPath都提取标题和描述失败")
        return None
    
    def get_want_and_view_counts(self) -> Optional[Dict[str, int]]:
        """提取想要数和浏览数"""
        try:
            xpath = '//*[@id="content"]/div[2]/div[2]/div[2]/div[2]/div[2]'
            self.logger.info(f"提取想要数和浏览数，xpath: {xpath}")
            
            self.page.wait_for_selector(xpath, timeout=config.SELECTOR_WAIT_TIMEOUT * 1000)
            
            container = self.page.locator(xpath).first
            text = container.inner_text()
            
            self.logger.info(f"提取到的文本: '{text}'")
            
            want_count = 0
            view_count = 0
            
            try:
                want_match = re.search(r'(\d+)人想要', text)
                if want_match:
                    want_count = int(want_match.group(1))
                    self.logger.info(f"想要数: {want_count}")
                else:
                    self.logger.info("未找到想要数，设置为0")
                    want_count = 0
                
                view_wan_match = re.search(r'(\d+)万浏览', text)
                if view_wan_match:
                    view_count = int(view_wan_match.group(1)) * 10000
                    self.logger.info(f"浏览数: {view_count} (万转换)")
                else:
                    view_match = re.search(r'(\d+)浏览', text)
                    if view_match:
                        view_count = int(view_match.group(1))
                        self.logger.info(f"浏览数: {view_count}")
                    else:
                        self.logger.warning("未找到浏览数")
                        view_count = 0
                    
            except Exception as e:
                self.logger.error(f"解析想要数和浏览数失败: {e}")
                return None
            
            return {
                'want_count': want_count,
                'view_count': view_count
            }
        except PlaywrightTimeoutError:
            self.logger.warning("未找到想要数和浏览数元素，可能商品已被下架或页面结构变化")
            return {
                'want_count': 0,
                'view_count': 0
            }
        except Exception as e:
            self.logger.error(f"提取想要数和浏览数失败: {e}")
            return None
    
    def _get_best_quality_url(self, img_url: str) -> str:
        """获取最佳质量图片URL（原图尺寸，95%质量）
        
        规则: 将压缩参数替换为 _Q95
        使用95%而非100%，因为某些平台对100%质量图片处理有问题
        支持格式:
        - xxx_220x10000Q90.jpg_.webp -> xxx_Q95.jpg_.webp
        - xxx_220x10000.jpg_.webp -> xxx_Q95.jpg_.webp
        """
        import re
        original_url = img_url
        # 匹配 _数字x数字 或 _数字x数字Q数字 (Q参数是可选的)
        best_url = re.sub(r'_\d+x\d+(?:[Qq]\d+)?', '_Q95', img_url)
        
        if best_url != original_url:
            self.logger.info(f"图片URL转换(95%质量): {original_url[:80]}... -> {best_url[:80]}...")
        
        return best_url
    
    def _get_high_quality_url(self, img_url: str) -> str:
        """获取高清图片URL（原图尺寸，90%质量）- 降级备选
        
        规则: 将压缩参数替换为 _Q90
        """
        import re
        # 匹配 _数字x数字 或 _数字x数字Q数字 (Q参数是可选的)
        return re.sub(r'_\d+x\d+(?:[Qq]\d+)?', '_Q90', img_url)

    def _convert_to_png_if_needed(self, image_path: str) -> bool:
        """
        将图片转换为PNG格式（如果需要），保留原图尺寸
        
        为什么用PNG:
        1. PNG是无损压缩，保证图片质量100%不损失
        2. 阿奇索上传后不会被二次压缩变模糊
        3. 适合后续编辑和多次上传
        
        保留原图尺寸:
        1. 原图清晰度最高，避免因resize导致细节丢失
        2. 阿奇索等平台有自己的压缩策略，提供高清原图让其自己处理更好
        """
        try:
            from PIL import Image
            
            # 检查是否已经是PNG
            if image_path.lower().endswith('.png'):
                return True
            
            with Image.open(image_path) as img:
                original_size = img.size
                original_mode = img.mode
                
                # 转换为RGBA模式（保留透明度，如果没有透明则转成RGB）
                if img.mode in ('RGBA', 'LA', 'P'):
                    # 如果原图有透明通道，保持RGBA
                    if img.mode == 'P':
                        img = img.convert('RGBA')
                    elif img.mode == 'LA':
                        img = img.convert('RGBA')
                elif img.mode != 'RGB':
                    # 其他模式转RGB
                    img = img.convert('RGB')
                
                # 生成PNG路径
                png_path = image_path.rsplit('.', 1)[0] + '.png'
                
                # 保存为PNG，保留原尺寸（PNG是无损压缩）
                img.save(png_path, 'PNG', optimize=True)
                
                # 删除原文件（如果是webp/jpg等）
                if os.path.exists(image_path) and image_path != png_path:
                    os.remove(image_path)
                
                file_size = os.path.getsize(png_path) / 1024  # KB
                self.logger.info(f"图片已转换为PNG，保留原尺寸 {original_size[0]}x{original_size[1]}: {png_path} ({file_size:.1f}KB)")
                return True
                
        except Exception as e:
            self.logger.error(f"图片格式转换失败: {e}")
            return False

    def download_image(self, img_url: str, save_path: str, max_retry: int = 3) -> Optional[str]:
        """
        下载图片到本地，优先使用95%质量，失败时降级到90%质量
        保留原图尺寸，统一转换为PNG格式
        """
        # 先生成临时保存路径（使用原URL的扩展名）
        temp_save_path = save_path
        
        # 生成两种URL
        best_img_url = self._get_best_quality_url(img_url)   # 95%质量
        hq_img_url = self._get_high_quality_url(img_url)      # 90%质量
        
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Referer': 'https://www.goofish.com/'
        }
        
        # 第一步：尝试下载95%质量图片
        if best_img_url != img_url:
            for attempt in range(max_retry):
                try:
                    self.logger.info(f"下载95%质量图片（尝试 {attempt + 1}/{max_retry}）: {best_img_url[:80]}...")
                    
                    response = requests.get(best_img_url, headers=headers, timeout=30)
                    
                    if response.status_code == 200:
                        with open(temp_save_path, 'wb') as f:
                            f.write(response.content)
                        
                        # 转换为PNG（保留原尺寸）
                        if self._convert_to_png_if_needed(temp_save_path):
                            # 获取最终文件路径（如果是转换后的png）
                            final_path = temp_save_path.rsplit('.', 1)[0] + '.png'
                            abs_path = os.path.abspath(final_path)
                            file_size = os.path.getsize(final_path) / 1024  # KB
                            self.logger.info(f"95%质量图片下载成功(保留原尺寸): {abs_path} ({file_size:.1f}KB)")
                            return abs_path
                        return None
                    elif response.status_code == 404:
                        self.logger.warning(f"95%质量图片不存在(404)，准备降级到90%质量")
                        break  # 直接降级，不再重试
                    else:
                        self.logger.warning(f"95%质量图片下载失败，状态码: {response.status_code}")
                        
                except Exception as e:
                    self.logger.error(f"95%质量图片下载异常（尝试 {attempt + 1}/{max_retry}）: {e}")
                    if attempt < max_retry - 1:
                        time.sleep(2)
        
        # 第二步：降级到90%质量
        if hq_img_url != best_img_url:
            self.logger.info(f"降级到90%质量: {hq_img_url[:80]}...")
        
        for attempt in range(max_retry):
            try:
                self.logger.info(f"下载90%质量图片（尝试 {attempt + 1}/{max_retry}）")
                
                response = requests.get(hq_img_url, headers=headers, timeout=30)
                
                if response.status_code == 200:
                    with open(temp_save_path, 'wb') as f:
                        f.write(response.content)
                    
                    # 转换为PNG（保留原尺寸）
                    if self._convert_to_png_if_needed(temp_save_path):
                        final_path = temp_save_path.rsplit('.', 1)[0] + '.png'
                        abs_path = os.path.abspath(final_path)
                        file_size = os.path.getsize(final_path) / 1024  # KB
                        self.logger.info(f"90%质量图片下载成功(保留原尺寸): {abs_path} ({file_size:.1f}KB)")
                        return abs_path
                    return None
                else:
                    self.logger.warning(f"90%质量图片下载失败，状态码: {response.status_code}")
                    
            except Exception as e:
                self.logger.error(f"90%质量图片下载异常（尝试 {attempt + 1}/{max_retry}）: {e}")
                if attempt < max_retry - 1:
                    time.sleep(2)
        
        self.logger.error(f"图片下载失败，已尝试95%质量和90%质量两种方式")
        return None
    
    def get_all_images(self, shop_name: str, product_url: str) -> List[str]:
        """获取商品所有图片并下载到本地，返回图片路径列表"""
        image_paths = []
        
        # 检查是否启用图片下载
        if not getattr(config, 'ENABLE_IMAGE_DOWNLOAD', True):
            self.logger.info("图片下载已禁用，跳过下载")
            return image_paths
        
        try:
            # 图片容器xpath
            container_xpath = '//*[@id="content"]/div[2]/div[2]/div[1]/div[1]'
            self.logger.info(f"提取所有图片，容器xpath: {container_xpath}")
            
            # 先检查图片容器是否存在（包括隐藏状态）
            container_element = self.page.query_selector(f'xpath={container_xpath}')
            
            if container_element:
                # 检查容器是否可见
                is_visible = container_element.is_visible()
                self.logger.info(f"图片容器存在，可见性: {is_visible}")
                
                if is_visible:
                    # 多图商品：容器可见，获取容器内所有图片
                    container = self.page.locator(f'xpath={container_xpath}')
                    img_elements = container.locator('img').all()
                    
                    self.logger.info(f"找到 {len(img_elements)} 张图片")
                    
                    if len(img_elements) > 0:
                        url_hash = hashlib.md5(product_url.encode()).hexdigest()[:8]
                        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
                        safe_shop_name = re.sub(r'[\\/*?:"<>|]', '_', shop_name)
                        
                        save_dir = config.IMAGE_SAVE_DIR
                        if not os.path.exists(save_dir):
                            os.makedirs(save_dir)
                            self.logger.info(f"创建图片保存目录: {save_dir}")
                        
                        # 遍历所有图片并下载
                        for idx, img_element in enumerate(img_elements):
                            try:
                                img_url = img_element.get_attribute('src')
                                
                                if not img_url:
                                    self.logger.warning(f"第 {idx + 1} 张图片未获取到URL，跳过")
                                    continue
                                
                                if img_url.startswith('//'):
                                    img_url = 'https:' + img_url
                                
                                self.logger.info(f"第 {idx + 1} 张图片URL: {img_url}")
                                
                                # 文件名带序号（最终保存为PNG）
                                filename = f"{safe_shop_name}_{url_hash}_{timestamp}_{idx + 1}.png"
                                save_path = os.path.join(save_dir, filename)
                                
                                abs_path = self.download_image(img_url, save_path, max_retry=config.MAX_IMAGE_RETRY)
                                
                                if abs_path:
                                    image_paths.append(abs_path)
                                else:
                                    self.logger.warning(f"第 {idx + 1} 张图片下载失败")
                                    
                            except Exception as e:
                                self.logger.error(f"处理第 {idx + 1} 张图片时出错: {e}")
                                continue
                        
                        self.logger.info(f"成功下载 {len(image_paths)} 张图片")
                        return image_paths
                    else:
                        self.logger.warning("容器内未找到任何图片元素")
                else:
                    # 单图商品：容器存在但隐藏，下载主图
                    self.logger.info("图片容器隐藏，这是单图商品，尝试下载主图...")
                    return self._download_main_image(shop_name, product_url)
            else:
                self.logger.warning("未找到图片容器元素，尝试下载主图...")
                return self._download_main_image(shop_name, product_url)
            
            return image_paths
            
        except Exception as e:
            self.logger.error(f"获取所有图片失败: {e}")
            return image_paths
    
    def _download_main_image(self, shop_name: str, product_url: str) -> List[str]:
        """下载主图（用于单图商品），返回图片路径列表"""
        image_paths = []
        
        # 检查是否启用图片下载
        if not getattr(config, 'ENABLE_IMAGE_DOWNLOAD', True):
            self.logger.info("图片下载已禁用，跳过主图下载")
            return image_paths
        
        # 主图xpath列表（优先级顺序）
        main_image_xpaths = [
            '//*[@id="content"]/div[2]/div[2]/div[1]/div[2]/div[1]/div[2]/div/div/div/div/div/div/div/img',
            '//*[@id="content"]/div[2]/div[2]/div[1]/div[2]/div[1]/div[4]/div/div/div/div/div[2]/div/div/img'
        ]
        
        try:
            url_hash = hashlib.md5(product_url.encode()).hexdigest()[:8]
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            safe_shop_name = re.sub(r'[\\/*?:"<>|]', '_', shop_name)
            
            save_dir = config.IMAGE_SAVE_DIR
            if not os.path.exists(save_dir):
                os.makedirs(save_dir)
                self.logger.info(f"创建图片保存目录: {save_dir}")
            
            # 依次尝试主图xpath
            for idx, xpath in enumerate(main_image_xpaths):
                try:
                    self.logger.info(f"尝试主图xpath {idx + 1}: {xpath}")
                    img_element = self.page.locator(f'xpath={xpath}').first
                    
                    if img_element.count() == 0:
                        self.logger.warning(f"主图xpath {idx + 1} 未找到元素")
                        continue
                    
                    img_url = img_element.get_attribute('src')
                    
                    if not img_url:
                        self.logger.warning(f"主图xpath {idx + 1} 未获取到URL")
                        continue
                    
                    if img_url.startswith('//'):
                        img_url = 'https:' + img_url
                    
                    self.logger.info(f"主图URL: {img_url}")
                    
                    # 文件名（最终保存为PNG）
                    filename = f"{safe_shop_name}_{url_hash}_{timestamp}_1.png"
                    save_path = os.path.join(save_dir, filename)
                    
                    abs_path = self.download_image(img_url, save_path, max_retry=config.MAX_IMAGE_RETRY)
                    
                    if abs_path:
                        image_paths.append(abs_path)
                        self.logger.info(f"主图下载成功: {abs_path}")
                        return image_paths  # 成功下载后直接返回
                    else:
                        self.logger.warning(f"主图下载失败")
                        
                except Exception as e:
                    self.logger.error(f"主图xpath {idx + 1} 处理失败: {e}")
                    continue
            
            self.logger.error("所有主图xpath都尝试失败")
            return image_paths
            
        except Exception as e:
            self.logger.error(f"下载主图失败: {e}")
            return image_paths
    
    def _check_product_deleted(self) -> bool:
        """检测商品是否被删除"""
        try:
            deleted_xpath = '//*[@id="content"]/div[2]/div[1]/div[1]'
            element = self.page.query_selector(f'xpath={deleted_xpath}')
            if element and element.is_visible():
                try:
                    text = element.inner_text()
                    self.logger.info(f"检测到商品删除标识元素，文本: {text[:100] if text else '空'}")
                    delete_keywords = ['删除', '删掉', '下架', '不存在', '失效', '宝贝被删', '找不到']
                    if text and any(kw in text for kw in delete_keywords):
                        self.logger.info("确认商品已被删除")
                        return True
                    else:
                        self.logger.info("元素文本不包含删除关键词，可能是其他弹窗")
                        return False
                except:
                    pass
        except Exception as e:
            self.logger.debug(f"检测商品删除状态异常: {e}")
        return False

    def extract_product_info(self, product_url: str, shop_name: str, shop_url: str) -> Optional[Dict]:
        """提取单个商品的详细信息
        
        Raises:
            ProductDeletedException: 商品已被删除或下架
        """
        try:
            # 访问前添加随机延迟
            delay = random.uniform(config.MIN_DELAY, config.MAX_DELAY)
            self.logger.info(f"访问前延迟: {delay:.2f}秒")
            time.sleep(delay)
            
            self.logger.info(f"访问商品链接: {product_url}")
            self.page.goto(product_url, wait_until='commit', timeout=15000)
            self.logger.info("页面加载请求已发起")
            
            # 等待页面完全渲染
            time.sleep(1)
            
            # 检测商品是否被删除（先于等待主图）
            self.logger.info("检测商品状态...")
            if self._check_product_deleted():
                self.logger.info(f"商品已被删除或下架，跳过: {product_url}")
                raise ProductDeletedException(f"商品已删除: {product_url}")
            self.logger.info("商品状态正常")
            
            # 等待图片容器加载（最多1秒，单图商品容器是隐藏的）
            self.logger.info("等待图片容器加载...")
            img_container_xpath = '//*[@id="content"]/div[2]/div[2]/div[1]/div[1]'
            try:
                self.page.wait_for_selector(f'xpath={img_container_xpath}', timeout=1000)
                self.logger.info("图片容器已加载")
            except PlaywrightTimeoutError:
                self.logger.info("图片容器加载超时，继续处理...")
            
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
            
            title_desc = self.get_title_and_description()

            slider_not_found_count = 0
            total_slider_rounds = 0
            max_total_slider_rounds = 6
            while not title_desc and total_slider_rounds < max_total_slider_rounds:
                total_slider_rounds += 1
                self.logger.warning(
                    f"首次采集未拿到标题/描述，尝试检测并处理滑块验证（总轮次 {total_slider_rounds}/{max_total_slider_rounds}）"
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
                    self.logger.info("滑块处理完成，重新尝试提取标题/描述")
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
                title_desc = self.get_title_and_description()

            if not title_desc:
                self.logger.error("提取标题和描述失败")
                return None
            
            want_view = self.get_want_and_view_counts()
            if not want_view:
                self.logger.error("提取想要数和浏览数失败")
                want_view = {'want_count': 0, 'view_count': 0}
            
            image_paths = self.get_all_images(shop_name, product_url)
            if not image_paths:
                self.logger.warning("所有图片下载失败，但继续处理其他字段")
            
            result = {
                'shop_name': shop_name,
                'shop_url': shop_url,
                'product_link': product_url,
                'title': title_desc['title'],
                'description': title_desc['description'],
                'want_count': want_view['want_count'],
                'view_count': want_view['view_count'],
                'image_paths': image_paths
            }
            
            self.logger.info(f"商品信息提取完成")
            
            return result
            
        except Exception as e:
            self.logger.error(f"提取商品信息异常: {e}")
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


def scrape_with_retry(shop_name: str, shop_url: str, product_url: str, logger: logging.Logger) -> Optional[Dict]:
    """带重试机制的采集函数"""
    logger.info(f"开始采集商品: {product_url}")
    
    scraper = None
    
    for attempt in range(config.MAX_RETRY + 1):
        try:
            if not scraper:
                scraper = XianyuProductDetailScraper(
                    headless=config.HEADLESS, 
                    logger=logger
                )
                scraper.start_browser()
            
            data = scraper.extract_product_info(product_url, shop_name, shop_url)
            if data:
                logger.info(f"商品 {product_url} 采集成功")
                scraper.close_browser()
                scraper = None
                return data
            else:
                logger.warning(f"商品 {product_url} 未获取到数据")
                
        except ProductDeletedException as e:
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


def worker_thread(task_queue: queue.Queue, result_queue: queue.Queue, failed_queue: queue.Queue, logger: logging.Logger, thread_id: int):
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
            
            index, shop_name, shop_url, product_url = task
            
            logger.info(f"线程 {thread_id} 处理商品: {product_url}")
            
            data = None
            product_deleted = False
            
            for attempt in range(config.MAX_RETRY + 1):
                try:
                    if not scraper:
                        scraper = XianyuProductDetailScraper(
                            headless=config.HEADLESS, 
                            logger=logger
                        )
                        scraper.start_browser()
                    
                    data = scraper.extract_product_info(product_url, shop_name, shop_url)
                    
                    if data:
                        logger.info(f"商品 {product_url} 采集成功")
                        break
                    else:
                        logger.warning(f"商品 {product_url} 未获取到数据（尝试 {attempt + 1}/{config.MAX_RETRY + 1}）")
                except ProductDeletedException as e:
                    logger.info(f"商品已删除，跳过: {product_url}")
                    product_deleted = True
                    break
                except Exception as e:
                    logger.error(f"商品 {product_url} 第 {attempt + 1} 次采集失败: {e}")
                    if scraper:
                        scraper.close_browser()
                        scraper = None
            
            if data:
                result_queue.put((index, data))
                logger.info(f"线程 {thread_id} 成功处理商品 {product_url}")
            elif not product_deleted:
                failed_queue.put((index, shop_name, shop_url, product_url))
                logger.warning(f"线程 {thread_id} 处理商品 {product_url} 失败")
            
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
    logger.info("闲鱼商品详情爬虫程序启动（多线程模式）- Playwright版（直连模式）")
    logger.info("=" * 50)
    
    logger.info(f"线程数: {config.THREAD_COUNT}")
    logger.info(f"最大重试次数: {config.MAX_RETRY}")
    logger.info(f"主图下载重试次数: {config.MAX_IMAGE_RETRY}")
    logger.info(f"图片保存目录: {config.IMAGE_SAVE_DIR}")
    
    excel_file = config.EXCEL_INPUT_FILE
    
    # 生成带时间戳的输出文件名
    timestamp = datetime.now().strftime('%Y%m%d_%H%M')
    output_dir = os.path.dirname(config.EXCEL_OUTPUT_FILE)
    output_filename = os.path.basename(config.EXCEL_OUTPUT_FILE)
    filename_base, ext = os.path.splitext(output_filename)
    output_file = os.path.join(output_dir, f"{filename_base}_详情_{timestamp}{ext}")
    
    try:
        df = pd.read_excel(excel_file)
        logger.info(f"读取到 {len(df)} 条商品数据")
        
        if len(df.columns) < 3:
            logger.error("Excel文件至少需要3列：店铺名称、店铺链接和商品链接")
            return
        
        task_queue = queue.Queue()
        result_queue = queue.Queue()
        failed_queue = queue.Queue()
        
        for index, row in df.iterrows():
            shop_name = row.iloc[0]
            shop_url = row.iloc[1]
            product_url = row.iloc[2]
            task_queue.put((index, shop_name, shop_url, product_url))
        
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
        
        failed_products = []
        while not failed_queue.empty():
            failed_products.append(failed_queue.get())
        
        if all_results:
            all_results.sort(key=lambda item: item[0])
            ordered_results = [item[1] for item in all_results]
            result_df = pd.DataFrame(ordered_results)
            def format_path_list(paths):
                if not paths:
                    return '[]'
                formatted_paths = [f"'{p}'" for p in paths]
                return '[' + ', '.join(formatted_paths) + ']'
            result_df['image_paths'] = result_df['image_paths'].apply(format_path_list)
            result_df.to_excel(output_file, index=False)
            logger.info(f"\n{'='*50}")
            logger.info(f"爬取完成！共成功抓取 {len(ordered_results)} 条商品详情")
            logger.info(f"结果已保存到: {output_file}")
            
            logger.info(f"{'='*50}")
        else:
            logger.warning("\n未抓取到任何数据")
        
        if failed_products:
            failed_products.sort(key=lambda item: item[0])
            logger.info(f"\n失败的商品数量: {len(failed_products)}")
            failed_df = pd.DataFrame(
                [(shop_name, shop_url, product_url) for _, shop_name, shop_url, product_url in failed_products],
                columns=['店铺名称', '店铺链接', '商品链接']
            )
            failed_output_file = config.FAILED_PRODUCTS_OUTPUT_FILE
            failed_df.to_excel(failed_output_file, index=False)
            logger.info(f"失败商品链接已保存到: {failed_output_file}")
            for _, shop_name, shop_url, product_url in failed_products:
                logger.warning(f"失败商品: {shop_name} - {product_url}")
    
    except FileNotFoundError:
        logger.error(f"Excel文件不存在: {excel_file}")
    except Exception as e:
        logger.error(f"程序异常: {e}")
        import traceback
        traceback.print_exc()
    finally:
        logger.info("闲鱼商品详情爬虫程序结束")
        logger.info("=" * 50)


if __name__ == "__main__":
    main()
