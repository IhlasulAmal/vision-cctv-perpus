"""Multi-source CCTV ingestion adapters: Direct/USB, RTSP, and HTTP Snapshot."""
from __future__ import annotations

import os
import re
import threading
import time
from abc import ABC, abstractmethod
from typing import Any
from urllib.parse import quote, urlparse, urlunparse

import cv2
import numpy as np
import requests
from requests.auth import HTTPBasicAuth, HTTPDigestAuth


def _inject_rtsp_credentials(url: str, username: str, password: str) -> str:
    if not username and not password:
        return url
    parsed = urlparse(url)
    if parsed.username or parsed.password:
        return url
    user_enc = quote(username, safe="")
    pass_enc = quote(password, safe="")
    netloc = f"{user_enc}:{pass_enc}@{parsed.hostname or ''}"
    if parsed.port:
        netloc = f"{netloc}:{parsed.port}"
    return urlunparse(parsed._replace(netloc=netloc))


def redact_url(url: str) -> str:
    return re.sub(r"(://[^:/]+:)[^@]+(@)", r"\1***\2", str(url))


class FrameSource(ABC):
    """Abstract latest-frame video/image source."""

    @abstractmethod
    def open(self) -> None:
        """Initialize the underlying capture or session."""

    @abstractmethod
    def read(self) -> tuple[bool, np.ndarray | None, str | None]:
        """Return (ok, bgr_frame, error_message)."""

    @abstractmethod
    def close(self) -> None:
        """Release all resources."""


class DirectSource(FrameSource):
    """Direct camera / capture card via cable (device index) or local video file."""

    def __init__(self, device_index: str = "0") -> None:
        self.raw_target = str(device_index).strip() or "0"
        self.target: int | str = int(self.raw_target) if self.raw_target.isdigit() else self.raw_target
        self._cap: cv2.VideoCapture | None = None

    def open(self) -> None:
        self._cap = cv2.VideoCapture(self.target)
        if not self._cap.isOpened():
            self.close()
            raise RuntimeError(f"Kamera direct/kabel ({self.raw_target}) gagal dibuka")
        self._cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

    def read(self) -> tuple[bool, np.ndarray | None, str | None]:
        if self._cap is None or not self._cap.isOpened():
            return False, None, "Kamera direct belum terbuka"
        ok, frame = self._cap.read()
        if not ok or frame is None:
            if isinstance(self.target, str):
                # Loop local video file for continuous testing
                self._cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                ok, frame = self._cap.read()
            if not ok or frame is None:
                return False, None, "Gagal membaca frame dari kamera direct"
        return True, frame, None

    def close(self) -> None:
        if self._cap is not None:
            self._cap.release()
            self._cap = None


class RTSPSource(FrameSource):
    """RTSP stream with background latest-frame reader to prevent buffer lag."""

    def __init__(self, url: str, transport: str = "tcp", username: str = "", password: str = "") -> None:
        user = username or os.getenv("CCTV_USERNAME", "")
        pwd = password or os.getenv("CCTV_PASSWORD", "")
        self.url = _inject_rtsp_credentials(url.strip(), user, pwd)
        self.transport = transport.lower() if transport.lower() in {"tcp", "udp"} else "tcp"
        self._cap: cv2.VideoCapture | None = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._latest: np.ndarray | None = None
        self._error: str | None = None

    def open(self) -> None:
        os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = f"rtsp_transport;{self.transport}|stimeout;10000000"
        self._cap = cv2.VideoCapture(self.url, cv2.CAP_FFMPEG)
        self._cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        if not self._cap.isOpened():
            self.close()
            raise RuntimeError(f"RTSP gagal dibuka ({redact_url(self.url)})")
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        while not self._stop.is_set() and self._cap is not None:
            ok, frame = self._cap.read()
            if not ok or frame is None:
                with self._lock:
                    self._error = "Frame RTSP gagal dibaca"
                time.sleep(0.2)
                continue
            with self._lock:
                self._latest = frame
                self._error = None

    def read(self) -> tuple[bool, np.ndarray | None, str | None]:
        with self._lock:
            if self._latest is None:
                return False, None, self._error or "Menunggu frame RTSP..."
            return True, self._latest.copy(), None

    def close(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None
        if self._cap is not None:
            self._cap.release()
            self._cap = None


class SnapshotSource(FrameSource):
    """HTTP/HTTPS snapshot polling from external NVR or another CCTV system."""

    def __init__(
        self,
        url: str,
        poll_interval: float = 2.0,
        auth_type: str = "basic",
        username: str = "",
        password: str = "",
    ) -> None:
        self.url = url.strip()
        self.poll_interval = max(0.2, float(poll_interval))
        self.auth_type = auth_type.lower()
        self.username = username or os.getenv("CCTV_USERNAME", "")
        self.password = password or os.getenv("CCTV_PASSWORD", "")
        self._session: requests.Session | None = None
        self._last_fetch = 0.0
        self._failures = 0

    def open(self) -> None:
        if not self.url.lower().startswith(("http://", "https://")):
            raise RuntimeError("URL snapshot harus diawali http:// atau https://")
        self._session = requests.Session()
        if self.username or self.password:
            if self.auth_type == "digest":
                self._session.auth = HTTPDigestAuth(self.username, self.password)
            else:
                self._session.auth = HTTPBasicAuth(self.username, self.password)

    def read(self) -> tuple[bool, np.ndarray | None, str | None]:
        if self._session is None:
            return False, None, "Session snapshot belum dibuka"
        elapsed = time.perf_counter() - self._last_fetch
        if elapsed < self.poll_interval:
            time.sleep(self.poll_interval - elapsed)
        self._last_fetch = time.perf_counter()
        try:
            resp = self._session.get(self.url, params={"t": int(time.time() * 1000)}, timeout=10)
            resp.raise_for_status()
            ctype = resp.headers.get("content-type", "").lower()
            if ctype and not ctype.startswith("image/"):
                return False, None, f"Response bukan gambar (Content-Type: {ctype})"
            arr = np.frombuffer(resp.content, dtype=np.uint8)
            frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if frame is None:
                return False, None, "Gambar snapshot gagal didecode"
            self._failures = 0
            return True, frame, None
        except requests.HTTPError as exc:
            status = exc.response.status_code if exc.response is not None else "HTTP"
            self._failures += 1
            return False, None, f"Snapshot HTTP error: {status}"
        except requests.RequestException as exc:
            self._failures += 1
            delay = min(15, 2 ** min(4, self._failures - 1))
            time.sleep(delay)
            return False, None, f"Snapshot gagal diakses: {type(exc).__name__}"

    def close(self) -> None:
        if self._session is not None:
            self._session.close()
            self._session = None


def create_source(camera: dict[str, Any]) -> FrameSource:
    source_type = str(camera.get("source_type", "direct")).lower()
    cfg = camera.get("source_config") or {}
    if source_type == "direct":
        return DirectSource(device_index=str(cfg.get("device_index", "0")))
    if source_type == "rtsp":
        return RTSPSource(
            url=str(cfg.get("url", "")),
            transport=str(cfg.get("transport", "tcp")),
            username=str(cfg.get("username", "")),
            password=str(cfg.get("password", "")),
        )
    if source_type == "snapshot":
        return SnapshotSource(
            url=str(cfg.get("url", "")),
            poll_interval=float(cfg.get("poll_interval", 2.0)),
            auth_type=str(cfg.get("auth_type", "basic")),
            username=str(cfg.get("username", "")),
            password=str(cfg.get("password", "")),
        )
    raise ValueError(f"Tipe sumber tidak dikenal: {source_type}")


def test_camera_source(camera: dict[str, Any]) -> dict[str, Any]:
    """Attempt to open the source and read a single frame."""
    source = create_source(camera)
    try:
        source.open()
        deadline = time.perf_counter() + 4.0
        while time.perf_counter() < deadline:
            ok, frame, err = source.read()
            if ok and frame is not None:
                h, w = frame.shape[:2]
                return {"ok": True, "message": f"Koneksi berhasil ({w}x{h})", "width": w, "height": h}
            if camera.get("source_type") != "rtsp":
                return {"ok": False, "message": err or "Gagal membaca frame"}
            time.sleep(0.15)
        return {"ok": False, "message": "Timeout menunggu frame pertama"}
    except Exception as exc:
        return {"ok": False, "message": str(exc)}
    finally:
        source.close()


def fetch_raw_jpeg(camera: dict[str, Any]) -> bytes:
    """Capture a single raw JPEG frame from a camera source without running YOLO."""
    source = create_source(camera)
    try:
        source.open()
        deadline = time.perf_counter() + 4.0
        while time.perf_counter() < deadline:
            ok, frame, err = source.read()
            if ok and frame is not None:
                enc_ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
                if not enc_ok:
                    raise RuntimeError("Gagal encode frame ke JPEG")
                return buf.tobytes()
            if camera.get("source_type") != "rtsp":
                raise RuntimeError(err or "Gagal membaca frame")
            time.sleep(0.15)
        raise RuntimeError("Timeout menunggu frame pertama")
    finally:
        source.close()
