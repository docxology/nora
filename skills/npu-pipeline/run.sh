#!/bin/sh
# npu-pipeline/run.sh — Lean Binary Wrapper (Streaming)
# Usage: SKILL_RTSP_URL=rtsp://... SKILL_MODEL_PATH=/root/models/yolov8n.cvimodel ./run.sh
#
# The executable is fixed and is never selected by caller parameters. Arguments
# are passed directly to the binary (no shell), validated, and the process is
# checked for liveness before reporting success.

set -u

BIN="/usr/bin/npu_pipeline"
URL="${SKILL_RTSP_URL:-rtsp://127.0.0.1:8554/live}"
MODEL="${SKILL_MODEL_PATH:-/root/models/yolov8n.cvimodel}"
MODEL_ROOT="/root/models"

json_error() {
    python3 - "$1" "${2:-}" <<'PY'
import json, sys
payload = {"status": "error", "message": sys.argv[1]}
if len(sys.argv) > 2 and sys.argv[2]:
    payload["log"] = sys.argv[2][-2000:]
print(json.dumps(payload))
PY
}

if [ ! -x "$BIN" ] || [ -L "$BIN" ]; then
    json_error "Hardware pipeline binary not found at $BIN."
    exit 1
fi

exec python3 - "$BIN" "$URL" "$MODEL" "$MODEL_ROOT" <<'PY'
import json
import os
import re
import subprocess
import sys
import tempfile
import time

binary, url, model, model_root = sys.argv[1:5]

def fail(message, log=""):
    payload = {"status": "error", "message": message}
    if log:
        payload["log"] = log[-2000:]
    print(json.dumps(payload))
    raise SystemExit(1)

if not re.fullmatch(r"rtsp://[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]+", url):
    fail("rtsp_url must be a safe rtsp:// URL without whitespace or control characters")
if "\x00" in model or not os.path.isabs(model):
    fail("model_path must be an absolute path under /root/models")

root_real = os.path.realpath(model_root)
model_real = os.path.realpath(model)
try:
    inside = os.path.commonpath([root_real, model_real]) == root_real and model_real != root_real
except ValueError:
    inside = False
if not inside or os.path.islink(model) or not os.path.isfile(model_real):
    fail("model_path must be a regular file under /root/models")
# Reject symlinked path components inside the model root.
relative = os.path.relpath(model_real, root_real)
current = root_real
for part in [p for p in relative.split(os.sep) if p]:
    current = os.path.join(current, part)
    if os.path.islink(current):
        fail("model_path must not contain symlinks")

fd, log_path = tempfile.mkstemp(prefix="npu_pipeline_", suffix=".log")
os.close(fd)
os.chmod(log_path, 0o600)
with open(log_path, "ab") as log_handle:
    try:
        process = subprocess.Popen(
            [binary, url, model_real],
            stdin=subprocess.DEVNULL,
            stdout=log_handle,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            close_fds=True,
        )
    except OSError as exc:
        fail(f"could not start pipeline binary: {exc}")
time.sleep(0.2)
returncode = process.poll()
if returncode is not None:
    try:
        with open(log_path, "r", encoding="utf-8", errors="replace") as handle:
            log = handle.read()
    except OSError:
        log = ""
    try:
        os.unlink(log_path)
    except OSError:
        pass
    fail(f"pipeline binary exited immediately with code {returncode}", log)
print(json.dumps({"status": "running", "pid": process.pid, "url": url}))
PY
