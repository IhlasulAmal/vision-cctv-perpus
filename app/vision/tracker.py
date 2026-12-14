"""Tracking, ROI zone counting, virtual line crossing, and frame annotation."""
from __future__ import annotations

from collections import Counter, defaultdict, deque
from typing import Any

import cv2
import numpy as np

CLASS_COLORS = {
    "person": (18, 81, 116),       # Primary blue (BGR)
    "chair": (66, 197, 244),       # Gold
    "motorcycle": (16, 185, 129),  # Emerald
    "car": (239, 68, 68),          # Red
    "bicycle": (20, 184, 166),     # Teal
    "laptop": (168, 85, 247),      # Purple
    "backpack": (245, 158, 11),    # Amber
    "handbag": (236, 72, 153),     # Pink
    "bottle": (14, 165, 233),      # Sky
    "cat": (249, 115, 22),         # Orange
    "dog": (234, 179, 8),          # Yellow
}
DEFAULT_COLOR = (59, 130, 246)


def filter_detections(
    detections: list[dict[str, Any]],
    frame_shape: tuple[int, ...],
    *,
    min_area_ratio: float = 0.0003,
    max_area_ratio: float = 0.85,
) -> list[dict[str, Any]]:
    """Filter out implausibly tiny noise boxes or full-frame artifacts."""
    h, w = frame_shape[:2]
    frame_area = max(float(h * w), 1.0)
    kept: list[dict[str, Any]] = []
    for det in detections:
        x1, y1, x2, y2 = det["xyxy"]
        bw = max(0.0, float(x2) - float(x1))
        bh = max(0.0, float(y2) - float(y1))
        ratio = (bw * bh) / frame_area
        if min_area_ratio <= ratio <= max_area_ratio:
            kept.append(det)
    return kept


def _side_of_line(point: tuple[int, int], line: list[list[int]], margin: int = 8) -> int:
    (x1, y1), (x2, y2) = line[0], line[1]
    value = (x2 - x1) * (point[1] - y1) - (y2 - y1) * (point[0] - x1)
    if abs(value) <= margin * max(abs(x2 - x1) + abs(y2 - y1), 1):
        return 0
    return -1 if value < 0 else 1


class CountingTracker:
    """Maintain per-camera track history, ROI occupancy, and line crossings."""

    def __init__(self) -> None:
        self._track_sides: dict[int, int] = {}
        self._trails: dict[int, deque[tuple[int, int]]] = defaultdict(lambda: deque(maxlen=20))
        self._person_window: deque[int] = deque(maxlen=3)
        self.count_in = 0
        self.count_out = 0

    def reset(self) -> None:
        self._track_sides.clear()
        self._trails.clear()
        self._person_window.clear()
        self.count_in = 0
        self.count_out = 0

    def process(
        self,
        frame: np.ndarray,
        detections: list[dict[str, Any]],
        *,
        camera_id: str,
        detection_mode: str,
        roi_polygon: list[list[int]] | None = None,
        counting_line: list[list[int]] | None = None,
        show_boxes: bool = True,
        show_track_ids: bool = True,
        show_roi: bool = True,
        use_bbox_filter: bool = True,
        use_smoothing: bool = True,
    ) -> tuple[np.ndarray, dict[str, Any]]:
        annotated = frame.copy()
        if use_bbox_filter:
            detections = filter_detections(detections, frame.shape)
        roi_np = (
            np.array(roi_polygon, dtype="int32")
            if roi_polygon and len(roi_polygon) >= 3
            else None
        )
        has_line = bool(counting_line and len(counting_line) == 2)

        counts: Counter[str] = Counter()
        zone_count = 0
        active_tracks: set[int] = set()

        for det in detections:
            label = str(det["label"])
            conf = float(det["conf"])
            x1, y1, x2, y2 = map(int, det["xyxy"])
            tid = det.get("track_id")
            center = (int((x1 + x2) / 2), int((y1 + y2) / 2))

            counts[label] += 1
            if tid is not None:
                active_tracks.add(int(tid))
                self._trails[int(tid)].append(center)

            inside = True
            if roi_np is not None:
                inside = cv2.pointPolygonTest(roi_np, center, False) >= 0
            if inside and label == "person":
                zone_count += 1

            if has_line and label == "person" and tid is not None:
                side = _side_of_line(center, counting_line)  # type: ignore[arg-type]
                prev = self._track_sides.get(int(tid))
                if side != 0 and prev is not None and side != prev:
                    if prev < 0 and side > 0:
                        self.count_in += 1
                    else:
                        self.count_out += 1
                if side != 0:
                    self._track_sides[int(tid)] = side

            if show_boxes:
                color = CLASS_COLORS.get(label, DEFAULT_COLOR)
                cv2.rectangle(annotated, (x1, y1), (x2, y2), color, 2)
                tag = f"{label} {conf:.2f}"
                if show_track_ids and tid is not None:
                    tag = f"#{tid} {tag}"
                (tw, th), _ = cv2.getTextSize(tag, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
                cv2.rectangle(annotated, (x1, max(0, y1 - th - 8)), (x1 + tw + 8, y1), color, -1)
                cv2.putText(
                    annotated,
                    tag,
                    (x1 + 4, max(12, y1 - 4)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.5,
                    (255, 255, 255),
                    1,
                    cv2.LINE_AA,
                )
                if show_track_ids and tid is not None and len(self._trails[int(tid)]) > 1:
                    pts = np.array(list(self._trails[int(tid)]), dtype="int32")
                    cv2.polylines(annotated, [pts], False, color, 2)

        if show_roi and roi_np is not None:
            cv2.polylines(annotated, [roi_np], True, (66, 197, 244), 2)
        if show_roi and has_line:
            p1 = tuple(map(int, counting_line[0]))  # type: ignore[index]
            p2 = tuple(map(int, counting_line[1]))  # type: ignore[index]
            cv2.line(annotated, p1, p2, (255, 0, 255), 2)

        raw_person_count = counts.get("person", 0)
        self._person_window.append(raw_person_count)
        person_count = (
            round(sum(self._person_window) / len(self._person_window))
            if use_smoothing
            else raw_person_count
        )
        total_objects = sum(counts.values())
        metrics = {
            "person_count": person_count,
            "total_objects": total_objects,
            "object_counts": dict(counts),
            "zone_count": zone_count if roi_np is not None else None,
            "count_in": self.count_in,
            "count_out": self.count_out,
            "active_tracks": len(active_tracks),
        }

        return annotated, metrics
