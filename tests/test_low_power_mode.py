import unittest

from brightness_manager import BrightnessManager


class FakeBackend:
    def __init__(self, active_window_id=100):
        self.active_window_id = active_window_id

    def get_brightness(self):
        return 50

    def set_brightness(self, value):
        self.last_set_value = value

    def get_active_window_id(self):
        return self.active_window_id


class LowPowerModeTests(unittest.TestCase):
    def test_default_low_power_forced_poll_stays_responsive(self):
        backend = FakeBackend()
        manager = BrightnessManager(backend=backend)
        manager.set_low_power_mode(True)
        manager._last_active_window_id = backend.active_window_id

        self.assertIsNone(manager._should_refresh_in_low_power_mode())
        self.assertIsNone(manager._should_refresh_in_low_power_mode())
        self.assertEqual(manager._should_refresh_in_low_power_mode(), "forced_poll")

    def test_forced_poll_happens_after_configured_number_of_checks(self):
        backend = FakeBackend()
        manager = BrightnessManager(backend=backend)
        manager.set_low_power_mode(True)
        manager.low_power_force_refresh_every = 3
        manager._last_active_window_id = backend.active_window_id

        self.assertIsNone(manager._should_refresh_in_low_power_mode())
        self.assertIsNone(manager._should_refresh_in_low_power_mode())
        self.assertEqual(manager._should_refresh_in_low_power_mode(), "forced_poll")

    def test_app_switch_forces_immediate_refresh(self):
        backend = FakeBackend(active_window_id=100)
        manager = BrightnessManager(backend=backend)
        manager.set_low_power_mode(True)
        manager._last_active_window_id = 100

        backend.active_window_id = 200
        self.assertEqual(manager._should_refresh_in_low_power_mode(), "app_switch")


if __name__ == "__main__":
    unittest.main()
