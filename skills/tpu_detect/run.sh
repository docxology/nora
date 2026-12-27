#!/bin/sh
# Set the hardware SDK environment verified for LicheeRV Nano
export LD_LIBRARY_PATH=/root/libs_patch/tpu_sdk_libs:/root/libs_patch/lib:/root/libs_patch/middleware_v2:/root/libs_patch/middleware_v2_3rd:/root/libs_patch:/root/libs_patch/opencv:/lib:/lib64

exec python3 - <<'PY'
import json
import math
import os
import subprocess
import sys

MODEL = os.environ.get("SKILL_MODEL_PATH", "/root/models/yolov8n_coco_320.cvimodel")
IMAGE = os.environ.get("SKILL_IMAGE_PATH", "/tmp/capture.jpg")
THRESH_RAW = os.environ.get("SKILL_THRESHOLD", "0.5")


def emit(payload, code):
    print(json.dumps(payload))
    sys.exit(code)


try:
    threshold = float(THRESH_RAW)
    if not math.isfinite(threshold):
        raise ValueError("non-finite")
except ValueError:
    emit({"status": "error", "message": "SKILL_THRESHOLD must be a finite number", "threshold": THRESH_RAW}, 1)

candidates = [
    "/root/libs_patch/bin/sample_yolov8",
    "/root/libs_patch/bin/cvi_tdl_yolo",
    "/usr/bin/sample_yolov8",
    "/usr/bin/cvi_tdl_yolo",
]
binary = ""
for path in candidates:
    if os.path.isfile(path) and os.access(path, os.X_OK):
        binary = path
        break
if not binary:
    emit({"status": "error", "message": "Native YOLO binary not found in SDK paths"}, 1)

try:
    proc = subprocess.run(
        [binary, MODEL, IMAGE, str(threshold)],
        capture_output=True,
        text=True,
        errors="replace",
        timeout=55,
    )
except Exception as exc:
    emit({"status": "error", "message": f"Native detector could not be run: {exc}", "binary": binary}, 1)

if proc.returncode != 0:
    emit({
        "status": "error",
        "message": "Native detector failed",
        "binary": binary,
        "returncode": proc.returncode,
        "stdout": proc.stdout[-500:],
        "stderr": proc.stderr[-500:],
    }, 1)

raw = proc.stdout.strip()


def parse_json_output(text):
    try:
        value = json.loads(text)
        if isinstance(value, (dict, list)):
            return value
    except Exception:
        pass
    for opener, closer in (("{", "}"), ("[", "]")):
        start = text.find(opener)
        end = text.rfind(closer)
        if start >= 0 and end > start:
            try:
                value = json.loads(text[start:end + 1])
                if isinstance(value, (dict, list)):
                    return value
            except Exception:
                pass
    return None


parsed = parse_json_output(raw)
if parsed is None:
    emit({
        "status": "error",
        "message": "Native detector output was not valid JSON",
        "binary": binary,
        "raw_output": raw[-500:],
    }, 1)

if isinstance(parsed, list):
    payload = {
        "status": "success",
        "detections": parsed,
        "count": len(parsed),
        "backend": "native",
        "binary": binary,
    }
else:
    payload = dict(parsed)
    payload.setdefault("status", "success")
    payload.setdefault("backend", "native")
    payload.setdefault("binary", binary)

code = 1 if payload.get("status") in ("error", "failed", "partial", "partial_success") else 0
emit(payload, code)
PY
