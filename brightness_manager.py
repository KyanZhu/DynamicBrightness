import logging
import time
import threading
import mss
from datetime import datetime

from backends.windows import WindowsBrightnessBackend
from core.brightness_logic import clamp, compute_next_brightness, compute_target_brightness


def compute_weighted_bgra_brightness(pixels, width, height, step=10):
    stride = 4
    center_x = (width - 1) / 2.0
    center_y = (height - 1) / 2.0
    max_distance = (center_x ** 2 + center_y ** 2) ** 0.5 or 1.0

    total_brightness = 0.0
    total_weight = 0.0

    for y in range(0, height, step):
        row_start = y * width * stride
        for x in range(0, width, step):
            offset = row_start + x * stride
            b = pixels[offset]
            g = pixels[offset + 1]
            r = pixels[offset + 2]
            brightness = 0.299 * r + 0.587 * g + 0.114 * b
            distance = ((x - center_x) ** 2 + (y - center_y) ** 2) ** 0.5
            center_weight = 1.0 - min(distance / max_distance, 1.0)
            weight = 1.0 + center_weight * 1.5
            total_brightness += brightness * weight
            total_weight += weight

    if total_weight == 0:
        return 128
    return total_brightness / total_weight


class BrightnessManager:
    def __init__(self, on_status_change=None, backend=None, preference_learner=None):
        """
        初始化亮度管理器
        :param on_status_change: 回调函数，用于通知 UI 更新状态 (screen_val, target_brightness, actual_brightness)
        """
        self.running = False
        self._stop_event = threading.Event()
        self.thread = None
        self._lock = threading.Lock()
        self._last_frame = None
        self._manual_until = 0
        self._revision = 0
        self._last_zero_write = None
        self.backend = backend or WindowsBrightnessBackend()
        self.preference_learner = preference_learner
        
        # 配置参数
        self.min_sys_brightness = 10   # 系统亮度下限 (0-100)
        self.max_sys_brightness = 100  # 系统亮度上限 (0-100)
        self.sensitivity = 0.5     # 灵敏度 (0.1 - 2.0)，影响平滑程度，越小越平滑
        self.update_interval = 0.7 # 检测间隔 (秒)
        self.threshold = 5         # 变化阈值，小于此变化不调整
        self.low_power_mode = False
        self.low_power_force_refresh_every = 3
        self.force_refresh_on_app_switch = True
        self.app_switch_check_interval = 0.15
        
        # 状态
        self.current_screen_val = 0
        self.target_brightness = 0
        self.actual_brightness = 0
        self.preference_learning_enabled = False
        self.learned_preference_offset = 0
        self.learned_preference_confidence = 0
        self.preference_sample_count = 0
        self.monitor_index = 1 # 默认主屏幕
        self.on_status_change = on_status_change
        self._last_active_window_id = self.backend.get_active_window_id()
        self._low_power_poll_count = 0

    def get_monitors(self):
        """
        获取可用显示器列表
        返回: [{"id": 1, "name": "Monitor 1 (1920x1080)"}, ...]
        """
        monitors_info = []
        try:
            with mss.mss() as sct:
                # sct.monitors[0] 是所有显示器的组合，我们只关心具体的物理显示器 (index >= 1)
                for i, m in enumerate(sct.monitors):
                    if i == 0: continue
                    name = f"Monitor {i} ({m['width']}x{m['height']})"
                    monitors_info.append({"id": i, "name": name})
        except Exception as e:
            print(f"Error listing monitors: {e}")
            # Fallback
            monitors_info.append({"id": 1, "name": "Default Monitor"})
        return monitors_info

    def set_monitor(self, index):
        """
        设置要监控的显示器索引
        """
        with self._lock:
            self.monitor_index = int(index)
            self._last_frame = None
            self._manual_until = 0
            self._revision += 1

    def start(self):
        if self.thread and self.thread.is_alive():
            return self.running
        if not self.running:
            self.running = True
            self._stop_event = threading.Event()
            self._last_active_window_id = self.backend.get_active_window_id()
            self._low_power_poll_count = 0
            self.thread = threading.Thread(target=self._run_loop, daemon=True)
            self.thread.start()
        return True

    def stop(self):
        self.running = False
        self._stop_event.set()
        self._last_frame = None
        if self.thread:
            self.thread.join(timeout=1.0) # 添加超时，防止无限阻塞

    def update_settings(self, min_b=None, max_b=None, sensitivity=None, interval=None, threshold=None):
        """
        更新设置
        """
        with self._lock:
            if ((min_b is not None and int(min_b) != self.min_sys_brightness)
                    or (max_b is not None and int(max_b) != self.max_sys_brightness)):
                if self.running:
                    self._manual_until = time.monotonic() + 20
            self._revision += 1
            if min_b is not None: self.min_sys_brightness = int(min_b)
            if max_b is not None: self.max_sys_brightness = int(max_b)
            if sensitivity is not None: self.sensitivity = float(sensitivity)
            if interval is not None: self.update_interval = max(0.2, float(interval))
            if threshold is not None: self.threshold = int(threshold)

    def set_low_power_mode(self, enabled):
        with self._lock:
            self.low_power_mode = bool(enabled)
            self._low_power_poll_count = 0

    def set_preference_learning_enabled(self, enabled):
        with self._lock:
            self._revision += 1
            self.preference_learning_enabled = bool(enabled)
            if not self.preference_learning_enabled:
                self.learned_preference_offset = 0
                self.learned_preference_confidence = 0

    @property
    def manual_override(self):
        return time.monotonic() < self._manual_until

    def learning_context(self):
        with self._lock:
            if not self.running or not self._last_frame:
                return None
            screen, monitor, sampled = self._last_frame
            if monitor != self.monitor_index or time.monotonic() - sampled > max(2, 2 * self.update_interval):
                return None
            return screen, monitor

    def get_base_target_brightness(self, screen_val=None):
        screen_val = self.current_screen_val if screen_val is None else screen_val
        return compute_target_brightness(
            screen_val,
            self.min_sys_brightness,
            self.max_sys_brightness,
        )

    def _compute_target_brightness(self, timestamp, screen_val):
        base_target = self.get_base_target_brightness(screen_val)
        # A white frame may measure just below 255. Respect the user's zero
        # endpoint at the integer precision supported by the Windows backend.
        if self.min_sys_brightness == 0 and base_target < 0.5:
            base_target = 0

        if base_target == 0 or self.manual_override or not self.preference_learning_enabled or not self.preference_learner:
            self.learned_preference_offset = 0
            self.learned_preference_confidence = 0
            self.preference_sample_count = 0
            return base_target

        adjustment = self.preference_learner.get_adjustment(
            timestamp,
            screen_val,
            base_target,
            self.monitor_index,
        )
        # Both slider positions are limits, even for an inverted legacy profile.
        lower, upper = sorted((self.min_sys_brightness, self.max_sys_brightness))
        target = clamp(adjustment.target_brightness, lower, upper)
        self.learned_preference_offset = clamp(adjustment.offset, lower - base_target, upper - base_target)
        self.learned_preference_confidence = adjustment.confidence
        self.preference_sample_count = adjustment.sample_count
        return target

    def record_preference_sample(self, preferred_brightness, timestamp=None, base_target=None, sample_type="preference",
                                 screen_val=None, monitor_index=None):
        if not self.preference_learning_enabled or not self.preference_learner:
            return

        timestamp = timestamp or datetime.now()
        base_target = self.get_base_target_brightness() if base_target is None else base_target
        self.preference_learner.record_sample(
            timestamp,
            self.current_screen_val if screen_val is None else screen_val,
            base_target,
            preferred_brightness,
            self.monitor_index if monitor_index is None else monitor_index,
            sample_type,
        )
        self.preference_learner.save()

    def _should_refresh_in_low_power_mode(self):
        active_window_id = self.backend.get_active_window_id()

        if active_window_id is not None:
            if self._last_active_window_id is None:
                self._last_active_window_id = active_window_id
            elif active_window_id != self._last_active_window_id:
                self._last_active_window_id = active_window_id
                self._low_power_poll_count = 0
                return "app_switch"

        self._low_power_poll_count += 1
        if self._low_power_poll_count >= self.low_power_force_refresh_every:
            self._low_power_poll_count = 0
            return "forced_poll"

        return None

    def _get_screen_avg_brightness(self):
        try:
            with mss.mss() as sct:
                # 检查 monitor_index 是否有效
                if not 1 <= self.monitor_index < len(sct.monitors):
                    return None

                monitor = sct.monitors[self.monitor_index]
                if not self.backend.select_monitor(monitor):
                    return None
                # 抓取图像
                sct_img = sct.grab(monitor)

                # 基于 BGRA 原始缓冲区做稀疏采样，避免引入 numpy。
                pixels = memoryview(sct_img.bgra)
                width = sct_img.width
                height = sct_img.height
                step = 10
                return compute_weighted_bgra_brightness(pixels, width, height, step)
        except Exception:
            logging.exception("Screen sampling failed")
            return None

    def _get_system_brightness(self):
        return self.backend.get_brightness()

    def _set_system_brightness(self, val):
        self.backend.set_brightness(val)

    def _wait_for_next_cycle(self, deadline):
        if self.low_power_mode:
            remaining = max(0, deadline - time.monotonic())
            if self._stop_event.wait(remaining):
                return "stop"
            return "tick"

        while self.running:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return "timeout"

            wait_slice = min(remaining, self.app_switch_check_interval)
            if self._stop_event.wait(wait_slice):
                return "stop"

            if not self.force_refresh_on_app_switch:
                continue

            active_window_id = self.backend.get_active_window_id()
            if active_window_id is None:
                continue

            if self._last_active_window_id is None:
                self._last_active_window_id = active_window_id
                continue

            if active_window_id != self._last_active_window_id:
                self._last_active_window_id = active_window_id
                return "app_switch"

        return "stop"

    def _refresh(self):
        with self._lock:
            revision = self._revision
            monitor = self.monitor_index
        screen = self._get_screen_avg_brightness()
        if self._stop_event.is_set():
            return
        if screen is None:
            self._last_frame = None
            if self.on_status_change:
                self.on_status_change(None, None, None)
            return
        sampled = time.monotonic()
        current = self._get_system_brightness()
        with self._lock:
            if revision != self._revision or self._stop_event.is_set():
                return
            self.current_screen_val = screen
            self.actual_brightness = current
            self._last_frame = (screen, monitor, sampled) if current is not None else None
            target = self._compute_target_brightness(datetime.now(), screen)
            self.target_brightness = target
            next_value = (compute_next_brightness(current, target, self.threshold, self.sensitivity)
                          if current is not None else None)
        if current == 0 or target != 0:
            self._last_zero_write = None
        if next_value != current and not self._stop_event.is_set():
            # A device may clamp zero to a nonzero hardware minimum.
            last = self._last_zero_write
            if next_value != 0 or not last or last[0] != monitor or time.monotonic() - last[1] >= 10:
                self._set_system_brightness(next_value)
                if next_value == 0:
                    self._last_zero_write = (monitor, time.monotonic())
        if self.on_status_change and not self._stop_event.is_set():
            self.on_status_change(screen, target, current)

    def _run_loop(self):
        refresh_reason = "initial"
        while self.running:
            loop_start = time.monotonic()
            if refresh_reason is not None:
                try:
                    self._refresh()
                except Exception:
                    self._last_frame = None
                    logging.exception("Brightness update failed")

            wait_result = self._wait_for_next_cycle(loop_start + self.update_interval)
            if wait_result == "stop":
                break

            if self.low_power_mode:
                refresh_reason = self._should_refresh_in_low_power_mode()
            else:
                refresh_reason = wait_result

if __name__ == "__main__":
    # 简单测试
    def report(s, t, a):
        print(f"Screen: {s}, Target: {t}, Actual: {a}")
        
    bm = BrightnessManager(on_status_change=report)
    bm.start()
    print("Brightness Manager started. Press Ctrl+C to stop.")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        bm.stop()
        print("Stopped.")
