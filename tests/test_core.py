"""Core unit tests for SQLite storage, config store, tracking/counting, and ASGI app."""
from __future__ import annotations

import numpy as np

from app.main import create_app
from app.storage.config_store import ConfigStore
from app.storage.db import EventDatabase
from app.vision.preprocess import MotionGate, apply_clahe
from app.vision.tracker import CountingTracker, filter_detections


def test_sqlite_wal_and_analytics(tmp_path):
    db = EventDatabase(tmp_path / "test.db")
    row_id = db.insert_event(
        camera_id="CAM-01",
        detection_mode="tracking",
        person_count=4,
        total_objects=7,
        object_counts={"person": 4, "chair": 3},
        count_in=2,
        count_out=1,
        fps=12.5,
        inference_ms=42.0,
        model_name="yolo11n.pt",
    )
    assert row_id > 0

    latest = db.latest_by_camera()
    assert latest["CAM-01"]["person_count"] == 4
    assert latest["CAM-01"]["object_counts"] == {"person": 4, "chair": 3}

    summary = db.analytics_summary(hours=24)
    assert summary["per_camera"][0]["camera_id"] == "CAM-01"
    assert summary["object_class_totals"]["person"] == 4
    assert summary["object_class_totals"]["chair"] == 3


def test_config_store_multi_source_and_masking(tmp_path):
    store = ConfigStore(tmp_path)
    saved = store.upsert_camera(
        {
            "camera_id": "CAM-RTSP-1",
            "name": "Lobby RTSP",
            "source_type": "rtsp",
            "source_config": {
                "url": "rtsp://10.0.0.10:554/stream1",
                "transport": "tcp",
                "username": "viewer",
                "password": "secret-password",
            },
            "detection_mode": "counting",
            "enabled": True,
        }
    )
    assert saved["has_password"] is True
    assert saved["source_config"]["password"] == ""

    raw = store.get_camera("CAM-RTSP-1", include_secrets=True)
    assert raw is not None
    assert raw["source_config"]["password"] == "secret-password"

    updated_settings = store.update_settings({"confidence": 0.45, "target_classes": ["person", "laptop"]})
    assert updated_settings["confidence"] == 0.45
    assert updated_settings["target_classes"] == ["person", "laptop"]


def test_counting_tracker_line_crossing_and_roi():
    tracker = CountingTracker()
    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    line = [[320, 0], [320, 480]]
    roi = [[0, 0], [640, 0], [640, 480], [0, 480]]

    # Track #1 starts on left side of x=320
    _, m1 = tracker.process(
        frame,
        [{"xyxy": [100, 100, 180, 300], "label": "person", "conf": 0.9, "track_id": 1}],
        camera_id="CAM-1",
        detection_mode="counting",
        roi_polygon=roi,
        counting_line=line,
    )
    assert m1["person_count"] == 1
    assert m1["zone_count"] == 1

    # Track #1 crosses to right side of x=320
    _, m2 = tracker.process(
        frame,
        [
            {"xyxy": [400, 100, 480, 300], "label": "person", "conf": 0.9, "track_id": 1},
            {"xyxy": [50, 200, 120, 320], "label": "chair", "conf": 0.8, "track_id": 2},
        ],
        camera_id="CAM-1",
        detection_mode="counting",
        roi_polygon=roi,
        counting_line=line,
    )
    assert m2["count_in"] + m2["count_out"] == 1
    assert m2["object_counts"] == {"person": 1, "chair": 1}


def test_create_app_routes(tmp_path):
    app = create_app(tmp_path, auto_start_workers=False)
    paths = {getattr(r, "path", None) for r in app.routes}
    assert "/api/v1/health" in paths
    assert "/api/v1/cameras" in paths
    assert "/api/v1/cameras/{camera_id}/stream" in paths
    assert "/api/v1/analytics" in paths
    assert "/api/v1/settings" in paths


def test_cv_preprocess_and_bbox_filter():
    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    enhanced = apply_clahe(frame)
    assert enhanced.shape == frame.shape

    gate = MotionGate(diff_ratio_threshold=0.01, keepalive_seconds=60.0)
    should_1, _ = gate.should_infer(frame)
    should_2, _ = gate.should_infer(frame)
    assert should_1 is True
    assert should_2 is False

    kept = filter_detections(
        [
            {"xyxy": [0, 0, 2, 2], "label": "person", "conf": 0.9},
            {"xyxy": [100, 100, 200, 300], "label": "person", "conf": 0.9},
        ],
        frame.shape,
    )
    assert len(kept) == 1

