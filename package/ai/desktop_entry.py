#!/usr/bin/env python
"""Frozen entry point for the optional desktop AI sidecar."""

import argparse
import json
import multiprocessing
import os
import signal
import threading
import time


def _watch_parent(parent_pid: int) -> None:
    import psutil

    while True:
        time.sleep(2)
        if not psutil.pid_exists(parent_pid):
            os.kill(os.getpid(), signal.SIGTERM)
            return


def main() -> None:
    # InsightFace imports matplotlib through its optional face3d visualisation
    # package even when TrailSnap only uses FaceAnalysis. Force a headless
    # backend so the desktop bundle does not require tkinter or open a window.
    os.environ.setdefault("MPLBACKEND", "Agg")

    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int)
    parser.add_argument("--parent-pid", type=int)
    parser.add_argument("--self-check", action="store_true")
    parser.add_argument("--startup-check", action="store_true")
    parser.add_argument("--device-check", metavar="REPORT_PATH")
    args = parser.parse_args()

    if args.device_check:
        from pathlib import Path
        from app.services.desktop_device import desktop_device
        try:
            result = desktop_device()
        except Exception as error:
            result = {"backend": None, "error": str(error)}
        Path(args.device_check).write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
        raise SystemExit(1 if result.get("error") else 0)

    if args.self_check:
        from desktop_app import app

        paths = set(app.openapi()["paths"])
        required = {
            "/face/face-recognition",
            "/ocr/predict",
            "/tickets/predict",
            "/classification/",
            "/embedding/text",
            "/embedding/image",
            "/embedding/score",
            "/photo/analyze",
            "/v1/{path}",
            "/ai/models",
        }
        missing = sorted(required - paths)
        if missing:
            raise SystemExit(f"Desktop AI self-check failed; missing routes: {missing}")
        print(json.dumps({"status": "ok", "routes": len(paths)}))
        return

    if args.startup_check:
        # Exercise the real FastAPI lifespan without downloading gigabytes of
        # model data. This catches frozen-runtime startup failures that the
        # route-only self-check cannot see.
        os.environ["TS_AI_SKIP_AUTO_DOWNLOAD"] = "1"
        # Importing FaceAnalysis covers InsightFace's transitive imports,
        # including matplotlib, without constructing or downloading a model.
        from insightface.app import FaceAnalysis  # noqa: F401
        from app.services.embedding_service import verify_embedding_preprocessors
        from fastapi.testclient import TestClient
        from desktop_app import app

        verify_embedding_preprocessors()
        with TestClient(app) as client:
            response = client.get("/health-check")
            response.raise_for_status()
        return

    if args.port is None:
        parser.error("--port is required unless --self-check is used")
    if args.parent_pid:
        threading.Thread(target=_watch_parent, args=(args.parent_pid,), daemon=True).start()

    import uvicorn
    from desktop_app import app

    uvicorn.run(app, host="127.0.0.1", port=args.port, access_log=False, log_config=None)


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
