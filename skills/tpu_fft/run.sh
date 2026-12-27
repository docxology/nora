#!/bin/sh
# Template for TPU Math/FFT Skill
# Requires a compiled binary that links libcvimath.so

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"

export LD_LIBRARY_PATH=/root/libs_patch/tpu_sdk_libs:/root/libs_patch/lib:/root/libs_patch/middleware_v2:/root/libs_patch/middleware_v2_3rd:/root/libs_patch:/root/libs_patch/opencv:/lib:/lib64

exec python3 - "$SCRIPT_DIR" <<'PY'
import json
import os
import subprocess
import sys

SCRIPT_DIR = sys.argv[1]
INPUT = os.environ.get("SKILL_INPUT_FILE", "/tmp/signal.raw")
N_RAW = os.environ.get("SKILL_N", "1024")
BINARY = os.path.join(SCRIPT_DIR, "native_fft")


def emit(payload, code):
    print(json.dumps(payload))
    sys.exit(code)


if not (os.path.isfile(BINARY) and os.access(BINARY, os.X_OK)):
    emit({
        "status": "not_implemented",
        "message": "Native FFT binary is not shipped with this skill; compile/install native_fft before using tpu_fft",
        "binary": BINARY,
        "input_file": INPUT,
        "n": N_RAW,
    }, 1)

if not N_RAW.isdigit() or int(N_RAW) <= 0:
    emit({"status": "error", "message": "SKILL_N must be a positive integer", "n": N_RAW}, 1)
if not os.path.isfile(INPUT):
    emit({"status": "error", "message": "input file not found", "input_file": INPUT}, 1)
if not os.access(INPUT, os.R_OK):
    emit({"status": "error", "message": "input file is not readable", "input_file": INPUT}, 1)

try:
    proc = subprocess.run(
        [BINARY, INPUT, str(int(N_RAW))],
        capture_output=True,
        text=True,
        errors="replace",
        timeout=9,
    )
except Exception as exc:
    emit({"status": "error", "message": f"native_fft could not be run: {exc}", "binary": BINARY}, 1)
if proc.returncode != 0:
    emit({
        "status": "error",
        "message": "native_fft failed",
        "returncode": proc.returncode,
        "stdout": proc.stdout[-500:],
        "stderr": proc.stderr[-500:],
    }, 1)

raw = proc.stdout.strip()
try:
    parsed = json.loads(raw)
except Exception:
    emit({"status": "error", "message": "native_fft output was not valid JSON", "raw_output": raw[-500:]}, 1)
if isinstance(parsed, list):
    payload = {"status": "success", "result": parsed}
elif isinstance(parsed, dict):
    payload = dict(parsed)
    payload.setdefault("status", "success")
else:
    emit({"status": "error", "message": "native_fft output was not a JSON object or array"}, 1)
code = 1 if payload.get("status") in ("error", "failed", "partial", "partial_success") else 0
emit(payload, code)
PY
