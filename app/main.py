"""Main ASGI application entrypoint for CCTV Vision."""
from __future__ import annotations

import argparse
import os
import threading
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from dotenv import load_dotenv
from starlette.applications import Starlette
from starlette.routing import Mount
from starlette.staticfiles import StaticFiles

from app.api.routes import build_routes
from app.storage.config_store import ConfigStore
from app.storage.db import EventDatabase
from app.vision.worker import WorkerManager


def create_app(root_dir: Path | None = None, *, auto_start_workers: bool = False) -> Starlette:
    root = Path(root_dir or Path(__file__).resolve().parents[1]).resolve()
    load_dotenv(root / ".env")

    config_store = ConfigStore(root)
    db = EventDatabase(root / "data" / "cctv_vision.db")
    workers = WorkerManager(config_store, db)

    @asynccontextmanager
    async def lifespan(_: Starlette):
        s = config_store.get_settings()
        model_name = str(s.get("model", "yolo11n.pt"))
        model_path = config_store.resolve_model_path(model_name)
        threading.Thread(
            target=workers.model_pool.preload,
            args=(model_path,),
            kwargs={"imgsz": int(s.get("imgsz", 480)), "device": str(s.get("device", "auto"))},
            daemon=True,
        ).start()
        if auto_start_workers:
            workers.start_enabled()
        try:
            yield
        finally:
            workers.stop_all()

    routes = build_routes(config_store, db, workers)
    web_dir = root / "web"
    if web_dir.exists():
        routes.append(Mount("/", app=StaticFiles(directory=str(web_dir), html=True), name="web"))

    app = Starlette(debug=False, routes=routes, lifespan=lifespan)
    app.state.config_store = config_store
    app.state.db = db
    app.state.workers = workers
    return app


def main() -> None:
    parser = argparse.ArgumentParser(description="CCTV Vision Detection & Dashboard Server")
    parser.add_argument("--host", default=os.getenv("APP_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.getenv("APP_PORT", "8080")))
    parser.add_argument("--no-autostart", action="store_true", help="Do not auto-start enabled cameras on boot")
    args = parser.parse_args()

    app = create_app(auto_start_workers=not args.no_autostart)
    print(f"CCTV Vision UI  : http://{args.host}:{args.port}/login.html", flush=True)
    print(f"CCTV Vision API : http://{args.host}:{args.port}/api/v1/health", flush=True)
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
