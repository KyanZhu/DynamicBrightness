import unittest
from datetime import datetime

from brightness_manager import BrightnessManager


class FakeBackend:
    def get_brightness(self):
        return 50

    def set_brightness(self, value):
        self.last_set_value = value

    def get_active_window_id(self):
        return 100


class FakePreferenceLearner:
    def __init__(self):
        self.records = []
        self.saved = False

    def get_adjustment(self, timestamp, screen_brightness, base_target, monitor_index):
        return type("Adjustment", (), {
            "target_brightness": 42,
            "offset": -8,
            "confidence": 1,
            "sample_count": 3,
        })()

    def record_sample(self, timestamp, screen_brightness, base_target, preferred_brightness, monitor_index, sample_type="preference"):
        self.records.append({
            "timestamp": timestamp,
            "screen_brightness": screen_brightness,
            "base_target": base_target,
            "preferred_brightness": preferred_brightness,
            "monitor_index": monitor_index,
            "sample_type": sample_type,
        })

    def save(self):
        self.saved = True

    def sample_count(self):
        return sum(1 for _ in self.records)


class BrightnessManagerPreferenceIntegrationTests(unittest.TestCase):
    def test_learning_adjusts_target_when_enabled(self):
        learner = FakePreferenceLearner()
        manager = BrightnessManager(backend=FakeBackend(), preference_learner=learner)
        manager.set_preference_learning_enabled(True)

        target = manager._compute_target_brightness(datetime(2026, 6, 1, 11, 0), screen_val=128)

        self.assertEqual(target, 42)
        self.assertEqual(manager.learned_preference_offset, -8)
        self.assertEqual(manager.preference_sample_count, 3)

    def test_learning_does_not_adjust_target_when_disabled(self):
        manager = BrightnessManager(backend=FakeBackend(), preference_learner=FakePreferenceLearner())
        manager.set_preference_learning_enabled(False)

        target = manager._compute_target_brightness(datetime(2026, 6, 1, 11, 0), screen_val=255)

        self.assertEqual(target, manager.min_sys_brightness)
        self.assertEqual(manager.learned_preference_offset, 0)

    def test_records_user_preference_sample(self):
        learner = FakePreferenceLearner()
        manager = BrightnessManager(backend=FakeBackend(), preference_learner=learner)
        manager.set_preference_learning_enabled(True)
        manager.current_screen_val = 128

        manager.record_preference_sample(
            preferred_brightness=44,
            timestamp=datetime(2026, 6, 1, 12, 30),
            sample_type="min_brightness",
        )

        self.assertEqual(len(learner.records), 1)
        self.assertEqual(learner.records[0]["screen_brightness"], 128)
        self.assertEqual(learner.records[0]["preferred_brightness"], 44)
        self.assertEqual(learner.records[0]["sample_type"], "min_brightness")
        self.assertTrue(learner.saved)


if __name__ == "__main__":
    unittest.main()
