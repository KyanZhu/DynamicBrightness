import json
import os
from dataclasses import dataclass
from datetime import datetime

from core.brightness_logic import apply_learned_preference, clamp


@dataclass
class PreferenceAdjustment:
    target_brightness: float
    offset: float
    confidence: float
    sample_count: int


class PreferenceLearner:
    def __init__(
        self,
        storage_path=None,
        min_samples=3,
        max_adjustment=35,
        screen_bucket_size=32,
        max_samples_per_bound=2,
    ):
        self.storage_path = storage_path
        self.min_samples = int(min_samples)
        self.max_adjustment = float(max_adjustment)
        self.screen_bucket_size = int(screen_bucket_size)
        self.max_samples_per_bound = int(max_samples_per_bound)
        self.buckets = {}

    def record_sample(
        self,
        timestamp,
        screen_brightness,
        base_target,
        preferred_brightness,
        monitor_index=1,
        sample_type="preference",
    ):
        key = self._bucket_key(timestamp, screen_brightness, monitor_index)
        offset = clamp(float(preferred_brightness), 0, 100) - clamp(float(base_target), 0, 100)
        bucket = self._normalize_bucket(self.buckets.get(key))
        sample_type = str(sample_type)

        samples = bucket["samples"].setdefault(sample_type, [])
        samples.append({
            "offset": offset,
            "preferred_brightness": clamp(float(preferred_brightness), 0, 100),
        })
        if sample_type in ("min_brightness", "max_brightness"):
            del samples[:-self.max_samples_per_bound]

        bucket["last_updated"] = self._to_datetime(timestamp).isoformat()
        self.buckets[key] = bucket

    def get_adjustment(self, timestamp, screen_brightness, base_target, monitor_index=1):
        key = self._bucket_key(timestamp, screen_brightness, monitor_index)
        bucket = self.buckets.get(key)
        base_target = clamp(float(base_target), 0, 100)

        bucket = self._normalize_bucket(bucket)
        count = self._bucket_sample_count(bucket) if bucket else 0

        if not bucket or count < self.min_samples:
            return PreferenceAdjustment(base_target, 0, 0, count)

        confidence = 1.0
        avg_offset = self._bucket_avg_offset(bucket)
        offset = clamp(avg_offset * confidence, -self.max_adjustment, self.max_adjustment)
        target = apply_learned_preference(base_target, offset)
        return PreferenceAdjustment(target, offset, confidence, count)

    def clear(self):
        self.buckets = {}
        self.save()

    def sample_count(self):
        return sum(self._bucket_sample_count(self._normalize_bucket(bucket)) for bucket in self.buckets.values())

    def load(self):
        if not self.storage_path or not os.path.exists(self.storage_path):
            return

        try:
            with open(self.storage_path, "r") as profile_file:
                data = json.load(profile_file)
        except Exception as exc:
            print(f"Error loading preference profile: {exc}")
            return

        self.buckets = data.get("buckets", {})

    def save(self):
        if not self.storage_path:
            return

        try:
            with open(self.storage_path, "w") as profile_file:
                json.dump({
                    "version": 1,
                    "buckets": self.buckets,
                }, profile_file, indent=4)
        except Exception as exc:
            print(f"Error saving preference profile: {exc}")

    def _bucket_key(self, timestamp, screen_brightness, monitor_index):
        when = self._to_datetime(timestamp)
        hour = when.hour
        screen_bucket = int(clamp(float(screen_brightness), 0, 255) // self.screen_bucket_size)
        return f"monitor:{int(monitor_index)}|hour:{hour:02d}|screen:{screen_bucket}"

    def _to_datetime(self, timestamp):
        if isinstance(timestamp, datetime):
            return timestamp
        return datetime.fromtimestamp(float(timestamp))

    def _normalize_bucket(self, bucket):
        if not bucket:
            return {
                "samples": {},
                "last_updated": None,
            }

        if "samples" in bucket:
            return bucket

        count = int(bucket.get("count", 0))
        samples = []
        if count:
            avg_offset = float(bucket.get("avg_offset", 0))
            avg_preferred = float(bucket.get("avg_preferred", 0))
            samples = [
                {
                    "offset": avg_offset,
                    "preferred_brightness": avg_preferred,
                }
                for _ in range(count)
            ]

        return {
            "samples": {"preference": samples},
            "last_updated": bucket.get("last_updated"),
        }

    def _bucket_sample_count(self, bucket):
        return sum(len(samples) for samples in bucket.get("samples", {}).values())

    def _bucket_avg_offset(self, bucket):
        offsets = [
            sample["offset"]
            for samples in bucket.get("samples", {}).values()
            for sample in samples
        ]
        if not offsets:
            return 0
        return sum(offsets) / len(offsets)
