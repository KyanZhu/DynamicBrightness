import ctypes

import screen_brightness_control as sbc

from backends.base import BrightnessBackend


class WindowsBrightnessBackend(BrightnessBackend):
    def __init__(self):
        self._user32 = getattr(ctypes, "windll", None)
        self._user32 = self._user32.user32 if self._user32 else None

    def get_brightness(self):
        try:
            brightness = sbc.get_brightness()
            if isinstance(brightness, list) and brightness:
                return brightness[0]
            if isinstance(brightness, (int, float)):
                return brightness
        except Exception:
            pass
        return 50

    def set_brightness(self, value):
        try:
            sbc.set_brightness(max(0, min(100, int(value))))
        except Exception as exc:
            print(f"Set brightness error: {exc}")

    def get_active_window_id(self):
        if not self._user32:
            return None

        try:
            handle = self._user32.GetForegroundWindow()
            return int(handle) if handle else None
        except Exception:
            return None
