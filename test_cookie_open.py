"""
测试脚本：使用 storage_state 打开闲鱼网页并验证登录状态
"""
import random
from pathlib import Path
from playwright.sync_api import sync_playwright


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


def check_login_status(page) -> bool:
    """检查当前是否登录（启发式）"""
    page.wait_for_timeout(3000)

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


def find_slider_in_any_frame(page):
    """在主页面及所有 iframe 中查找滑块元素（优先找可拖拽按钮）。"""
    handle_selectors = [
        "xpath=//*[@id='nc_1_n1z']",          # 阿里系常见滑块按钮 id
        "#nc_1_n1z",
        "[id*='nc_'][id*='_n1z']",
        ".nc_wrapper .btn_slide",
    ]

    track_selectors = [
        "#nc_1__scale_text",
        "[id*='nc_'][id*='__scale_text']",
        ".nc_scale",
    ]

    for frame in page.frames:
        handle = None
        track = None

        for selector in handle_selectors:
            loc = frame.locator(selector).first
            try:
                if loc.is_visible(timeout=200):
                    handle = loc
                    break
            except Exception:
                continue

        for selector in track_selectors:
            loc = frame.locator(selector).first
            try:
                if loc.is_visible(timeout=200):
                    track = loc
                    break
            except Exception:
                continue

        if handle:
            return frame, handle, track

    return None, None, None


def wait_for_slider(page, timeout_ms: int = 12000, poll_ms: int = 400):
    """轮询等待滑块出现（验证码可能延迟或在 iframe 内）。"""
    elapsed = 0
    while elapsed < timeout_ms:
        frame, handle, track = find_slider_in_any_frame(page)
        if handle:
            return frame, handle, track
        page.wait_for_timeout(poll_ms)
        elapsed += poll_ms
    return None, None, None


def try_solve_slider_verification(page, max_attempts: int = 3) -> bool:
    """尝试自动拖动滑块验证（支持主页面/iframe）。"""
    frame, handle, track = wait_for_slider(page, timeout_ms=12000, poll_ms=400)
    if not handle:
        print("未检测到滑块验证。")
        return False

    print("检测到滑块验证，准备自动拖动。")

    for attempt in range(1, max_attempts + 1):
        try:
            # 每轮重找一次，避免元素句柄失效
            frame, handle, track = find_slider_in_any_frame(page)
            if not handle:
                print("滑块已消失，判定为通过或无需处理。")
                return True

            print(f"开始第 {attempt}/{max_attempts} 次拖动...")
            page.wait_for_timeout(random.randint(450, 1000))

            handle_box = handle.bounding_box()
            if not handle_box:
                print("未获取到滑块按钮位置，稍后重试。")
                page.wait_for_timeout(1000)
                continue

            track_box = track.bounding_box() if track else None

            start_x = handle_box["x"] + handle_box["width"] * 0.5
            start_y = handle_box["y"] + handle_box["height"] * 0.5

            if track_box:
                end_x = track_box["x"] + track_box["width"] - (handle_box["width"] * 0.55)
            else:
                end_x = start_x + 300

            drag_distance = max(220, end_x - start_x)
            overshoot = random.uniform(3, 8)

            # 先点中滑块按钮，确保触发 drag
            handle.click(timeout=1500)
            page.wait_for_timeout(random.randint(60, 140))

            page.mouse.move(start_x, start_y)
            page.mouse.down()

            # 主拖动阶段
            steps = random.randint(28, 40)
            for i in range(1, steps + 1):
                progress = i / steps
                ease = 1 - (1 - progress) ** 2
                jitter_x = random.uniform(-0.6, 0.8)
                jitter_y = random.uniform(-0.5, 0.5)
                current_x = start_x + (drag_distance + overshoot) * ease + jitter_x
                current_y = start_y + jitter_y
                page.mouse.move(current_x, current_y, steps=1)
                page.wait_for_timeout(random.randint(10, 22))

            # 回拉一点，模拟人工微调
            page.mouse.move(start_x + drag_distance - random.uniform(0.5, 2.0), start_y + random.uniform(-0.4, 0.4), steps=2)
            page.wait_for_timeout(random.randint(80, 160))
            page.mouse.up()

            page.wait_for_timeout(2200)

            # 重新检测
            _, check_handle, _ = find_slider_in_any_frame(page)
            if not check_handle:
                print("滑块验证通过。")
                return True

            print("本次拖动后滑块仍存在，准备重试。")
        except Exception as e:
            print(f"滑块处理异常: {e}")
            page.wait_for_timeout(1000)

    print("自动拖动未确认通过，请手动完成滑块验证。")
    return False


def create_context(browser, storage_state_path: str):
    """创建统一配置的浏览器上下文（附带轻量反检测参数）"""
    user_agent = random.choice(USER_AGENT_POOL)
    context = browser.new_context(
        viewport={"width": 1920, "height": 1080},
        user_agent=user_agent,
        locale="zh-CN",
        timezone_id="Asia/Shanghai",
        color_scheme="light",
        device_scale_factor=1,
        is_mobile=False,
        has_touch=False,
        extra_http_headers={
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Sec-CH-UA-Platform": '"Windows"',
        },
        storage_state=storage_state_path,
    )
    context.add_init_script(ANTI_DETECTION_SCRIPT)
    print(f"当前使用UA: {user_agent}")
    return context


def main():
    print("=" * 50)
    print("闲鱼登录状态打开测试（storage_state）")
    print("=" * 50)
    print(f"当前工作目录: {Path.cwd()}")
    print(f"状态文件路径: {get_state_file_path()}")

    if not has_valid_state_file():
        print("\n未找到可用状态文件，请先运行 test_cookie_login.py 生成状态。")
        return

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=False,
            args=['--disable-blink-features=AutomationControlled']
        )

        context = create_context(browser, str(get_state_file_path()))
        page = context.new_page()

        print("访问闲鱼首页...")
        page.goto("https://www.goofish.com/item?spm=a21ybx.home.feedsCnxh.4.4c053da667X0rk&id=892742746628&categoryId=201449620", wait_until='domcontentloaded', timeout=30000)

        # 验证码可能延迟出现，直接执行检测与处理（内部会轮询主页面和 iframe）
        try_solve_slider_verification(page)

        is_logged_in = check_login_status(page)
        if is_logged_in:
            print("\n状态判断: 已登录")
        else:
            print("\n状态判断: 未登录或状态已失效")

        print("\n按回车键关闭浏览器...")
        input()

        browser.close()
        print("测试完成")


if __name__ == "__main__":
    main()
