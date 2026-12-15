import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from backends.windows import WindowsBrightnessBackend
from brightness_manager import BrightnessManager


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.backend = Mock()
        self.status = Mock()
        self.manager = BrightnessManager(backend=self.backend, on_status_change=self.status)
        self.manager._get_screen_avg_brightness = Mock(return_value=255)
        self.manager.update_settings(min_b=0)
        self.manager.running = True

    def test_bad_frame_or_failed_read_cannot_write_or_train(self):
        self.manager._get_screen_avg_brightness.return_value = None
        self.manager._refresh()
        self.backend.get_brightness.assert_not_called()
        self.status.assert_called_once_with(None, None, None)
        self.manager._get_screen_avg_brightness.return_value = 120
        self.backend.get_brightness.return_value = None
        self.manager._refresh()
        self.backend.set_brightness.assert_not_called()
        self.assertIsNone(self.manager.learning_context())

    def test_do_not_write_after_stop_or_change_during_slow_hardware_read(self):
        for action in (lambda: self.manager.set_monitor(2), self.manager.stop):
            self.backend.get_brightness.side_effect = lambda: (action(), 60)[1]
            self.manager._refresh()
            self.backend.set_brightness.assert_not_called()
            self.status.assert_not_called()

    def test_no_second_worker_while_stopping(self):
        self.manager.thread = Mock()
        self.manager.thread.is_alive.return_value = True
        self.manager.stop()
        self.assertFalse(self.manager.start())
        self.assertTrue(self.manager._stop_event.is_set())

    def test_device_refusing_zero_is_not_flooded_or_reported_as_zero(self):
        self.backend.get_brightness.return_value = 1
        self.manager._refresh()
        self.manager._refresh()
        self.backend.set_brightness.assert_called_once_with(0)
        self.status.assert_called_with(255, 0, 1)


@patch("backends.windows.win32api")
@patch("backends.windows.sbc")
class DisplayTests(unittest.TestCase):
    region = {"left": 100, "top": 0, "width": 100, "height": 100}

    def setup_displays(self, sbc, api):
        api.EnumDisplayMonitors.return_value = [(1, None, None), (2, None, None)]
        api.GetMonitorInfo.side_effect = [
            {"Monitor": (0, 0, 100, 100), "Device": "A"},
            {"Monitor": (100, 0, 200, 100), "Device": "B"},
        ]
        api.EnumDisplayDevices.return_value = SimpleNamespace(DeviceID="DISPLAY#xyz#abc&UID77#123")
        sbc.list_monitors_info.return_value = [{"uid": "77"}, {"uid": "66"}]
        return WindowsBrightnessBackend()

    def test_device_order_does_not_determine_target(self, sbc, api):
        backend = self.setup_displays(sbc, api)
        self.assertTrue(backend.select_monitor(self.region))
        api.EnumDisplayDevices.assert_called_once_with("B", 0, 1)
        sbc.get_brightness.return_value = [50]
        self.assertEqual(backend.get_brightness(), 50)
        sbc.get_brightness.assert_called_once_with(display="77")
        backend.set_brightness(0)
        sbc.set_brightness.assert_called_once_with(0, display="77")

    def test_ambiguous_device_never_broadcasts(self, sbc, api):
        backend = self.setup_displays(sbc, api)
        sbc.list_monitors_info.return_value = [{"uid": "77"}, {"uid": "77"}]
        self.assertFalse(backend.select_monitor(self.region))
        backend.set_brightness(50)
        self.assertIsNone(backend.get_brightness())
        sbc.set_brightness.assert_not_called()
