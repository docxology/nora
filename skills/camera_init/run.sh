#!/bin/sh
# camera_init/run.sh — Initialize CSI camera sensor
# Environment inputs: SKILL_METHOD (auto|sensor_test|manual)
exec python3 - <<'PY'
import json
import os
import subprocess
import sys
import time

METHOD = os.environ.get("SKILL_METHOD", "auto")


def emit(payload, code):
    print(json.dumps(payload))
    sys.exit(code)


def sensor_bound():
    try:
        with open("/proc/cvitek/vi", errors="ignore") as handle:
            return "DevID" in handle.read()
    except OSError:
        return False


def video_device():
    return "/dev/video0" if os.path.exists("/dev/video0") else "none"


def success(method_used):
    emit({
        "sensor_bound": True,
        "video_device": video_device(),
        "method_used": method_used,
        "status": "ok",
    }, 0)


if METHOD not in ("auto", "sensor_test", "manual"):
    emit({
        "sensor_bound": False,
        "video_device": video_device(),
        "method_used": METHOD,
        "status": "error",
        "error": "method must be auto, sensor_test or manual",
    }, 1)

if sensor_bound():
    success("already_bound")

if METHOD in ("auto", "sensor_test"):
    for path in ("/root/sensor_test", "/usr/bin/sensor_test", "/opt/bin/sensor_test"):
        if os.path.isfile(path) and os.access(path, os.X_OK):
            try:
                subprocess.run([path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
            except Exception:
                pass
            time.sleep(1)
            if sensor_bound():
                success("sensor_test")
            break

time.sleep(2)
if sensor_bound():
    success("delayed_check")

emit({
    "sensor_bound": False,
    "video_device": video_device(),
    "method_used": METHOD,
    "status": "error",
    "error": "sensor_test binary not found or sensor init failed",
}, 1)
PY
