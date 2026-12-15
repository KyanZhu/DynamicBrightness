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
        max_points_per_bar=5,
        merge_distance=16,
        merge_existing_weight=0.7,
    ):
        self.storage_path = storage_path
        self.min_samples = int(min_samples)
        self.max_adjustment = float(max_adjustment)
        self.screen_bucket_size = int(screen_bucket_size)
        self.max_points_per_bar = int(max_points_per_bar)
        self.merge_distance = float(merge_distance)
        self.merge_existing_weight = float(merge_existing_weight)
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
        incoming = {
            "screen_brightness": clamp(float(screen_brightness), 0, 255),
            "base_target": clamp(float(base_target), 0, 100),
            "offset": offset,
            "preferred_brightness": clamp(float(preferred_brightness), 0, 100),
            "seen_count": 1,
            "updated_at": self._to_datetime(timestamp).isoformat(),
        }

        close_sample = self._nearest_sample(samples, incoming["screen_brightness"])
        if close_sample and abs(close_sample["screen_brightness"] - incoming["screen_brightness"]) <= self.merge_distance:
            self._merge_sample(close_sample, incoming)
        elif len(samples) < self.max_points_per_bar:
            samples.append(incoming)
        else:
            replace_index = self._replacement_index(samples)
            samples[replace_index] = incoming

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
        avg_offset = self._bucket_weighted_offset(bucket, screen_brightness)
        offset = clamp(avg_offset * confidence, -self.max_adjustment, self.max_adjustment)
        target = apply_learned_preference(base_target, offset)
        return PreferenceAdjustment(target, offset, confidence, count)

    def clear(self):
        self.buckets = {}
        self.save()

    def sample_count(self):
        return sum(self._bucket_sample_count(self._normalize_bucket(bucket)) for bucket in self.buckets.values())

    def anchor_count(self):
        return sum(self._bucket_anchor_count(self._normalize_bucket(bucket)) for bucket in self.buckets.values())

    def load(self):
        if not self.storage_path or not os.path.exists(self.storage_path):
            return

        try:
            with open(self.storage_path, "r") as profile_file:
                data = json.load(profile_file)
        except Exception as exc:
            print(f"Error loading preference profile: {exc}")
            return

        self.buckets = self._migrate_bucket_keys(data.get("buckets", {}))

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
        return f"monitor:{int(monitor_index)}|hour:{hour:02d}"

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
                    "screen_brightness": 128,
                    "base_target": 0,
                    "offset": avg_offset,
                    "preferred_brightness": avg_preferred,
                    "seen_count": 1,
                    "updated_at": bucket.get("last_updated"),
                }
                for _ in range(count)
            ]

        return {
            "samples": {"preference": samples},
            "last_updated": bucket.get("last_updated"),
        }

    def _bucket_sample_count(self, bucket):
        return sum(
            int(sample.get("seen_count", 1))
            for samples in bucket.get("samples", {}).values()
            for sample in samples
        )

    def _bucket_anchor_count(self, bucket):
        return sum(len(samples) for samples in bucket.get("samples", {}).values())

    def _bucket_weighted_offset(self, bucket, screen_brightness):
        weighted_sum = 0.0
        total_weight = 0.0
        current_screen = clamp(float(screen_brightness), 0, 255)

        for samples in bucket.get("samples", {}).values():
            for sample in samples:
                distance = abs(float(sample.get("screen_brightness", current_screen)) - current_screen)
                weight = 1.0 / (1.0 + distance)
                weighted_sum += float(sample.get("offset", 0)) * weight
                total_weight += weight

        if not total_weight:
            return 0
        return weighted_sum / total_weight

    def _nearest_sample(self, samples, screen_brightness):
        if not samples:
            return None
        return min(samples, key=lambda sample: abs(float(sample.get("screen_brightness", 0)) - screen_brightness))

    def _merge_sample(self, existing, incoming):
        existing_weight = self.merge_existing_weight
        incoming_weight = 1.0 - existing_weight
        existing["screen_brightness"] = existing["screen_brightness"] * existing_weight + incoming["screen_brightness"] * incoming_weight
        existing["base_target"] = existing.get("base_target", incoming["base_target"]) * existing_weight + incoming["base_target"] * incoming_weight
        existing["offset"] = existing["offset"] * existing_weight + incoming["offset"] * incoming_weight
        existing["preferred_brightness"] = (
            existing["preferred_brightness"] * existing_weight
            + incoming["preferred_brightness"] * incoming_weight
        )
        existing["seen_count"] = int(existing.get("seen_count", 1)) + 1
        existing["updated_at"] = incoming["updated_at"]

    def _replacement_index(self, samples):
        return min(
            range(len(samples)),
            key=lambda index: (
                int(samples[index].get("seen_count", 1)),
                samples[index].get("updated_at") or "",
            ),
        )

    def _migrate_bucket_keys(self, buckets):
        migrated = {}
        for key, bucket in buckets.items():
            new_key = key.split("|screen:", 1)[0]
            normalized = self._normalize_bucket(bucket)
            if new_key not in migrated:
                migrated[new_key] = normalized
                continue

            target = self._normalize_bucket(migrated[new_key])
            for sample_type, samples in normalized.get("samples", {}).items():
                target_samples = target["samples"].setdefault(sample_type, [])
                target_samples.extend(samples)
                target["samples"][sample_type] = self._trim_samples(target_samples)
            target["last_updated"] = normalized.get("last_updated") or target.get("last_updated")
            migrated[new_key] = target
        return migrated

    def _trim_samples(self, samples):
        while len(samples) > self.max_points_per_bar:
            del samples[self._replacement_index(samples)]
        return samples
