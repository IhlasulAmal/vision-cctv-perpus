"""OpenCV pre-processing helpers: CLAHE contrast enhancement and lightweight motion gating."""
from __future__ import annotations

import time

import cv2
import numpy as np


def apply_clahe(frame: np.ndarray, clip_limit: float = 2.0) -> np.ndarray:
    """Enhance local contrast on the luminance channel without distorting colors."""
    lab = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB)
    l_chan, a_chan, b_chan = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=clip_limit, tileGridSize=(8, 8))
    l_enhanced = clahe.apply(l_chan)
    merged = cv2.merge((l_enhanced, a_chan, b_chan))
    return cv2.cvtColor(merged, cv2.COLOR_LAB2BGR)


class MotionGate:
    """Lightweight frame-difference check to skip YOLO when the scene is static."""

    def __init__(self, diff_ratio_threshold: float = 0.005, keepalive_seconds: float = 10.0) -> None:
        self.diff_ratio_threshold = diff_ratio_threshold
        self.keepalive_seconds = keepalive_seconds
        self._prev_small: np.ndarray | None = None
        self._last_infer_ts: float = 0.0

    def should_infer(self, frame: np.ndarray) -> tuple[bool, float]:
        small = cv2.resize(frame, (160, 120))
        gray = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), (5, 5), 0)
        now = time.monotonic()

        if self._prev_small is None or (now - self._last_infer_ts) >= self.keepalive_seconds:
            self._prev_small = gray
            self._last_infer_ts = now
            return True, 1.0

        delta = cv2.absdiff(self._prev_small, gray)
        _, thresh = cv2.threshold(delta, 18, 255, cv2.THRESH_BINARY)
        changed_ratio = float(np.count_nonzero(thresh)) / float(thresh.size)
        self._prev_small = gray

        if changed_ratio >= self.diff_ratio_threshold:
            self._last_infer_ts = now
            return True, changed_ratio
        return False, changed_ratio
