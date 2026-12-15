import ctypes
import logging
import re

import screen_brightness_control as sbc
try:
    import win32api
except ImportError:
    win32api = None

from backends.base import BrightnessBackend


class WindowsBrightnessBackend(BrightnessBackend):
    def __init__(self):
        self._display = None
        self._user32 = getattr(ctypes, "windll", None)
        self._user32 = self._user32.user32 if self._user32 else None

    def select_monitor(self, region):
        """Map MSS desktop coordinates to a unique SBC display, never broadcast."""
        self._display = None
        if win32api is None:
            return False
        left, top = region["left"], region["top"]
        bounds = (left, top, left + region["width"], top + region["height"])
        monitors = [win32api.GetMonitorInfo(handle) for handle, _, _ in win32api.EnumDisplayMonitors()]
        displays = sbc.list_monitors_info(allow_duplicates=True)
        matches = [m for m in monitors if m["Monitor"] == bounds]
        if len(matches) != 1:
            return False
        if len(monitors) == len(displays) == 1:
            self._display = 0
            return True

        device = win32api.EnumDisplayDevices(matches[0]["Device"], 0, 1)
        identifier = device.DeviceID.split("#")
        uid = re.search(r"UID(\d+)", identifier[2]) if len(identifier) > 2 else None
        if not uid:
            return False
        candidates = [i for i, d in enumerate(displays) if d.get("uid") == uid.group(1)]
        if len(candidates) != 1:
            return False
        self._display = uid.group(1)
        return True

    def get_brightness(self):
        if self._display is None:
            return None
        try:
            brightness = sbc.get_brightness(display=self._display)
            if isinstance(brightness, list):
                brightness = brightness[0] if len(brightness) == 1 else None
            if isinstance(brightness, (int, float)) and 0 <= brightness <= 100:
                return brightness
        except Exception:
            logging.exception("Cannot read display brightness")
        return None

    def set_brightness(self, value):
        if self._display is None:
            return
        try:
            sbc.set_brightness(max(0, min(100, int(value))), display=self._display)
        except Exception:
            logging.exception("Cannot set display brightness")

    def get_active_window_id(self):
        if not self._user32:
            return None

        try:
            handle = self._user32.GetForegroundWindow()
            return int(handle) if handle else None
        except Exception:
            return None
