import json
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

from brightness_manager import BrightnessManager
from core.preference_learning import PreferenceLearner
from main import App

NOW = datetime(2026, 6, 1, 23, 59)


class PreferenceV2Tests(unittest.TestCase):
    def test_learns_absolute_choice_only_once_and_stays_local(self):
        learner = PreferenceLearner()
        for _ in range(3):
            learner.record_sample(NOW, 128, 30, 40, sample_type="min_brightness")
        self.assertEqual(learner.get_adjustment(NOW, 128, 40).target_brightness, 40)
        self.assertEqual(learner.get_adjustment(NOW, 128, 30).target_brightness, 40)
        self.assertEqual(learner.get_adjustment(NOW, 128, 30, 2).target_brightness, 30)
        self.assertEqual(learner.get_adjustment(NOW, 230, 30).target_brightness, 30)
        self.assertAlmostEqual(learner.get_adjustment(NOW + timedelta(minutes=2), 128, 30).target_brightness,
                               40, delta=0.25)
        self.assertLess(learner.get_adjustment(NOW + timedelta(days=31), 128, 30).confidence, 0.5)

    def test_confidence_grows_and_conflicting_evidence_reduces_it(self):
        learner = PreferenceLearner()
        confidence = []
        for _ in range(3):
            learner.record_sample(NOW, 128, 30, 40, sample_type="min_brightness")
            confidence.append(learner.get_adjustment(NOW, 128, 30).confidence)
        self.assertTrue(0 < confidence[0] < confidence[1] < confidence[2] <= 1)
        learner.record_sample(NOW, 128, 30, 20, sample_type="max_brightness")
        self.assertLess(learner.get_adjustment(NOW, 128, 30).confidence, confidence[-1])

    def test_mixed_legacy_data_is_read_only_and_does_not_break_next_edit(self):
        with tempfile.TemporaryDirectory() as folder:
            legacy, new = Path(folder, "old.json"), Path(folder, "v2.json")
            bucket = {"samples": {"min_brightness": [
                {"offset": -5, "preferred_brightness": 15},
                {"screen_brightness": 130, "preferred_brightness": 50,
                 "updated_at": NOW.isoformat(), "seen_count": 8},
                {"screen_brightness": -10}, None,
            ]}}
            original = json.dumps({"version": 1, "buckets": {
                "monitor:1|hour:23|screen:4": bucket, "monitor:1|hour:23": bucket,
            }})
            legacy.write_text(original)
            learner = PreferenceLearner(new)
            with self.assertLogs(level="WARNING"):
                learner.load(legacy)
            self.assertEqual(learner.skipped, 6)
            self.assertEqual(learner.sample_count(), 16)
            learner.record_sample(NOW, 130, 30, 45, sample_type="min_brightness")
            learner.save()
            self.assertEqual(json.loads(new.read_text())["version"], 2)
            fresh = PreferenceLearner(new)
            fresh.load(legacy)
            self.assertEqual(fresh.sample_count(), 17)
            fresh.clear()
            fresh.load(legacy)
            self.assertEqual(fresh.sample_count(), 0)
            self.assertEqual(legacy.read_text(), original)

    def test_failed_replace_and_future_schema_leave_original_intact(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "v2.json")
            learner = PreferenceLearner(path)
            learner.save()
            original = path.read_bytes()
            learner.record_sample(NOW, 120, 10, 20)
            with patch("core.storage.os.replace", side_effect=OSError), self.assertLogs():
                learner.save()
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(list(Path(folder).iterdir()), [path])
            self.assertTrue(learner.error)
            for original in ("{", '{"version": 3, "buckets": {}}'):
                path.write_text(original)
                with self.assertLogs():
                    learner.load()
                learner.save()
                self.assertEqual(path.read_text(), original)


class SliderTests(unittest.TestCase):
    class Window:
        _record_learning_sample_if_needed = App._record_learning_sample_if_needed
        _flush_learning = App._flush_learning
        _cancel_learning = App._cancel_learning

    def setUp(self):
        self.window = self.Window()
        self.window._pending_sample = self.window._learning_timer = None
        self.window._update_preference_status = Mock()
        self.window.after, self.window.after_cancel = Mock(), Mock()
        self.learner = PreferenceLearner()
        self.bm = self.window.bm = BrightnessManager(backend=Mock(), preference_learner=self.learner)
        self.bm.set_preference_learning_enabled(True)
        self.bm._last_frame = (255, 1, time.monotonic())

    def edit(self, before, after):
        self.bm.update_settings(min_b=after)
        self.window._record_learning_sample_if_needed(
            {"min_brightness": before, "max_brightness": 100}, after, 100,
            "Min Brightness (Screen White)")

    def test_release_burst_preserves_final_value_and_release_scene(self):
        self.bm.running = True
        self.edit(10, 20)
        self.edit(20, 30)
        self.edit(30, 40)
        self.assertTrue(self.bm.manual_override)
        self.assertEqual(self.window.after_cancel.call_count, 2)
        self.bm.current_screen_val = 0
        self.window._flush_learning()
        result = self.learner.get_adjustment(datetime.now(), 255, 40)
        self.assertEqual(result.sample_count, 1)
        self.assertEqual(result.target_brightness, 40)
        self.assertEqual(self.learner.sample_count(), 1)

    def test_no_samples_when_paused_stale_or_after_monitor_switch(self):
        self.edit(10, 20)
        self.bm.running = True
        self.bm._last_frame = (255, 1, time.monotonic() - 10)
        self.edit(20, 30)
        self.bm.set_monitor(2)
        self.edit(30, 40)
        self.window.after.assert_not_called()
        self.assertEqual(self.learner.sample_count(), 0)
