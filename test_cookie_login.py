"""
闲鱼登录状态保存脚本（推荐：storage_state）
用于测试并保存可复用的登录状态（Cookie + LocalStorage）
"""
import os
import random
from pathlib import Path
from playwright.sync_api import sync_playwright
import config


# 状态文件路径（推荐使用 storage_state，而不是仅 Cookie）
STATE_FILE = "xianyu_state.json"

# 常见桌面端 UA 池（降低固定指纹特征）
USER_AGENT_POOL = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36 Edg/124.0.0.0",
]

# 基础反检测脚本（仅做轻量伪装，避免过激配置）
ANTI_DETECTION_SCRIPT = """
() => {
    Object.defineProperty(navigator, 'webdriver', {
        get: () => undefined,
    });

    Object.defineProperty(navigator, 'languages', {
        get: () => ['zh-CN', 'zh', 'en-US', 'en'],
    });

    Object.defineProperty(navigator, 'platform', {
        get: () => 'Win32',
    });

    Object.defineProperty(navigator, 'hardwareConcurrency', {
        get: () => 8,
    });

    if (!window.chrome) {
        window.chrome = { runtime: {} };
    }

    const originalQuery = window.navigator.permissions?.query;
    if (originalQuery) {
        window.navigator.permissions.query = (parameters) => (
            parameters?.name === 'notifications'
                ? Promise.resolve({ state: Notification.permission })
                : originalQuery(parameters)
        );
    }
}
"""


def get_state_file_path(filepath: str = STATE_FILE) -> Path:
    """获取状态文件绝对路径"""
    return Path(filepath).resolve()


def save_storage_state(context, filepath: str = STATE_FILE):
    """保存完整登录状态（Cookie + LocalStorage）"""
    state_path = get_state_file_path(filepath)
    context.storage_state(path=str(state_path))
    print(f"登录状态已保存到: {state_path}")


def has_valid_state_file(filepath: str = STATE_FILE) -> bool:
    """检查状态文件是否存在且非空"""
    state_path = Path(filepath)
    if not state_path.exists():
        print(f"状态文件不存在: {state_path.resolve()}")
        return False
    if state_path.stat().st_size == 0:
        print(f"状态文件为空: {state_path.resolve()}")
        return False
    return True


def handle_keep_login_popup(page):
    """
    处理'保持登录'弹窗
    尝试多种常见的选择器来点击确认按钮
    """
    page.wait_for_timeout(3000)

    popup_selectors = [
        "[class*='modal']",
        "[class*='dialog']",
        "[class*='popup']",
        "[role='dialog']",
        ".fish-dialog",
        ".ant-modal",
    ]

    button_selectors = [
        "text=保持登录",
        "text=是,下次免登录",
        "text=是，下次免登录",
        "text=保持登录并同步",
        "button:has-text('保持')",
        "button:has-text('是')",
        "button:has-text('确认')",
        "button:has-text('确定')",
        "button:has-text('同意')",
        ".next-btn-primary",
        ".next-dialog-btn",
        ".fish-button-primary",
        "[role='dialog'] button.primary",
        "[role='dialog'] button:first-child",
        "[class*='dialog'] button:first-of-type",
    ]

    for selector in button_selectors:
        try:
            button = page.locator(selector).first
            if button.is_visible(timeout=2000):
                print(f"发现保持登录弹窗，点击按钮: {selector}")
                button.click(timeout=3000)
                page.wait_for_timeout(1000)
                print("已点击保持登录按钮")
                return True
        except Exception:
            continue

    for popup_selector in popup_selectors:
        try:
            popup = page.locator(popup_selector).first
            if popup.is_visible(timeout=2000):
                print(f"发现弹窗: {popup_selector}")
                buttons = popup.locator("button").all()
                if buttons:
                    buttons[0].click()
                    page.wait_for_timeout(1000)
                    print("已点击弹窗内第一个按钮")
                    return True
        except Exception:
            continue

    try:
        page.keyboard.press("Enter")
        page.wait_for_timeout(1000)
        print("已按回车键确认")
        return True
    except Exception:
        pass

    try:
        page.evaluate(
            """
            () => {
                const elements = document.querySelectorAll('button, div[role="button"], span[role="button"]');
                for (const el of elements) {
                    const text = (el.textContent || '').trim();
                    if (text.includes('保持') || text.includes('是') || text.includes('确定')) {
                        el.click();
                        return true;
                    }
                }
                return false;
            }
            """
        )
        print("已通过JS尝试点击按钮")
        return True
    except Exception:
        pass

    try:
        page.keyboard.press("Tab")
        page.wait_for_timeout(500)
        page.keyboard.press("Enter")
        page.wait_for_timeout(1000)
        print("已通过Tab+Enter确认")
        return True
    except Exception:
        pass

    print("未找到保持登录弹窗或无法点击")
    return False


def check_login_status(page) -> bool:
    """检查当前是否登录（基于页面元素启发式判断）"""
    page.wait_for_timeout(3000)

    # 未登录常见入口
    login_entry_selectors = [
        "text=登录",
        "text=请登录",
        "text=立即登录",
    ]

    for selector in login_entry_selectors:
        try:
            if page.locator(selector).first.is_visible(timeout=1500):
                return False
        except Exception:
            continue

    # 登录后常见元素（不保证 100% 准确，但可用于快速判断）
    logged_in_hints = [
        "text=我的",
        "text=消息",
        "text=发布",
        "[class*='avatar']",
        "[class*='nickname']",
        "[class*='user']",
    ]

    for selector in logged_in_hints:
        try:
            if page.locator(selector).first.is_visible(timeout=1000):
                return True
        except Exception:
            continue

    return False


def create_context(browser, storage_state_path: str | None = None):
    """创建统一配置的浏览器上下文（附带轻量反检测参数）"""
    user_agent = random.choice(USER_AGENT_POOL)
    context_options = {
        "viewport": {"width": 1920, "height": 1080},
        "user_agent": user_agent,
        "locale": "zh-CN",
        "timezone_id": "Asia/Shanghai",
        "color_scheme": "light",
        "device_scale_factor": 1,
        "is_mobile": False,
        "has_touch": False,
        "extra_http_headers": {
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Sec-CH-UA-Platform": '"Windows"',
        },
    }

    if storage_state_path:
        context_options["storage_state"] = storage_state_path

    context = browser.new_context(**context_options)
    context.add_init_script(ANTI_DETECTION_SCRIPT)
    print(f"当前使用UA: {user_agent}")
    return context


def test_cookie_login():
    """测试并更新登录状态"""
    print("=" * 50)
    print("闲鱼登录状态测试（storage_state）")
    print("=" * 50)
    print(f"当前工作目录: {Path.cwd()}")
    print(f"状态文件路径: {get_state_file_path()}")

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=config.HEADLESS,
            args=["--disable-blink-features=AutomationControlled"],
        )

        # 若本地已有状态文件，优先复用
        state_path = str(get_state_file_path()) if has_valid_state_file() else None
        context = create_context(browser, state_path)
        page = context.new_page()

        print("访问闲鱼首页...")
        page.goto("https://www.goofish.com/", wait_until="networkidle", timeout=30000)

        try:
            if check_login_status(page):
                print("\n" + "*" * 50)
                print("状态: 已登录")
                print("*" * 50)
                print("\n请在浏览器中手动确认‘保持登录’等弹窗（如有）。")
                confirm = input("确认处理完成并保存状态？输入 y 保存，其它键取消: ").strip().lower()
                if confirm == "y":
                    save_storage_state(context)
                else:
                    print("已取消保存状态")
            else:
                print("\n" + "!" * 50)
                print("状态: 未登录或状态失效")
                print("!" * 50)
                print("\n请在打开的浏览器窗口中手动登录，并手动处理‘保持登录’弹窗（如有）...")
                confirm = input("完成后输入 y 保存状态，其它键取消: ").strip().lower()
                if confirm == "y":
                    save_storage_state(context)
                else:
                    print("已取消保存状态")
        except Exception as e:
            print(f"检查登录状态时出错: {e}")
            print("\n请在浏览器窗口中手动登录，并手动处理‘保持登录’弹窗（如有）...")
            confirm = input("完成后输入 y 保存状态，其它键取消: ").strip().lower()
            if confirm == "y":
                save_storage_state(context)
            else:
                print("已取消保存状态")

        browser.close()
        print("\n测试完成")


def manual_login_and_save():
    """手动登录并保存完整状态"""
    print("=" * 50)
    print("手动登录模式 - 保存完整状态（storage_state）")
    print("=" * 50)
    print(f"当前工作目录: {Path.cwd()}")
    print(f"状态文件路径: {get_state_file_path()}")

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=False,
            args=["--disable-blink-features=AutomationControlled"],
        )

        context = create_context(browser)
        page = context.new_page()

        print("正在打开闲鱼首页...")
        page.goto("https://www.goofish.com/", wait_until="networkidle", timeout=30000)

        print("\n请在浏览器窗口中完成登录操作")
        print("并手动处理‘保持登录’弹窗（如有）")
        confirm = input("完成后输入 y 保存状态，其它键取消: ").strip().lower()

        if confirm == "y":
            save_storage_state(context)
        else:
            print("已取消保存状态")

        browser.close()
        print("状态保存完成，脚本已退出")


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1 and sys.argv[1] == "--manual":
        manual_login_and_save()
    else:
        test_cookie_login()
