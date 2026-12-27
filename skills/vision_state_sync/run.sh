#!/bin/sh
# vision_state_sync - current camera -> Maix YOLO skill chain.
# This deliberately avoids v4l2/ffmpeg/direct NPU commands.

BASE_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
SKILLS_DIR="$(dirname "$BASE_DIR")"
IMAGE="${SKILL_IMAGE_PATH:-/tmp/nora/vision_sync.jpg}"
MODEL="${SKILL_MODEL_PATH:-/root/models/yolov8n_coco_320.cvimodel}"
THRESHOLD="${SKILL_THRESHOLD:-0.5}"
FAMILY="${SKILL_MODEL_FAMILY:-auto}"

umask 077
TEMP_DIR=""

cleanup() {
    if [ -n "$TEMP_DIR" ]; then
        rm -rf "$TEMP_DIR"
    fi
}
trap cleanup EXIT

fail() {
    python3 - "$1" <<'PY'
import json
import sys
print(json.dumps({"status": "error", "message": sys.argv[1]}))
PY
    exit 1
}

case "$THRESHOLD" in
    ''|*[!0-9.]*|*.*.*|.)
        fail "threshold must be numeric"
        ;;
esac

if [ ! -f "$SKILLS_DIR/capture_image/run.py" ]; then
    fail "capture_image skill runner missing"
fi
if [ ! -x "$SKILLS_DIR/run_yolo/run.sh" ]; then
    fail "run_yolo skill runner missing"
fi

# Validate the requested capture output against explicit configured/legacy
# capture roots. The child trusted roots are built only from those approved
# roots (never from dirname of an untrusted path).
CHILD_TRUSTED_ROOTS=$(python3 - "$IMAGE" <<'PY'
import json
import os
import sys
import tempfile

raw = sys.argv[1]
LEGACY_FILES = (
    "/tmp/capture.jpg",
    "/tmp/test_photo.jpg",
    "/tmp/test_capture.jpg",
    "/tmp/sync_frame.jpg",
    "/tmp/frame.jpg",
)


def fail(message):
    print(json.dumps({"status": "error", "message": message, "image_path": raw}))
    sys.exit(1)


def split_env(name):
    value = os.environ.get(name, "")
    return [part.strip() for part in value.replace(",", os.pathsep).split(os.pathsep) if part.strip()]


def approved_roots():
    raw_roots = []
    for var in ("NORA_TRUSTED_ROOTS", "NORA_MEDIA_DIRS", "NORA_MEDIA_DIR", "NORA_CAPTURE_DIR"):
        raw_roots.extend(split_env(var))
    state_dir = os.environ.get("NORA_STATE_DIR", "").strip()
    if state_dir:
        raw_roots.append(os.path.join(state_dir, "media"))
    raw_roots.append("/tmp/nora")
    raw_roots.append(os.path.join(tempfile.gettempdir(), "nora"))
    resolved = []
    for root in raw_roots:
        try:
            real = os.path.realpath(root)
        except OSError:
            continue
        if real and real not in resolved:
            resolved.append(real)
    return resolved


if not isinstance(raw, str) or not raw or "\x00" in raw or "\n" in raw or "\r" in raw:
    fail("image_path must be a non-empty single-line path")
if not os.path.isabs(raw) or ".." in raw.split("/"):
    fail("image_path must be an absolute path without '..'")

roots = approved_roots()
try:
    real = os.path.realpath(raw)
except OSError as exc:
    fail(f"could not resolve image_path: {exc}")

legacy = {os.path.realpath(path) for path in LEGACY_FILES}
allowed = real in legacy
if not allowed:
    for root in roots:
        try:
            if os.path.commonpath([real, root]) == root:
                allowed = True
                break
        except ValueError:
            continue
if not allowed:
    fail("image_path is outside allowed capture roots")
if os.path.islink(raw) or os.path.isdir(real):
    fail("image_path must not be a symlink or directory")
print(os.pathsep.join(roots))
PY
) || {
    if [ -n "$CHILD_TRUSTED_ROOTS" ]; then
        printf '%s\n' "$CHILD_TRUSTED_ROOTS"
    else
        fail "image_path validation failed"
    fi
    exit 1
}

TEMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/vision_state_sync.XXXXXX")" || fail "could not create temporary directory"
chmod 700 "$TEMP_DIR" 2>/dev/null || true
CAPTURE_JSON="$(mktemp "$TEMP_DIR/capture.XXXXXX")" || fail "could not create temporary capture file"
YOLO_JSON="$(mktemp "$TEMP_DIR/yolo.XXXXXX")" || fail "could not create temporary yolo file"
chmod 600 "$CAPTURE_JSON" "$YOLO_JSON" 2>/dev/null || true

CAPTURE_PAYLOAD=$(python3 - "$IMAGE" <<'PY'
import json
import sys
print(json.dumps({"output_path": sys.argv[1]}))
PY
) || fail "could not build capture payload"
printf '%s' "$CAPTURE_PAYLOAD" | NORA_TRUSTED_ROOTS="$CHILD_TRUSTED_ROOTS" python3 "$SKILLS_DIR/capture_image/run.py" > "$CAPTURE_JSON" 2>&1
CAPTURE_EXIT=$?

CAPTURE_STATUS=$(python3 - "$CAPTURE_JSON" "$CAPTURE_EXIT" <<'PY'
import json
import sys
raw = open(sys.argv[1], errors="ignore").read()
if int(sys.argv[2]) != 0:
    print("error")
    sys.exit(0)
start, end = raw.find("{"), raw.rfind("}")
if start >= 0 and end > start:
    try:
        print(json.loads(raw[start:end + 1]).get("status", "error"))
    except Exception:
        print("error")
else:
    print("error")
PY
)

if [ "$CAPTURE_STATUS" != "success" ]; then
    python3 - "$CAPTURE_JSON" "$CAPTURE_EXIT" <<'PY'
import json
import sys
raw = open(sys.argv[1], errors="ignore").read()
print(json.dumps({
    "status": "error",
    "stage": "capture",
    "returncode": int(sys.argv[2]),
    "message": raw[-1000:],
}))
PY
    exit 1
fi

YOLO_PAYLOAD=$(python3 - "$IMAGE" "$MODEL" "$THRESHOLD" "$FAMILY" <<'PY'
import json
import sys
print(json.dumps({
    "image_path": sys.argv[1],
    "model_path": sys.argv[2],
    "threshold": float(sys.argv[3]),
    "model_family": sys.argv[4],
    "backend": "maix",
    "capture": False,
}))
PY
) || fail "could not build YOLO payload"
printf '%s' "$YOLO_PAYLOAD" | "$SKILLS_DIR/run_yolo/run.sh" > "$YOLO_JSON" 2>&1
YOLO_EXIT=$?

python3 - "$CAPTURE_JSON" "$YOLO_JSON" "$IMAGE" "$YOLO_EXIT" <<'PY'
import json
import sys


def load(path):
    raw = open(path, errors="ignore").read()
    start, end = raw.find("{"), raw.rfind("}")
    if start >= 0 and end > start:
        try:
            value = json.loads(raw[start:end + 1])
            if isinstance(value, dict):
                return value
        except Exception:
            pass
    return {"status": "error", "message": raw[-1000:]}


capture = load(sys.argv[1])
yolo = load(sys.argv[2])
yolo_exit = int(sys.argv[4])
status = (
    "success"
    if capture.get("status") == "success"
    and yolo_exit == 0
    and yolo.get("status") == "success"
    else "partial"
)
print(json.dumps({
    "status": status,
    "image_path": sys.argv[3],
    "capture": capture,
    "yolo": yolo,
    "object_count": yolo.get("count", 0) if isinstance(yolo, dict) else 0,
}))
sys.exit(0 if status == "success" else 1)
PY
