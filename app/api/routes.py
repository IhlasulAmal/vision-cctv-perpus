"""ASGI REST API & MJPEG live streaming routes for CCTV Vision."""
from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse, Response, StreamingResponse
from starlette.routing import Route

from app.storage.config_store import ConfigStore
from app.storage.db import EventDatabase, utc_now
from app.vision.ingestion import fetch_raw_jpeg, test_camera_source
from app.vision.worker import WorkerManager


def _error(message: str, status: int = 400, code: str = "BAD_REQUEST") -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


def build_routes(config_store: ConfigStore, db: EventDatabase, workers: WorkerManager) -> list[Route]:
    raw_cache: dict[str, tuple[float, bytes]] = {}

    async def root_redirect(_: Request) -> RedirectResponse:
        return RedirectResponse(url="/login.html")

    async def health(_: Request) -> JSONResponse:
        settings = config_store.get_settings()
        cameras = config_store.list_cameras()
        statuses = workers.status_all()
        running = sum(1 for s in statuses.values() if s.get("running"))
        connected = sum(1 for s in statuses.values() if s.get("connected"))
        return JSONResponse(
            {
                "status": "ok",
                "timestamp": utc_now(),
                "model": settings.get("model"),
                "detection_mode": settings.get("detection_mode"),
                "total_cameras": len(cameras),
                "running_workers": running,
                "connected_cameras": connected,
            }
        )

    def _merge_cameras() -> list[dict[str, Any]]:
        cameras = config_store.list_cameras()
        latest_db = db.latest_by_camera()
        runtime_map = workers.status_all()
        merged = []
        for cam in cameras:
            cid = cam["camera_id"]
            rt = runtime_map.get(cid) or workers.get_state(cid)
            obs = latest_db.get(cid)
            merged.append(
                {
                    **cam,
                    "runtime": rt,
                    "latest_event": obs,
                }
            )
        return merged

    async def overview(_: Request) -> JSONResponse:
        cameras = _merge_cameras()
        settings = config_store.get_settings()
        total_people = sum(
            (c["runtime"]["person_count"] if c["runtime"]["connected"] else (c["latest_event"] or {}).get("person_count", 0))
            for c in cameras
        )
        total_objects = sum(
            (c["runtime"]["total_objects"] if c["runtime"]["connected"] else (c["latest_event"] or {}).get("total_objects", 0))
            for c in cameras
        )
        running_workers = sum(1 for c in cameras if c["runtime"]["running"])
        connected_cameras = sum(1 for c in cameras if c["runtime"]["connected"])
        recent_events = db.query_events(limit=25)
        summary = db.analytics_summary(hours=24)
        return JSONResponse(
            {
                "generated_at": utc_now(),
                "settings": settings,
                "kpi": {
                    "total_cameras": len(cameras),
                    "running_workers": running_workers,
                    "connected_cameras": connected_cameras,
                    "total_people": total_people,
                    "total_objects": total_objects,
                },
                "cameras": cameras,
                "recent_events": recent_events,
                "analytics_24h": summary,
            }
        )

    async def list_cameras(_: Request) -> JSONResponse:
        return JSONResponse({"cameras": _merge_cameras()})

    async def upsert_camera(request: Request) -> JSONResponse:
        try:
            payload = await request.json()
        except json.JSONDecodeError:
            return _error("Body JSON tidak valid")
        if not isinstance(payload, dict):
            return _error("Body harus berupa JSON object")
        try:
            saved = config_store.upsert_camera(payload)
        except ValueError as exc:
            return _error(str(exc))
        cid = saved["camera_id"]
        if saved.get("enabled") and not workers.get_state(cid).get("running"):
            workers.start_camera(cid)
        return JSONResponse({"camera": saved, "runtime": workers.get_state(cid)})

    async def delete_camera(request: Request) -> JSONResponse:
        cid = request.path_params["camera_id"]
        workers.stop_camera(cid)
        deleted = config_store.delete_camera(cid)
        if not deleted:
            return _error(f"Kamera tidak ditemukan: {cid}", status=404, code="NOT_FOUND")
        return JSONResponse({"deleted": True, "camera_id": cid})

    async def test_camera(request: Request) -> JSONResponse:
        cid = request.path_params["camera_id"]
        body: dict[str, Any] = {}
        try:
            raw = await request.body()
            if raw:
                body = json.loads(raw)
        except json.JSONDecodeError:
            return _error("Body JSON tidak valid")
        cam = config_store.get_camera(cid, include_secrets=True)
        if body:
            merged = dict(cam or {})
            merged.update(body)
            if cam and isinstance(body.get("source_config"), dict):
                src = dict(cam.get("source_config") or {})
                src.update(body["source_config"])
                if not body["source_config"].get("password"):
                    src["password"] = (cam.get("source_config") or {}).get("password", "")
                merged["source_config"] = src
            cam = merged
        if cam is None:
            return _error(f"Kamera tidak ditemukan: {cid}", status=404, code="NOT_FOUND")
        result = await asyncio.to_thread(test_camera_source, cam)
        return JSONResponse(result)

    async def start_camera(request: Request) -> JSONResponse:
        cid = request.path_params["camera_id"]
        try:
            state = workers.start_camera(cid)
            return JSONResponse({"runtime": state})
        except KeyError as exc:
            return _error(str(exc), status=404, code="NOT_FOUND")

    async def stop_camera(request: Request) -> JSONResponse:
        cid = request.path_params["camera_id"]
        state = workers.stop_camera(cid)
        return JSONResponse({"runtime": state})

    async def camera_snapshot(request: Request) -> Response:
        cid = request.path_params["camera_id"]
        jpg, _ = workers.get_latest_jpeg(cid)
        if jpg is None:
            return _error("Snapshot belum tersedia (kamera belum berjalan atau belum ada frame)", status=404, code="NO_FRAME")
        return Response(
            content=jpg,
            media_type="image/jpeg",
            headers={"Cache-Control": "no-store, max-age=0"},
        )

    async def camera_raw_snapshot(request: Request) -> Response:
        cid = request.path_params["camera_id"]
        cam = config_store.get_camera(cid, include_secrets=True)
        if cam is None:
            return _error(f"Kamera tidak ditemukan: {cid}", status=404, code="NOT_FOUND")
        now = time.monotonic()
        cached = raw_cache.get(cid)
        if cached and (now - cached[0]) < 3.0:
            jpg = cached[1]
        else:
            try:
                jpg = await asyncio.to_thread(fetch_raw_jpeg, cam)
                raw_cache[cid] = (now, jpg)
            except Exception as exc:
                return _error(str(exc), status=502, code="SOURCE_UNAVAILABLE")
        return Response(
            content=jpg,
            media_type="image/jpeg",
            headers={"Cache-Control": "no-store, max-age=0"},
        )

    async def camera_stream(request: Request) -> Response:
        cid = request.path_params["camera_id"]
        if config_store.get_camera(cid) is None:
            return _error(f"Kamera tidak ditemukan: {cid}", status=404, code="NOT_FOUND")

        async def mjpeg_generator():
            last_seq = -1
            while True:
                if await request.is_disconnected():
                    break
                jpg, seq = workers.get_latest_jpeg(cid)
                if jpg is not None and seq != last_seq:
                    last_seq = seq
                    yield (
                        b"--frame\r\n"
                        b"Content-Type: image/jpeg\r\n"
                        + f"Content-Length: {len(jpg)}\r\n\r\n".encode("ascii")
                        + jpg
                        + b"\r\n"
                    )
                await asyncio.sleep(0.08)

        return StreamingResponse(
            mjpeg_generator(),
            media_type="multipart/x-mixed-replace; boundary=frame",
            headers={"Cache-Control": "no-store, max-age=0"},
        )

    async def get_settings(_: Request) -> JSONResponse:
        return JSONResponse(config_store.get_settings())

    async def update_settings(request: Request) -> JSONResponse:
        try:
            payload = await request.json()
        except json.JSONDecodeError:
            return _error("Body JSON tidak valid")
        if not isinstance(payload, dict):
            return _error("Body harus berupa JSON object")
        try:
            updated = config_store.update_settings(payload)
            return JSONResponse(updated)
        except ValueError as exc:
            return _error(str(exc))

    async def analytics(request: Request) -> JSONResponse:
        camera_id = request.query_params.get("camera_id") or None
        try:
            hours = int(request.query_params.get("hours", "24"))
            limit = int(request.query_params.get("limit", "100"))
        except ValueError:
            return _error("Parameter hours dan limit harus integer")
        summary = db.analytics_summary(camera_id=camera_id, hours=hours)
        events = db.query_events(camera_id=camera_id, limit=limit)
        return JSONResponse({"summary": summary, "events": events})

    async def runtime_start_all(_: Request) -> JSONResponse:
        started = workers.start_enabled()
        return JSONResponse({"started": started})

    async def runtime_stop_all(_: Request) -> JSONResponse:
        workers.stop_all()
        return JSONResponse({"stopped": True})

    return [
        Route("/", root_redirect, methods=["GET"]),
        Route("/api/v1/health", health, methods=["GET"]),
        Route("/api/v1/overview", overview, methods=["GET"]),
        Route("/api/v1/cameras", list_cameras, methods=["GET"]),
        Route("/api/v1/cameras", upsert_camera, methods=["POST"]),
        Route("/api/v1/cameras/{camera_id}", delete_camera, methods=["DELETE"]),
        Route("/api/v1/cameras/{camera_id}/test", test_camera, methods=["POST"]),
        Route("/api/v1/cameras/{camera_id}/start", start_camera, methods=["POST"]),
        Route("/api/v1/cameras/{camera_id}/stop", stop_camera, methods=["POST"]),
        Route("/api/v1/cameras/{camera_id}/snapshot", camera_snapshot, methods=["GET"]),
        Route("/api/v1/cameras/{camera_id}/raw-snapshot", camera_raw_snapshot, methods=["GET"]),
        Route("/api/v1/cameras/{camera_id}/stream", camera_stream, methods=["GET"]),
        Route("/api/v1/settings", get_settings, methods=["GET"]),
        Route("/api/v1/settings", update_settings, methods=["PUT", "POST"]),
        Route("/api/v1/analytics", analytics, methods=["GET"]),
        Route("/api/v1/runtime/start-all", runtime_start_all, methods=["POST"]),
        Route("/api/v1/runtime/stop-all", runtime_stop_all, methods=["POST"]),
    ]
