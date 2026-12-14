"""YOLO / RT-DETR model pool and inference wrapper."""
from __future__ import annotations

import os
import tempfile
import threading
from pathlib import Path
from typing import Any

import numpy as np

if "YOLO_CONFIG_DIR" not in os.environ:
    os.environ["YOLO_CONFIG_DIR"] = str(Path(tempfile.gettempdir()) / "ultralytics")

from ultralytics import YOLO


def resolve_device(device: str) -> str:
    dev = (device or "auto").strip().lower()
    if dev in {"auto", "cuda", "gpu", "0"}:
        try:
            import torch

            if torch.cuda.is_available():
                return "0"
        except ModuleNotFoundError:
            pass
        return "cpu"
    return dev


class ModelPool:
    """Thread-safe model cache for shared predict and per-camera tracking."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._predict_models: dict[str, tuple[YOLO, threading.Lock]] = {}
        self._track_models: dict[tuple[str, str], tuple[YOLO, threading.Lock]] = {}

    def _get_predict_model(self, model_path: str) -> tuple[YOLO, threading.Lock]:
        with self._lock:
            entry = self._predict_models.get(model_path)
            if entry is None:
                entry = (YOLO(model_path), threading.Lock())
                self._predict_models[model_path] = entry
            return entry

    def _get_track_model(self, camera_id: str, model_path: str) -> tuple[YOLO, threading.Lock]:
        key = (camera_id, model_path)
        with self._lock:
            entry = self._track_models.get(key)
            if entry is None:
                entry = (YOLO(model_path), threading.Lock())
                self._track_models[key] = entry
            return entry

    def preload(self, model_path: str, imgsz: int = 480, device: str = "auto") -> None:
        """Warm up the shared model and runtime kernels so first camera start is instant."""
        model, model_lock = self._get_predict_model(model_path)
        resolved_device = resolve_device(device)
        use_half = resolved_device != "cpu"
        dummy = np.zeros((imgsz, imgsz, 3), dtype=np.uint8)
        with model_lock:
            model.predict(
                dummy,
                imgsz=imgsz,
                conf=0.35,
                device=resolved_device,
                half=use_half,
                verbose=False,
            )

    def drop_camera_tracker(self, camera_id: str) -> None:
        with self._lock:
            for key in [k for k in self._track_models if k[0] == camera_id]:
                self._track_models.pop(key, None)

    @staticmethod
    def _resolve_class_ids(model: YOLO, target_classes: list[str], detection_mode: str) -> list[int] | None:
        if detection_mode in {"people_detection", "counting"}:
            wanted = {"person"}
        else:
            wanted = {c.strip().lower() for c in target_classes if c.strip()}
        if not wanted:
            return None
        names = getattr(model, "names", {}) or {}
        ids = [int(idx) for idx, name in names.items() if str(name).lower() in wanted]
        return ids or None

    def infer(
        self,
        *,
        camera_id: str,
        frame: np.ndarray,
        model_path: str,
        detection_mode: str,
        target_classes: list[str],
        conf: float,
        iou: float,
        imgsz: int,
        device: str,
    ) -> list[dict[str, Any]]:
        use_tracking = detection_mode in {"tracking", "counting"}
        model, model_lock = (
            self._get_track_model(camera_id, model_path)
            if use_tracking
            else self._get_predict_model(model_path)
        )
        resolved_device = resolve_device(device)
        use_half = resolved_device != "cpu"
        with model_lock:
            class_ids = self._resolve_class_ids(model, target_classes, detection_mode)
            if use_tracking:
                result = model.track(
                    frame,
                    persist=True,
                    tracker="bytetrack.yaml",
                    classes=class_ids,
                    conf=conf,
                    iou=iou,
                    imgsz=imgsz,
                    device=resolved_device,
                    half=use_half,
                    verbose=False,
                )[0]
            else:
                result = model.predict(
                    frame,
                    classes=class_ids,
                    conf=conf,
                    iou=iou,
                    imgsz=imgsz,
                    device=resolved_device,
                    half=use_half,
                    verbose=False,
                )[0]

        boxes = result.boxes
        if boxes is None or len(boxes) == 0:
            return []
        names = getattr(model, "names", {}) or {}
        xyxy_list = boxes.xyxy.tolist()
        cls_list = boxes.cls.int().tolist()
        conf_list = boxes.conf.tolist()
        id_list = boxes.id.int().tolist() if boxes.id is not None else [None] * len(xyxy_list)

        detections: list[dict[str, Any]] = []
        for idx, xyxy in enumerate(xyxy_list):
            cls_id = cls_list[idx]
            detections.append(
                {
                    "xyxy": xyxy,
                    "class_id": cls_id,
                    "label": str(names.get(cls_id, cls_id)),
                    "conf": float(conf_list[idx]),
                    "track_id": id_list[idx] if idx < len(id_list) else None,
                }
            )
        return detections
