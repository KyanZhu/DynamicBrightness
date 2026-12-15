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
        self.monitor_index = int(index)
        print(f"Monitor set to index: {self.monitor_index}")

    def start(self):
        if not self.running:
            self.running = True
            self._stop_event.clear()
            self._last_active_window_id = self.backend.get_active_window_id()
            self._low_power_poll_count = 0
            self.thread = threading.Thread(target=self._run_loop, daemon=True)
            self.thread.start()

    def stop(self):
        self.running = False
        self._stop_event.set()
        if self.thread:
            self.thread.join(timeout=1.0) # 添加超时，防止无限阻塞

    def update_settings(self, min_b=None, max_b=None, sensitivity=None, interval=None, threshold=None):
        """
        更新设置
        """
        with self._lock:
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
            self.preference_learning_enabled = bool(enabled)
            if not self.preference_learning_enabled:
                self.learned_preference_offset = 0
                self.learned_preference_confidence = 0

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

        if base_target == 0 or not self.preference_learning_enabled or not self.preference_learner:
            self.learned_preference_offset = 0
            self.learned_preference_confidence = 0
            self.preference_sample_count = (
                self.preference_learner.sample_count() if self.preference_learner else 0
            )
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

    def record_preference_sample(self, preferred_brightness, timestamp=None, base_target=None, sample_type="preference"):
        if not self.preference_learning_enabled or not self.preference_learner:
            return

        timestamp = timestamp or datetime.now()
        base_target = self.get_base_target_brightness() if base_target is None else base_target
        self.preference_learner.record_sample(
            timestamp,
            self.current_screen_val,
            base_target,
            preferred_brightness,
            self.monitor_index,
            sample_type,
        )
        self.preference_learner.save()
        self.preference_sample_count = self.preference_learner.sample_count()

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
                if self.monitor_index >= len(sct.monitors):
                    self.monitor_index = 1 # 重置为 1

                monitor = sct.monitors[self.monitor_index] 
                # 抓取图像
                sct_img = sct.grab(monitor)

                # 基于 BGRA 原始缓冲区做稀疏采样，避免引入 numpy。
                pixels = memoryview(sct_img.bgra)
                width = sct_img.width
                height = sct_img.height
                step = 10
                return compute_weighted_bgra_brightness(pixels, width, height, step)
        except Exception as e:
            print(f"Screenshot error: {e}")
            return 128 # 出错时返回中间值

    def _get_system_brightness(self):
        return self.backend.get_brightness()

    def _set_system_brightness(self, val):
        self.backend.set_brightness(val)

    def _wait_for_next_cycle(self, deadline):
        if self.low_power_mode:
            remaining = max(0, deadline - time.time())
            if self._stop_event.wait(remaining):
                return "stop"
            return "tick"

        while self.running:
            remaining = deadline - time.time()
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

    def _run_loop(self):
        refresh_reason = "initial"

        while self.running:
            if refresh_reason is not None:
                loop_start = time.time()

                # 1. 获取屏幕亮度 (0-255)
                screen_val = self._get_screen_avg_brightness()
                self.current_screen_val = screen_val

                # 2. 计算目标系统亮度
                # 逻辑：屏幕越亮 (255), 系统亮度越低 (min_sys_brightness)
                # 屏幕越暗 (0), 系统亮度越高 (max_sys_brightness)
                target = self._compute_target_brightness(datetime.now(), screen_val)
                self.target_brightness = target

                # 3. 获取当前实际亮度
                current_sys = self._get_system_brightness()
                # Actual brightness is the last readback, not the command.
                self.actual_brightness = current_sys

                # 4. 调整逻辑
                new_val = compute_next_brightness(
                    current_sys,
                    target,
                    self.threshold,
                    self.sensitivity,
                )
                if new_val != current_sys:
                    self._set_system_brightness(new_val)

                # 5. 回调通知 UI
                if self.on_status_change:
                    try:
                        self.on_status_change(self.current_screen_val, self.target_brightness, self.actual_brightness)
                    except Exception as e:
                        print(f"Callback error: {e}")
            else:
                loop_start = time.time()

            # 6. 等待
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
        print(f"Screen: {s:.1f}, Target: {t:.1f}, Actual: {a:.1f}")
        
    bm = BrightnessManager(on_status_change=report)
    bm.start()
    print("Brightness Manager started. Press Ctrl+C to stop.")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        bm.stop()
        print("Stopped.")
