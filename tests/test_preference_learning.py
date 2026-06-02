import os
import tempfile
import unittest
from datetime import datetime

from core.brightness_logic import apply_learned_preference
from core.preference_learning import PreferenceLearner


class PreferenceLearnerTests(unittest.TestCase):
    def test_uses_one_hour_time_buckets(self):
        learner = PreferenceLearner(min_samples=1)

        morning = datetime(2026, 6, 1, 9, 15)
        later_same_hour = datetime(2026, 6, 1, 9, 55)
        next_hour = datetime(2026, 6, 1, 10, 0)

        learner.record_sample(morning, screen_brightness=80, base_target=60, preferred_brightness=45, monitor_index=1)

        same_hour = learner.get_adjustment(later_same_hour, screen_brightness=82, base_target=60, monitor_index=1)
        other_hour = learner.get_adjustment(next_hour, screen_brightness=82, base_target=60, monitor_index=1)

        self.assertLess(same_hour.target_brightness, 60)
        self.assertEqual(other_hour.target_brightness, 60)

    def test_requires_enough_samples_before_adjusting(self):
        learner = PreferenceLearner(min_samples=3)
        when = datetime(2026, 6, 1, 21, 30)

        learner.record_sample(when, screen_brightness=120, base_target=50, preferred_brightness=35, monitor_index=1)
        learner.record_sample(when, screen_brightness=121, base_target=50, preferred_brightness=35, monitor_index=1)

        adjustment = learner.get_adjustment(when, screen_brightness=122, base_target=50, monitor_index=1)

        self.assertEqual(adjustment.target_brightness, 50)
        self.assertEqual(adjustment.confidence, 0)

    def test_applies_learned_offset_with_safety_limit(self):
        learner = PreferenceLearner(min_samples=3, max_adjustment=15)
        when = datetime(2026, 6, 1, 22, 5)

        for _ in range(3):
            learner.record_sample(when, screen_brightness=30, base_target=70, preferred_brightness=35, monitor_index=1)

        adjustment = learner.get_adjustment(when, screen_brightness=31, base_target=70, monitor_index=1)

        self.assertEqual(adjustment.target_brightness, 55)
        self.assertEqual(adjustment.offset, -15)
        self.assertGreater(adjustment.confidence, 0)

    def test_default_safety_limit_allows_larger_time_based_adjustments(self):
        learner = PreferenceLearner(min_samples=3)
        when = datetime(2026, 6, 1, 23, 20)

        for _ in range(3):
            learner.record_sample(when, screen_brightness=20, base_target=80, preferred_brightness=35, monitor_index=1)

        adjustment = learner.get_adjustment(when, screen_brightness=20, base_target=80, monitor_index=1)

        self.assertEqual(adjustment.target_brightness, 45)
        self.assertEqual(adjustment.offset, -35)

    def test_keeps_only_two_min_and_two_max_samples_per_bucket(self):
        learner = PreferenceLearner(min_samples=3, max_adjustment=35)
        when = datetime(2026, 6, 1, 23, 20)

        for preferred in (70, 60, 50):
            learner.record_sample(
                when,
                screen_brightness=20,
                base_target=80,
                preferred_brightness=preferred,
                monitor_index=1,
                sample_type="min_brightness",
            )

        for preferred in (90, 100, 100):
            learner.record_sample(
                when,
                screen_brightness=20,
                base_target=80,
                preferred_brightness=preferred,
                monitor_index=1,
                sample_type="max_brightness",
            )

        adjustment = learner.get_adjustment(when, screen_brightness=20, base_target=80, monitor_index=1)

        self.assertEqual(learner.sample_count(), 4)
        self.assertEqual(adjustment.sample_count, 4)
        self.assertEqual(adjustment.offset, -2.5)
        self.assertEqual(adjustment.target_brightness, 77.5)

    def test_saves_and_loads_profile(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = os.path.join(temp_dir, "profile.json")
            when = datetime(2026, 6, 1, 14, 10)

            learner = PreferenceLearner(storage_path=path, min_samples=1)
            learner.record_sample(when, screen_brightness=180, base_target=40, preferred_brightness=50, monitor_index=2)
            learner.save()

            loaded = PreferenceLearner(storage_path=path, min_samples=1)
            loaded.load()
            adjustment = loaded.get_adjustment(when, screen_brightness=180, base_target=40, monitor_index=2)

            self.assertEqual(adjustment.target_brightness, 50)


class LearnedPreferenceLogicTests(unittest.TestCase):
    def test_apply_learned_preference_clamps_to_brightness_range(self):
        self.assertEqual(apply_learned_preference(95, 20), 100)
        self.assertEqual(apply_learned_preference(5, -20), 0)


if __name__ == "__main__":
    unittest.main()
