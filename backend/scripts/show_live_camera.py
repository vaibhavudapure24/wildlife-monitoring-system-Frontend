#!/usr/bin/env python3
"""
Desktop OpenCV live camera preview window reading the annotated MJPEG stream
from the running FastAPI backend (`GET /live?camera_id=usb_0`) without locking `/dev/video0`.
Press 'q' or ESC in the window to close.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
import urllib.request

import cv2
import numpy as np


def wait_for_backend(health_url: str, timeout_sec: float = 25.0) -> bool:
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(health_url, timeout=2.0) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(0.5)
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Live Laptop Camera Window (AI Wildlife Backend)")
    parser.add_argument("--api-url", default=os.getenv("WILDLIFE_API_URL", "http://127.0.0.1:8000"))
    parser.add_argument("--camera-id", default=os.getenv("WILDLIFE_CAMERA_ID", "usb_0"))
    parser.add_argument("--api-key", default=os.getenv("API_SECRET_KEY", ""))
    args = parser.parse_args()

    base = args.api_url.rstrip("/")
    health_url = f"{base}/health"
    stream_url = f"{base}/live?camera_id={args.camera_id}&api_key={args.api_key}"

    print(f"[CAM-VIEW] Waiting for backend at {health_url}...")
    if not wait_for_backend(health_url, timeout_sec=30.0):
        print("[CAM-VIEW] Error: backend did not respond on /health within 30s.", file=sys.stderr)
        return 1

    print(f"[CAM-VIEW] Connecting to live annotated stream: {stream_url}")
    window_title = f"AI Wildlife Monitor - Laptop Camera ({args.camera_id})"
    cv2.namedWindow(window_title, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(window_title, 960, 640)

    while True:
        try:
            req = urllib.request.Request(stream_url, headers={"Accept": "multipart/x-mixed-replace"})
            with urllib.request.urlopen(req, timeout=15.0) as resp:
                buf = b""
                while True:
                    chunk = resp.read(8192)
                    if not chunk:
                        break
                    buf += chunk
                    start = buf.find(b"\xff\xd8")
                    end = buf.find(b"\xff\xd9", start + 2) if start != -1 else -1
                    if start != -1 and end != -1:
                        jpg = buf[start : end + 2]
                        buf = buf[end + 2 :]
                        arr = np.frombuffer(jpg, dtype=np.uint8)
                        frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
                        if frame is not None:
                            cv2.imshow(window_title, frame)
                        key = cv2.waitKey(1) & 0xFF
                        if key in (ord("q"), 27):
                            cv2.destroyAllWindows()
                            return 0
        except KeyboardInterrupt:
            break
        except Exception as exc:
            print(f"[CAM-VIEW] Stream reconnect ({exc})...", file=sys.stderr)
            if (cv2.waitKey(500) & 0xFF) in (ord("q"), 27):
                break

    cv2.destroyAllWindows()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
