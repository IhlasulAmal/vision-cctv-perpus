"""Thread-safe configuration store for models, detection modes, and multi-source cameras."""
from __future__ import annotations

import json
import os
import re
import tempfile
import threading
from copy import deepcopy
from pathlib import Path
from typing import Any

SOURCE_TYPES = {"direct", "rtsp", "snapshot"}
DETECTION_MODES = {"people_detection", "counting", "tracking", "multi_object"}
COCO_COMMON_CLASSES = [
    "person",
    "chair",
    "bicycle",
    "motorcycle",
    "car",
    "bus",
    "truck",
    "backpack",
    "handbag",
    "suitcase",
    "bottle",
    "cup",
    "cat",
    "dog",
    "laptop",
    "cell phone",
    "book",
]


def _atomic_write(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _sanitize_camera_id(raw: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "-", raw.strip()).strip("-")
    if not cleaned:
        raise ValueError("camera_id wajib diisi")
    return cleaned


class ConfigStore:
    """Manage model/detection settings and camera source definitions."""

    def __init__(self, root_dir: Path) -> None:
        self.root_dir = Path(root_dir).resolve()
        self.settings_path = self.root_dir / "config" / "settings.json"
        self.cameras_path = self.root_dir / "config" / "cameras.json"
        self.models_dir = self.root_dir / "models"
        self._lock = threading.RLock()
        self._ensure_defaults()

    def _ensure_defaults(self) -> None:
        self.models_dir.mkdir(parents=True, exist_ok=True)
        if not self.settings_path.exists():
            _atomic_write(
                self.settings_path,
                {
                    "model": "yolo11n.pt",
                    "device": "auto",
                    "confidence": 0.35,
                    "iou": 0.5,
                    "imgsz": 640,
                    "detection_mode": "people_detection",
                    "target_classes": ["person"],
                    "show_boxes": True,
                    "show_track_ids": True,
                    "show_roi": True,
                    "event_interval_seconds": 2.0,
                    "retention_days": 30,
                },
            )
        if not self.cameras_path.exists():
            _atomic_write(self.cameras_path, {"cameras": []})

    def list_models(self) -> list[str]:
        models = sorted(p.name for p in self.models_dir.glob("*.pt") if p.is_file())
        return models or ["yolo11n.pt"]

    def resolve_model_path(self, model_name: str) -> str:
        candidate = self.models_dir / model_name
        if candidate.exists():
            return str(candidate)
        return model_name

    def get_settings(self) -> dict[str, Any]:
        with self._lock:
            data = json.loads(self.settings_path.read_text(encoding="utf-8"))
            data["available_models"] = self.list_models()
            data["available_classes"] = COCO_COMMON_CLASSES
            return data

    def update_settings(self, patch: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            current = json.loads(self.settings_path.read_text(encoding="utf-8"))
            if "model" in patch and isinstance(patch["model"], str) and patch["model"].strip():
                current["model"] = patch["model"].strip()
            if "device" in patch and patch["device"] in {"auto", "cpu", "cuda", "0"}:
                current["device"] = patch["device"]
            if "confidence" in patch:
                conf = float(patch["confidence"])
                if not 0.05 <= conf <= 0.95:
                    raise ValueError("confidence harus antara 0.05 dan 0.95")
                current["confidence"] = round(conf, 2)
            if "iou" in patch:
                iou = float(patch["iou"])
                if not 0.1 <= iou <= 0.95:
                    raise ValueError("iou harus antara 0.1 dan 0.95")
                current["iou"] = round(iou, 2)
            if "imgsz" in patch:
                imgsz = int(patch["imgsz"])
                if imgsz not in {320, 416, 480, 640, 960, 1280}:
                    raise ValueError("imgsz harus salah satu dari 320, 416, 480, 640, 960, 1280")
                current["imgsz"] = imgsz
            if "detection_mode" in patch:
                mode = str(patch["detection_mode"])
                if mode not in DETECTION_MODES:
                    raise ValueError(f"detection_mode tidak valid: {mode}")
                current["detection_mode"] = mode
            if "target_classes" in patch and isinstance(patch["target_classes"], list):
                classes = [str(c).strip() for c in patch["target_classes"] if str(c).strip()]
                if not classes:
                    raise ValueError("target_classes minimal berisi 1 kelas")
                current["target_classes"] = classes
            for bool_key in (
                "show_boxes",
                "show_track_ids",
                "show_roi",
                "cv_clahe",
                "cv_motion_gate",
                "cv_bbox_filter",
                "cv_smoothing",
            ):
                if bool_key in patch:
                    current[bool_key] = bool(patch[bool_key])
            if "event_interval_seconds" in patch:
                val = float(patch["event_interval_seconds"])
                if not 0.5 <= val <= 60.0:
                    raise ValueError("event_interval_seconds harus antara 0.5 dan 60")
                current["event_interval_seconds"] = val
            _atomic_write(self.settings_path, current)
            return self.get_settings()

    @staticmethod
    def _mask_camera(cam: dict[str, Any]) -> dict[str, Any]:
        masked = deepcopy(cam)
        src = masked.get("source_config") or {}
        if isinstance(src, dict) and "password" in src:
            masked["has_password"] = bool(src.get("password"))
            src["password"] = ""
        else:
            masked["has_password"] = False
        return masked

    def list_cameras(self, *, include_secrets: bool = False) -> list[dict[str, Any]]:
        with self._lock:
            payload = json.loads(self.cameras_path.read_text(encoding="utf-8"))
            items = payload.get("cameras", [])
            if include_secrets:
                return deepcopy(items)
            return [self._mask_camera(cam) for cam in items]

    def get_camera(self, camera_id: str, *, include_secrets: bool = False) -> dict[str, Any] | None:
        for cam in self.list_cameras(include_secrets=include_secrets):
            if cam.get("camera_id") == camera_id:
                return cam
        return None

    def upsert_camera(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            camera_id = _sanitize_camera_id(str(payload.get("camera_id", "")))
            source_type = str(payload.get("source_type", "direct")).strip().lower()
            if source_type not in SOURCE_TYPES:
                raise ValueError(f"source_type harus salah satu dari {sorted(SOURCE_TYPES)}")
            detection_mode = str(payload.get("detection_mode", "people_detection")).strip().lower()
            if detection_mode not in DETECTION_MODES:
                raise ValueError(f"detection_mode tidak valid: {detection_mode}")

            raw_data = json.loads(self.cameras_path.read_text(encoding="utf-8"))
            cameras: list[dict[str, Any]] = raw_data.get("cameras", [])
            existing_idx = next((i for i, c in enumerate(cameras) if c.get("camera_id") == camera_id), None)
            existing = cameras[existing_idx] if existing_idx is not None else {}

            src_cfg = dict(payload.get("source_config") or {})
            old_password = (existing.get("source_config") or {}).get("password", "")
            if source_type in {"rtsp", "snapshot"}:
                if not src_cfg.get("password") and not payload.get("clear_password"):
                    src_cfg["password"] = old_password

            target_classes = payload.get("target_classes") or existing.get("target_classes") or ["person"]
            capacity = payload.get("capacity", existing.get("capacity", 30))
            capacity = None if capacity in (None, "") else max(1, int(capacity))
            cam_model = payload.get("model", existing.get("model", ""))
            cam_model = str(cam_model).strip() if cam_model else ""

            def _opt_float(key: str, low: float, high: float) -> float | None:
                val = payload.get(key, existing.get(key))
                if val in (None, ""):
                    return None
                fval = round(float(val), 2)
                if not low <= fval <= high:
                    raise ValueError(f"{key} harus antara {low} dan {high}")
                return fval

            def _opt_int(key: str, allowed: set[int]) -> int | None:
                val = payload.get(key, existing.get(key))
                if val in (None, ""):
                    return None
                ival = int(val)
                if ival not in allowed:
                    raise ValueError(f"{key} tidak valid")
                return ival

            def _opt_bool(key: str) -> bool | None:
                val = payload.get(key, existing.get(key))
                if val in (None, ""):
                    return None
                return bool(val)

            cam_device = payload.get("device", existing.get("device", ""))
            cam_device = str(cam_device).strip() if cam_device in {"auto", "cpu", "cuda", "0"} else ""

            record = {
                "camera_id": camera_id,
                "name": str(payload.get("name") or existing.get("name") or camera_id).strip(),
                "location": str(payload.get("location") or existing.get("location") or "-").strip(),
                "source_type": source_type,
                "source_config": src_cfg,
                "model": cam_model,
                "device": cam_device,
                "confidence": _opt_float("confidence", 0.05, 0.95),
                "iou": _opt_float("iou", 0.1, 0.95),
                "imgsz": _opt_int("imgsz", {320, 416, 480, 640, 960, 1280}),
                "cv_clahe": _opt_bool("cv_clahe"),
                "cv_motion_gate": _opt_bool("cv_motion_gate"),
                "cv_bbox_filter": _opt_bool("cv_bbox_filter"),
                "cv_smoothing": _opt_bool("cv_smoothing"),
                "detection_mode": detection_mode,
                "target_classes": [str(c).strip() for c in target_classes if str(c).strip()] or ["person"],
                "capacity": capacity,
                "roi_polygon": payload.get("roi_polygon", existing.get("roi_polygon", [])),
                "counting_line": payload.get("counting_line", existing.get("counting_line", [])),
                "enabled": bool(payload.get("enabled", existing.get("enabled", False))),
                "notes": str(payload.get("notes", existing.get("notes", ""))).strip(),
            }
            if existing_idx is not None:
                cameras[existing_idx] = record
            else:
                cameras.append(record)
            _atomic_write(self.cameras_path, {"cameras": cameras})
            return self._mask_camera(record)

    def delete_camera(self, camera_id: str) -> bool:
        with self._lock:
            raw_data = json.loads(self.cameras_path.read_text(encoding="utf-8"))
            cameras: list[dict[str, Any]] = raw_data.get("cameras", [])
            filtered = [c for c in cameras if c.get("camera_id") != camera_id]
            if len(filtered) == len(cameras):
                return False
            _atomic_write(self.cameras_path, {"cameras": filtered})
            return True
