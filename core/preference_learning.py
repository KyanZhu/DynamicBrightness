import json
import logging
import math
import os
import re
from dataclasses import dataclass
from datetime import datetime
from threading import RLock

from core.brightness_logic import clamp
from core.storage import write_json


@dataclass
class PreferenceAdjustment:
    target_brightness: float
    offset: float
    confidence: float
    sample_count: int


def _number(value, maximum):
    value = float(value)
    if not 0 <= value <= maximum:
        raise ValueError("Invalid sample value")
    return value


def _as_datetime(timestamp):
    return timestamp if isinstance(timestamp, datetime) else datetime.fromtimestamp(float(timestamp))


def _minute(when):
    return when.hour * 60 + when.minute + when.second / 60


def _time_distance(a, b):
    minutes = abs(a - b)
    return min(minutes, 1440 - minutes)


class PreferenceLearner:
    """Bounded per-monitor anchors. Hour keys limit storage, not prediction."""

    def __init__(self, storage_path=None, min_samples=3, max_adjustment=35,
                 max_points_per_bar=5, merge_distance=16, merge_existing_weight=0.7):
        self.storage_path = storage_path
        self.min_samples = max(1, int(min_samples))
        self.max_adjustment = float(max_adjustment)
        self.max_points_per_bar = max(1, int(max_points_per_bar))
        self.merge_distance = float(merge_distance)
        self.merge_existing_weight = float(merge_existing_weight)
        self.buckets = {}
        self.skipped = 0
        self.error = None
        self._read_only = False
        self._lock = RLock()

    @staticmethod
    def _key(monitor, hour):
        return f"monitor:{int(monitor)}|hour:{hour:02d}"

    def record_sample(self, timestamp, screen_brightness, base_target, preferred_brightness,
                      monitor_index=1, sample_type="preference"):
        # The previous base is accepted for callers upgrading from v1. The
        # user's final choice already includes the slider edit.
        when = _as_datetime(timestamp)
        key = self._key(monitor_index, when.hour)
        screen = _number(screen_brightness, 255)
        preferred = _number(preferred_brightness, 100)
        with self._lock:
            samples = self.buckets.setdefault(key, {}).setdefault(sample_type, [])
            nearest = min(samples, key=lambda s: abs(s["screen_brightness"] - screen), default=None)
            count = 1
            if nearest and abs(nearest["screen_brightness"] - screen) <= self.merge_distance:
                samples.remove(nearest)
                # Reduce inertia after a long gap or migration from the old algorithm.
                age = max(0, (when - datetime.fromisoformat(nearest["updated_at"])).days)
                retention = self.merge_existing_weight * (0.5 ** (age / 30))
                if nearest.get("legacy"):
                    retention *= 0.25
                screen += retention * (nearest["screen_brightness"] - screen)
                preferred += retention * (nearest["preferred_brightness"] - preferred)
                count += nearest["seen_count"]
            elif len(samples) >= self.max_points_per_bar:
                samples.remove(min(samples, key=self._priority))
            samples.append(dict(screen_brightness=screen, preferred_brightness=preferred,
                                seen_count=count, updated_at=when.isoformat()))

    @staticmethod
    def _priority(sample):
        return min(sample["seen_count"], 10), sample["updated_at"]

    def get_adjustment(self, timestamp, screen_brightness, base_target, monitor_index=1):
        when = _as_datetime(timestamp)
        base = clamp(float(base_target), 0, 100)
        screen = _number(screen_brightness, 255)
        # Snapshot immutable anchors under the same lock used for edits/reset.
        with self._lock:
            points = [
                point for delta in range(-2, 3)
                for samples in self.buckets.get(self._key(monitor_index, (when.hour + delta) % 24), {}).values()
                for point in samples
            ]

        matches = []
        count = 0
        for point in points:
            updated = datetime.fromisoformat(point["updated_at"])
            minutes = _time_distance(_minute(when), _minute(updated))
            distance = abs(screen - point["screen_brightness"])
            if minutes >= 120 or distance >= 64:
                continue
            age_days = max(0, (when - updated).total_seconds() / 86400)
            # Continuous taper across hour boundaries, including midnight.
            similarity = (1 - minutes / 120) * (1 - (distance / 64) ** 2) ** 2
            similarity /= 1 + (distance / 5) ** 2
            weight = similarity * 0.5 ** (age_days / 30) * min(point["seen_count"], max(3, self.min_samples))
            if point.get("legacy"):
                weight *= 0.25
            matches.append((weight, point["preferred_brightness"]))
            count += point["seen_count"]

        total = sum(w for w, _ in matches)
        if total < 1e-6:
            return PreferenceAdjustment(base, 0, 0, 0)
        estimate = sum(w * value for w, value in matches) / total
        spread = math.sqrt(sum(w * (value - estimate) ** 2 for w, value in matches) / total)
        confidence = min(1.0, total / self.min_samples) / (1 + spread / 35)
        offset = clamp((estimate - base) * confidence, -self.max_adjustment, self.max_adjustment)
        return PreferenceAdjustment(base + offset, offset, confidence, count)

    def clear(self):
        with self._lock:
            self.buckets = {}
            self.skipped = 0
        self.save()

    def sample_count(self):
        with self._lock:
            return sum(p["seen_count"] for b in self.buckets.values() for a in b.values() for p in a)

    def anchor_count(self):
        with self._lock:
            return sum(len(a) for b in self.buckets.values() for a in b.values())

    def load(self, legacy_path=None):
        path = self.storage_path
        if not path:
            return
        if not os.path.exists(path):
            path = legacy_path
        if not path or not os.path.exists(path):
            return
        try:
            with open(path, encoding="utf-8") as handle:
                data = json.load(handle)
            if (not isinstance(data, dict) or data.get("version", 1) not in (1, 2)
                    or not isinstance(data.get("buckets"), dict)):
                raise ValueError("Invalid or unsupported profile")
            self._read_profile(data["buckets"], data.get("version", 1))
        except (OSError, ValueError, TypeError):
            logging.exception("Cannot load preference profile")
            self.error = "Profile error"
            # Never overwrite an unreadable or newer file.
            self._read_only = path == self.storage_path

    def _read_profile(self, buckets, version):
        result = {}
        self.skipped = 0
        for key, bucket in buckets.items():
            match = re.fullmatch(r"monitor:(\d+)\|hour:([01]\d|2[0-3])(?:\|screen:\d+)?", key)
            if not match or not isinstance(bucket, dict) or not isinstance(bucket.get("samples"), dict):
                self.skipped += 1
                continue
            new_key = self._key(*map(int, match.groups()))
            for kind, samples in bucket["samples"].items():
                if kind not in ("preference", "min_brightness", "max_brightness") or not isinstance(samples, list):
                    self.skipped += 1
                    continue
                dest = result.setdefault(new_key, {}).setdefault(kind, [])
                for point in samples:
                    try:
                        # Some v1 entries contain only an offset. Do not invent
                        # a screen value for them or overwrite the legacy file.
                        screen = _number(point["screen_brightness"], 255)
                        preferred = _number(point["preferred_brightness"], 100)
                        updated = datetime.fromisoformat(point.get("updated_at") or bucket.get("last_updated"))
                        count = int(point.get("seen_count", 1))
                        if count < 1 or updated.tzinfo is not None:
                            raise ValueError("Invalid preference anchor")
                    except (KeyError, ValueError, TypeError, OverflowError):
                        self.skipped += 1
                        continue
                    dest.append(dict(screen_brightness=screen, preferred_brightness=preferred,
                                     seen_count=count, updated_at=updated.isoformat(),
                                     legacy=version == 1 or bool(point.get("legacy"))))
                dest.sort(key=self._priority, reverse=True)
                del dest[self.max_points_per_bar:]
        with self._lock:
            self.buckets = result
        if self.skipped:
            logging.warning("Ignored %d incompatible preference records", self.skipped)

    def save(self):
        if not self.storage_path or self._read_only:
            return
        try:
            with self._lock:
                data = {key: {"samples": samples} for key, samples in self.buckets.items()}
                write_json(self.storage_path, {"version": 2, "buckets": data})
            self.error = None
        except (OSError, ValueError):
            logging.exception("Cannot save preference profile")
            self.error = "Save failed"
