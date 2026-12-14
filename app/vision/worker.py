"""Per-camera background detection workers and lifecycle manager."""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any

import cv2

from app.storage.config_store import ConfigStore
from app.storage.db import EventDatabase, utc_now
from app.vision.detector import ModelPool
from app.vision.ingestion import FrameSource, create_source
from app.vision.preprocess import MotionGate, apply_clahe
from app.vision.tracker import CountingTracker


@dataclass
class CameraRuntimeState:
    camera_id: str
    running: bool = False
    connected: bool = False
    error: str | None = None
    fps: float = 0.0
    inference_ms: float = 0.0
    person_count: int = 0
    total_objects: int = 0
    object_counts: dict[str, int] = field(default_factory=dict)
    zone_count: int | None = None
    count_in: int = 0
    count_out: int = 0
    active_tracks: int = 0
    occupancy_rate: float | None = None
    last_frame_at: str | None = None
    model_name: str | None = None
    detection_mode: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "camera_id": self.camera_id,
            "running": self.running,
            "connected": self.connected,
            "error": self.error,
            "fps": round(self.fps, 1),
            "inference_ms": round(self.inference_ms, 1),
            "person_count": self.person_count,
            "total_objects": self.total_objects,
            "object_counts": dict(self.object_counts),
            "zone_count": self.zone_count,
            "count_in": self.count_in,
            "count_out": self.count_out,
            "active_tracks": self.active_tracks,
            "occupancy_rate": self.occupancy_rate,
            "last_frame_at": self.last_frame_at,
            "model_name": self.model_name,
            "detection_mode": self.detection_mode,
        }


class CameraWorker:
    """Runs capture -> inference -> tracking -> annotation -> DB persistence for one camera."""

    def __init__(
        self,
        camera: dict[str, Any],
        config_store: ConfigStore,
        db: EventDatabase,
        model_pool: ModelPool,
    ) -> None:
        self.camera = camera
        self.camera_id = str(camera["camera_id"])
        self.config_store = config_store
        self.db = db
        self.model_pool = model_pool
        self.tracker = CountingTracker()
        self.motion_gate = MotionGate()
        self._last_detections: list[dict[str, Any]] = []
        self.state = CameraRuntimeState(camera_id=self.camera_id)

        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._source: FrameSource | None = None
        self._latest_jpeg: bytes | None = None
        self._frame_seq = 0

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self.state.running = True
        self.state.error = None
        self._thread = threading.Thread(target=self._run, name=f"cam-{self.camera_id}", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=4)
            self._thread = None
        if self._source is not None:
            self._source.close()
            self._source = None
        self.model_pool.drop_camera_tracker(self.camera_id)
        with self._lock:
            self.state.running = False
            self.state.connected = False

    def snapshot_jpeg(self) -> tuple[bytes | None, int]:
        with self._lock:
            return self._latest_jpeg, self._frame_seq

    def get_state(self) -> dict[str, Any]:
        with self._lock:
            return self.state.to_dict()

    def _run(self) -> None:
        last_db_write = 0.0
        try:
            self._source = create_source(self.camera)
            self._source.open()
        except Exception as exc:
            with self._lock:
                self.state.connected = False
                self.state.running = False
                self.state.error = str(exc)
            return

        try:
            while not self._stop.is_set():
                loop_start = time.perf_counter()
                ok, frame, err = self._source.read()
                if not ok or frame is None:
                    with self._lock:
                        self.state.connected = False
                        self.state.error = err or "Menunggu frame..."
                    time.sleep(0.2)
                    continue

                settings = self.config_store.get_settings()
                cam_cfg = self.config_store.get_camera(self.camera_id, include_secrets=True) or self.camera
                detection_mode = str(cam_cfg.get("detection_mode") or settings.get("detection_mode") or "tracking")
                target_classes = cam_cfg.get("target_classes") or settings.get("target_classes") or ["person"]
                model_name = str(cam_cfg.get("model") or settings.get("model", "yolo11n.pt")).strip()
                model_path = self.config_store.resolve_model_path(model_name)

                t0 = time.perf_counter()
                def _pick(key: str, default: Any) -> Any:
                    v = cam_cfg.get(key)
                    return default if v in (None, "") else v

                use_clahe = bool(_pick("cv_clahe", settings.get("cv_clahe", True)))
                use_motion = bool(_pick("cv_motion_gate", settings.get("cv_motion_gate", True)))
                use_bbox_filter = bool(_pick("cv_bbox_filter", settings.get("cv_bbox_filter", True)))
                use_smoothing = bool(_pick("cv_smoothing", settings.get("cv_smoothing", True)))
                conf_val = float(_pick("confidence", settings.get("confidence", 0.35)))
                iou_val = float(_pick("iou", settings.get("iou", 0.5)))
                imgsz_val = int(_pick("imgsz", settings.get("imgsz", 480)))
                device_val = str(_pick("device", settings.get("device", "auto")))
                infer_frame = apply_clahe(frame) if use_clahe else frame

                should_run = True
                if use_motion:
                    should_run, _ = self.motion_gate.should_infer(infer_frame)

                if should_run:
                    try:
                        detections = self.model_pool.infer(
                            camera_id=self.camera_id,
                            frame=infer_frame,
                            model_path=model_path,
                            detection_mode=detection_mode,
                            target_classes=list(target_classes),
                            conf=conf_val,
                            iou=iou_val,
                            imgsz=imgsz_val,
                            device=device_val,
                        )
                        self._last_detections = detections
                    except Exception as exc:
                        with self._lock:
                            self.state.connected = True
                            self.state.error = f"Inference error: {exc}"
                        time.sleep(0.5)
                        continue
                else:
                    detections = self._last_detections

                inference_ms = (time.perf_counter() - t0) * 1000.0
                annotated, metrics = self.tracker.process(
                    infer_frame if use_clahe else frame,
                    detections,
                    camera_id=self.camera_id,
                    detection_mode=detection_mode,
                    roi_polygon=cam_cfg.get("roi_polygon"),
                    counting_line=cam_cfg.get("counting_line"),
                    show_boxes=bool(settings.get("show_boxes", True)),
                    show_track_ids=bool(settings.get("show_track_ids", True)),
                    show_roi=bool(settings.get("show_roi", True)),
                    use_bbox_filter=use_bbox_filter,
                    use_smoothing=use_smoothing,
                )

                ok_jpg, encoded = cv2.imencode(".jpg", annotated, [cv2.IMWRITE_JPEG_QUALITY, 82])
                cycle = max(time.perf_counter() - loop_start, 1e-6)
                fps = 1.0 / cycle

                capacity = cam_cfg.get("capacity")
                occ_rate = None
                if isinstance(capacity, (int, float)) and capacity > 0:
                    occ_rate = round(min(100.0, (metrics["person_count"] / capacity) * 100.0), 1)

                now_iso = utc_now()
                with self._lock:
                    if ok_jpg:
                        self._latest_jpeg = encoded.tobytes()
                        self._frame_seq += 1
                    self.state.connected = True
                    self.state.error = None
                    self.state.fps = fps
                    self.state.inference_ms = inference_ms
                    self.state.person_count = metrics["person_count"]
                    self.state.total_objects = metrics["total_objects"]
                    self.state.object_counts = metrics["object_counts"]
                    self.state.zone_count = metrics["zone_count"]
                    self.state.count_in = metrics["count_in"]
                    self.state.count_out = metrics["count_out"]
                    self.state.active_tracks = metrics["active_tracks"]
                    self.state.occupancy_rate = occ_rate
                    self.state.last_frame_at = now_iso
                    self.state.model_name = model_name
                    self.state.detection_mode = detection_mode

                interval = float(settings.get("event_interval_seconds", 2.0))
                if time.monotonic() - last_db_write >= interval:
                    self.db.insert_event(
                        camera_id=self.camera_id,
                        detection_mode=detection_mode,
                        person_count=metrics["person_count"],
                        total_objects=metrics["total_objects"],
                        object_counts=metrics["object_counts"],
                        zone_count=metrics["zone_count"],
                        count_in=metrics["count_in"],
                        count_out=metrics["count_out"],
                        active_tracks=metrics["active_tracks"],
                        occupancy_rate=occ_rate,
                        fps=fps,
                        inference_ms=inference_ms,
                        stream_ok=True,
                        model_name=model_name,
                        observed_at=now_iso,
                    )
                    last_db_write = time.monotonic()
        finally:
            if self._source is not None:
                self._source.close()
                self._source = None
            with self._lock:
                self.state.running = False
                self.state.connected = False


class WorkerManager:
    """Coordinate all active CameraWorker instances."""

    def __init__(self, config_store: ConfigStore, db: EventDatabase) -> None:
        self.config_store = config_store
        self.db = db
        self.model_pool = ModelPool()
        self._lock = threading.RLock()
        self._workers: dict[str, CameraWorker] = {}

    def start_camera(self, camera_id: str) -> dict[str, Any]:
        cam = self.config_store.get_camera(camera_id, include_secrets=True)
        if cam is None:
            raise KeyError(f"Kamera tidak ditemukan: {camera_id}")
        with self._lock:
            existing = self._workers.get(camera_id)
            if existing is not None:
                existing.stop()
            worker = CameraWorker(cam, self.config_store, self.db, self.model_pool)
            self._workers[camera_id] = worker
            worker.start()
            return worker.get_state()

    def stop_camera(self, camera_id: str) -> dict[str, Any]:
        with self._lock:
            worker = self._workers.pop(camera_id, None)
            if worker is not None:
                worker.stop()
                return worker.get_state()
            return CameraRuntimeState(camera_id=camera_id).to_dict()

    def start_enabled(self) -> list[dict[str, Any]]:
        results = []
        for cam in self.config_store.list_cameras(include_secrets=True):
            if cam.get("enabled"):
                results.append(self.start_camera(cam["camera_id"]))
        return results

    def stop_all(self) -> None:
        with self._lock:
            for worker in list(self._workers.values()):
                worker.stop()
            self._workers.clear()

    def get_state(self, camera_id: str) -> dict[str, Any]:
        with self._lock:
            worker = self._workers.get(camera_id)
            if worker is not None:
                return worker.get_state()
        return CameraRuntimeState(camera_id=camera_id).to_dict()

    def status_all(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            return {cid: w.get_state() for cid, w in self._workers.items()}

    def get_latest_jpeg(self, camera_id: str) -> tuple[bytes | None, int]:
        with self._lock:
            worker = self._workers.get(camera_id)
        if worker is None:
            return None, 0
        return worker.snapshot_jpeg()
