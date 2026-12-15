import unittest
from datetime import datetime
from unittest.mock import Mock

from brightness_manager import BrightnessManager
from core.brightness_logic import compute_next_brightness
from core.preference_learning import PreferenceLearner


class ZeroBrightnessTests(unittest.TestCase):
    def test_zero_converges_through_deadband_without_overshooting(self):
        for sensitivity in (0.1, 0.5, 2.0):
            for start in (1, 5, 16, 100):
                with self.subTest(sensitivity=sensitivity, start=start):
                    current = start
                    for _ in range(start):
                        if current == 0:
                            break
                        step = compute_next_brightness(current, 0, 5, sensitivity)
                        self.assertGreaterEqual(step, 0)
                        self.assertLess(step, current)
                        current = int(step)
                    self.assertEqual(current, 0)
        self.assertEqual(compute_next_brightness(0, 0, 5, 0.5), 0)
        self.assertEqual(compute_next_brightness(16, 12, 5, 0.5), 16)

    def test_positive_learning_cannot_override_a_zero_setting(self):
        when = datetime(2026, 6, 1, 21)
        for maximum, screen in ((0, 0), (0, 128), (0, 255), (100, 255), (100, 254.99)):
            with self.subTest(maximum=maximum, screen=screen):
                learner = PreferenceLearner()
                for _ in range(3):
                    learner.record_sample(when, screen, 10, 25)
                manager = BrightnessManager(backend=Mock(), preference_learner=learner)
                manager.update_settings(min_b=0, max_b=maximum)
                manager.set_preference_learning_enabled(True)
                self.assertEqual(manager._compute_target_brightness(when, screen), 0)
                self.assertEqual(manager.learned_preference_offset, 0)

    def test_learning_respects_configured_range_and_reports_applied_offset(self):
        when = datetime(2026, 6, 1, 21)
        for preferred, expected in ((0, 10), (100, 30), (23, 23)):
            with self.subTest(preferred=preferred):
                learner = PreferenceLearner()
                for _ in range(3):
                    learner.record_sample(when, 127.5, 20, preferred)
                manager = BrightnessManager(backend=Mock(), preference_learner=learner)
                manager.update_settings(min_b=10, max_b=30)
                manager.set_preference_learning_enabled(True)
                self.assertEqual(manager._compute_target_brightness(when, 127.5), expected)
                self.assertEqual(manager.learned_preference_offset, expected - 20)

    def test_control_loop_requests_zero_and_reports_only_readback(self):
        backend = Mock()
        backend.get_brightness.side_effect = [1, 0]
        status = Mock()
        manager = BrightnessManager(backend=backend, on_status_change=status)
        manager.update_settings(min_b=0, max_b=100, threshold=5)
        manager._get_screen_avg_brightness = Mock(return_value=255)
        manager._wait_for_next_cycle = Mock(side_effect=["timeout", "stop"])
        manager.running = True
        manager._run_loop()
        backend.set_brightness.assert_called_once_with(0)
        self.assertEqual([call.args[2] for call in status.call_args_list], [1, 0])


if __name__ == "__main__":
    unittest.main()
