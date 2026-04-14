import os
import random
from datetime import datetime
from typing import Optional, Tuple, Any


def _log(logger, level: str, message: str) -> None:
    if logger is None:
        return
    log_fn = getattr(logger, level, None)
    if callable(log_fn):
        log_fn(message)


def _find_slider_in_any_frame(page) -> Tuple[Optional[Any], Optional[Any], Optional[Any]]:
    """在主页面及所有iframe中查找滑块按钮和轨道。"""
    handle_selectors = [
        "xpath=//*[@id='nc_1_n1z']",
        "#nc_1_n1z",
        # 你补充的滑块定位，作为兜底
        "xpath=//*[@id='nc_1__scale_text']/span",
        "#nc_1__scale_text > span",
        "[id*='nc_'][id*='_n1z']",
        ".nc_wrapper .btn_slide",
    ]
    track_selectors = [
        "xpath=//*[@id='nc_1__scale_text']",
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


def _wait_for_slider(page, timeout_ms: int = 1500, poll_ms: int = 250):
    """轮询等待滑块出现。"""
    elapsed = 0
    while elapsed < timeout_ms:
        frame, handle, track = _find_slider_in_any_frame(page)
        if handle:
            return frame, handle, track
        page.wait_for_timeout(poll_ms)
        elapsed += poll_ms
    return None, None, None


def _save_slider_debug_artifacts(page, frame, logger=None, save_dir: str = "slider_debug") -> None:
    """失败时保存截图和DOM快照，便于定位问题。"""
    try:
        os.makedirs(save_dir, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")

        # 整页截图
        page_shot = os.path.join(save_dir, f"slider_fail_page_{ts}.png")
        page.screenshot(path=page_shot, full_page=True)
        _log(logger, "warning", f"已保存失败整页截图: {os.path.abspath(page_shot)}")

        # 当前frame的HTML快照
        frame_html_path = os.path.join(save_dir, f"slider_fail_frame_{ts}.html")
        frame_html = frame.content()
        with open(frame_html_path, "w", encoding="utf-8") as f:
            f.write(frame_html)
        _log(logger, "warning", f"已保存失败Frame DOM: {os.path.abspath(frame_html_path)}")

        # 主页面HTML快照
        page_html_path = os.path.join(save_dir, f"slider_fail_page_{ts}.html")
        page_html = page.content()
        with open(page_html_path, "w", encoding="utf-8") as f:
            f.write(page_html)
        _log(logger, "warning", f"已保存失败Page DOM: {os.path.abspath(page_html_path)}")

    except Exception as e:
        _log(logger, "warning", f"保存滑块调试快照失败: {e}")


def _is_captcha_still_present(page, frame=None) -> bool:
    """判断验证码页面/滑块是否仍在。"""
    selectors = [
        "#nc_1_n1z",
        "#nc_1__scale_text",
        "#baxia-punish",
        "text=请按住滑块",
        "text=验证码拦截",
    ]

    check_targets = [frame] if frame is not None else []
    check_targets.extend([page.main_frame])

    for target in check_targets:
        if target is None:
            continue
        for selector in selectors:
            try:
                if target.locator(selector).first.is_visible(timeout=180):
                    return True
            except Exception:
                continue

    return False


def _detect_slider_result(page, frame) -> str:
    """检测滑块结果：success / failed / unknown。"""
    failed_keywords = ["验证失败", "点击框体重试", "error:", "errloading", "nc_1_refresh1", "nc_1_refresh2"]
    success_keywords = ["验证通过", "通过验证", "验证成功"]

    html_text = ""
    try:
        html_text = (frame.content() or "")
    except Exception:
        html_text = ""

    for kw in failed_keywords:
        if kw in html_text:
            return "failed"

    for kw in success_keywords:
        if kw in html_text:
            return "success"

    # DOM关键词兜底
    for selector in ["#nc_1_refresh1", "#nc_1_refresh2", "text=验证失败", "text=点击框体重试"]:
        try:
            if frame.locator(selector).first.is_visible(timeout=180):
                return "failed"
        except Exception:
            continue

    # 验证页还在，通常不是成功
    if _is_captcha_still_present(page, frame):
        return "unknown"

    return "success"


def _drag_once(page, handle, track, mode: int) -> None:
    """执行一次拖动。mode 用于切换不同轨迹参数。"""
    handle_box = handle.bounding_box()
    if not handle_box:
        raise RuntimeError("未获取到滑块按钮坐标")

    track_box = track.bounding_box() if track else None

    start_x = handle_box["x"] + handle_box["width"] * 0.5
    start_y = handle_box["y"] + handle_box["height"] * 0.5

    if track_box:
        # 终点尽量贴近右侧：过于保守会导致“差一点到不了最右边”
        # 第一次稍保守；后续（mode>1）更激进一些
        if mode <= 1:
            pad_factor = random.uniform(0.12, 0.20)
        else:
            pad_factor = random.uniform(0.05, 0.12)
        end_x = track_box["x"] + track_box["width"] - (handle_box["width"] * pad_factor)
    else:
        end_x = start_x + random.uniform(270, 330)

    drag_distance = max(220, end_x - start_x)

    # 不同模式使用不同参数，降低单一轨迹被拒绝概率
    if mode % 3 == 1:
        steps = random.randint(32, 45)
        overshoot = random.uniform(1.0, 4.0)
        delay_min, delay_max = 9, 18
    elif mode % 3 == 2:
        steps = random.randint(26, 36)
        overshoot = random.uniform(4.0, 9.0)
        delay_min, delay_max = 12, 24
    else:
        steps = random.randint(36, 52)
        overshoot = random.uniform(0.0, 2.5)
        delay_min, delay_max = 7, 16

    try:
        handle.click(timeout=1200)
    except Exception:
        pass

    page.wait_for_timeout(random.randint(60, 160))
    page.mouse.move(start_x, start_y)
    page.mouse.down()

    for i in range(1, steps + 1):
        progress = i / steps
        ease = 1 - (1 - progress) ** random.uniform(1.6, 2.2)
        jitter_x = random.uniform(-0.8, 0.9)
        jitter_y = random.uniform(-0.55, 0.55)
        current_x = start_x + (drag_distance + overshoot) * ease + jitter_x
        current_y = start_y + jitter_y
        page.mouse.move(current_x, current_y, steps=1)
        page.wait_for_timeout(random.randint(delay_min, delay_max))

    # 末端微调回拉 + 轻推
    final_x = start_x + drag_distance
    page.mouse.move(
        final_x - random.uniform(0.3, 2.2),
        start_y + random.uniform(-0.45, 0.45),
        steps=2,
    )
    page.wait_for_timeout(random.randint(60, 120))

    # 轻推 1~3px，解决“差一点”的情况（失败后 mode 会更激进）
    try:
        page.mouse.move(
            final_x + random.uniform(1.0, 3.0),
            start_y + random.uniform(-0.25, 0.25),
            steps=1,
        )
        page.wait_for_timeout(random.randint(35, 85))
    except Exception:
        pass

    page.wait_for_timeout(random.randint(60, 170))
    page.mouse.up()


def _try_solve_slider_verification(
    page,
    logger=None,
    max_attempts: int = 4,
    detect_timeout_ms: int = 1500,
    poll_ms: int = 250,
    debug_on_fail: bool = False,
    debug_dir: str = "slider_debug",
) -> str:
    """尝试自动拖动滑块验证。返回 solved / failed / not_found。"""
    frame, handle, track = _wait_for_slider(page, timeout_ms=detect_timeout_ms, poll_ms=poll_ms)
    if not handle:
        _log(logger, "debug", "未检测到滑块验证")
        return "not_found"

    _log(logger, "info", "检测到滑块验证，准备自动拖动")

    for attempt in range(1, max_attempts + 1):
        try:
            frame, handle, track = _find_slider_in_any_frame(page)
            if not handle:
                _log(logger, "info", "滑块已消失，判定已通过或无需处理")
                return "solved"

            _log(logger, "info", f"开始第 {attempt}/{max_attempts} 次拖动滑块")
            page.wait_for_timeout(random.randint(350, 900))

            _drag_once(page, handle, track, mode=attempt)
            page.wait_for_timeout(1600)

            # 结果判定：优先看失败文本，再看验证码是否仍在
            result = _detect_slider_result(page, frame)
            if result == "failed":
                _log(logger, "warning", "检测到滑块验证失败提示，准备重试")
                if debug_on_fail:
                    _save_slider_debug_artifacts(page, frame, logger=logger, save_dir=debug_dir)
                # 尝试点一下框体触发重试
                try:
                    (track or handle).click(timeout=800)
                except Exception:
                    pass
                page.wait_for_timeout(random.randint(500, 900))
                continue

            _, check_handle, _ = _find_slider_in_any_frame(page)
            captcha_still_present = _is_captcha_still_present(page, frame)
            if not check_handle and not captcha_still_present and result == "success":
                _log(logger, "info", "滑块验证通过")
                return "solved"

            _log(logger, "warning", "本次拖动后验证码仍存在或结果不明确，准备重试")
        except Exception as e:
            _log(logger, "warning", f"滑块处理异常: {e}")
            page.wait_for_timeout(800)

    _log(logger, "warning", "自动拖动未确认通过，请手动完成滑块验证")
    if debug_on_fail:
        try:
            frame, _, _ = _find_slider_in_any_frame(page)
            _save_slider_debug_artifacts(page, frame or page.main_frame, logger=logger, save_dir=debug_dir)
        except Exception:
            pass
    return "failed"


def handle_slider_if_present(
    page,
    logger=None,
    max_attempts: int = 4,
    detect_timeout_ms: int = 1500,
    poll_ms: int = 250,
    debug_on_fail: bool = False,
    debug_dir: str = "slider_debug",
) -> str:
    """公共入口：检测并处理滑块验证。返回 solved / failed / not_found。"""
    try:
        return _try_solve_slider_verification(
            page,
            logger=logger,
            max_attempts=max_attempts,
            detect_timeout_ms=detect_timeout_ms,
            poll_ms=poll_ms,
            debug_on_fail=debug_on_fail,
            debug_dir=debug_dir,
        )
    except Exception as e:
        _log(logger, "warning", f"滑块处理流程异常: {e}")
        return "failed"
