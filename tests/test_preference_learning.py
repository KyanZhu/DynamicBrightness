import os
import tempfile
import unittest
from datetime import datetime

from core.brightness_logic import apply_learned_preference
from core.preference_learning import PreferenceLearner


class PreferenceLearnerTests(unittest.TestCase):
    def test_blends_over_hour_boundary_and_ignores_distant_hours(self):
        learner = PreferenceLearner(min_samples=1)

        morning = datetime(2026, 6, 1, 9, 15)
        later_same_hour = datetime(2026, 6, 1, 9, 55)
        next_hour = datetime(2026, 6, 1, 10, 0)

        learner.record_sample(morning, screen_brightness=80, base_target=60, preferred_brightness=45, monitor_index=1)

        same_hour = learner.get_adjustment(later_same_hour, screen_brightness=82, base_target=60, monitor_index=1)
        other_hour = learner.get_adjustment(next_hour, screen_brightness=82, base_target=60, monitor_index=1)

        self.assertLess(same_hour.target_brightness, 60)
        self.assertLess(other_hour.target_brightness, 60)
        self.assertAlmostEqual(same_hour.target_brightness, other_hour.target_brightness, delta=1)
        distant = learner.get_adjustment(datetime(2026, 6, 1, 13), 82, 60)
        self.assertEqual(distant.target_brightness, 60)

    def test_few_samples_only_partially_adjust(self):
        learner = PreferenceLearner(min_samples=3)
        when = datetime(2026, 6, 1, 21, 30)

        learner.record_sample(when, screen_brightness=120, base_target=50, preferred_brightness=35, monitor_index=1)
        learner.record_sample(when, screen_brightness=121, base_target=50, preferred_brightness=35, monitor_index=1)

        adjustment = learner.get_adjustment(when, screen_brightness=122, base_target=50, monitor_index=1)

        self.assertTrue(35 < adjustment.target_brightness < 50)
        self.assertTrue(0 < adjustment.confidence < 1)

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

    def test_keeps_up_to_five_anchor_points_per_bar_per_bucket(self):
        learner = PreferenceLearner(min_samples=3, max_adjustment=35)
        when = datetime(2026, 6, 1, 23, 20)

        for screen, preferred in zip((10, 30, 50, 70, 90, 110), (70, 65, 60, 55, 50, 45)):
            learner.record_sample(
                when,
                screen_brightness=screen,
                base_target=80,
                preferred_brightness=preferred,
                monitor_index=1,
                sample_type="min_brightness",
            )

        for screen, preferred in zip((10, 30, 50, 70, 90, 110), (85, 90, 95, 100, 100, 100)):
            learner.record_sample(
                when,
                screen_brightness=screen,
                base_target=80,
                preferred_brightness=preferred,
                monitor_index=1,
                sample_type="max_brightness",
            )

        adjustment = learner.get_adjustment(when, screen_brightness=20, base_target=80, monitor_index=1)

        self.assertEqual(learner.sample_count(), 10)
        # Only the three nearest anchors per slider are within 64 levels.
        self.assertEqual(adjustment.sample_count, 6)

    def test_merges_nearby_anchor_points_instead_of_growing(self):
        learner = PreferenceLearner(min_samples=1, merge_distance=16)
        when = datetime(2026, 6, 1, 23, 20)

        learner.record_sample(when, screen_brightness=40, base_target=70, preferred_brightness=50, sample_type="min_brightness")
        learner.record_sample(when, screen_brightness=45, base_target=70, preferred_brightness=40, sample_type="min_brightness")

        adjustment = learner.get_adjustment(when, screen_brightness=43, base_target=70)

        self.assertEqual(learner.sample_count(), 2)
        self.assertEqual(learner.anchor_count(), 1)
        self.assertAlmostEqual(adjustment.offset, -23, places=2)

    def test_replaces_least_seen_oldest_anchor_when_bar_is_full(self):
        learner = PreferenceLearner(min_samples=1, max_points_per_bar=5, merge_distance=1)
        when = datetime(2026, 6, 1, 23, 20)

        for screen in (10, 20, 30, 40, 50):
            learner.record_sample(when, screen_brightness=screen, base_target=70, preferred_brightness=60, sample_type="min_brightness")

        learner.record_sample(when, screen_brightness=20, base_target=70, preferred_brightness=50, sample_type="min_brightness")
        learner.record_sample(when, screen_brightness=60, base_target=70, preferred_brightness=40, sample_type="min_brightness")

        adjustment_near_oldest = learner.get_adjustment(when, screen_brightness=10, base_target=70)
        adjustment_near_replacement = learner.get_adjustment(when, screen_brightness=60, base_target=70)

        self.assertEqual(learner.sample_count(), 6)
        self.assertEqual(learner.anchor_count(), 5)
        self.assertNotEqual(adjustment_near_oldest.offset, -10)
        self.assertLess(adjustment_near_replacement.offset, -20)

    def test_weights_anchor_points_by_current_screen_brightness(self):
        learner = PreferenceLearner(min_samples=1, merge_distance=1)
        when = datetime(2026, 6, 1, 23, 20)

        learner.record_sample(when, screen_brightness=10, base_target=70, preferred_brightness=30, sample_type="min_brightness")
        learner.record_sample(when, screen_brightness=60, base_target=70, preferred_brightness=80, sample_type="min_brightness")

        dark_adjustment = learner.get_adjustment(when, screen_brightness=12, base_target=70)
        bright_adjustment = learner.get_adjustment(when, screen_brightness=58, base_target=70)

        self.assertLess(dark_adjustment.offset, 0)
        self.assertGreater(bright_adjustment.offset, 0)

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
