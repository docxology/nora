#!/bin/sh

BASE_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
OUTPUT_DIR="${SKILL_OUTPUT_DIR:-/tmp/nora/observations}"
LABEL="${SKILL_LABEL:-scene}"
MODEL_PATH="${SKILL_MODEL_PATH:-/root/models/yolov8n_coco_320.cvimodel}"
THRESHOLD="${SKILL_THRESHOLD:-0.5}"
TS="$(date +%Y%m%d_%H%M%S)_$$"
SAFE_LABEL="$(printf '%s' "$LABEL" | tr -c 'A-Za-z0-9_-' '_')"
IMAGE_PATH="${OUTPUT_DIR}/${SAFE_LABEL}_${TS}.jpg"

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

# Validate the requested output directory against explicit configured/legacy
# capture roots. The child trusted roots are built only from those approved
# roots (never from dirname of an untrusted path).
CHILD_TRUSTED_ROOTS=$(python3 - "$OUTPUT_DIR" <<'PY'
import json
import os
import sys
import tempfile

raw = sys.argv[1]
LEGACY_DIRS = ("/tmp/observations",)


def fail(message):
    print(json.dumps({"status": "error", "message": message, "output_dir": raw}))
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
    raw_roots.extend(LEGACY_DIRS)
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
    fail("output_dir must be a non-empty single-line path")
if not os.path.isabs(raw) or ".." in raw.split("/"):
    fail("output_dir must be an absolute path without '..'")

roots = approved_roots()
try:
    real = os.path.realpath(raw)
except OSError as exc:
    fail(f"could not resolve output_dir: {exc}")

allowed = False
for root in roots:
    try:
        if os.path.commonpath([real, root]) == root:
            allowed = True
            break
    except ValueError:
        continue
if not allowed:
    fail("output_dir is outside allowed capture roots")
if os.path.islink(raw) or (os.path.exists(real) and not os.path.isdir(real)):
    fail("output_dir must be a directory and not a symlink")
print(os.pathsep.join(roots))
PY
) || {
    if [ -n "$CHILD_TRUSTED_ROOTS" ]; then
        printf '%s\n' "$CHILD_TRUSTED_ROOTS"
    else
        fail "output_dir validation failed"
    fi
    exit 1
}

mkdir -p "$OUTPUT_DIR" || fail "could not create output directory"

TEMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/observe_scene.XXXXXX")" || fail "could not create temporary directory"
chmod 700 "$TEMP_DIR" 2>/dev/null || true
CAPTURE_JSON="$(mktemp "$TEMP_DIR/capture.XXXXXX")" || fail "could not create temporary capture file"
YOLO_JSON="$(mktemp "$TEMP_DIR/yolo.XXXXXX")" || fail "could not create temporary yolo file"
COLOR_JSON="$(mktemp "$TEMP_DIR/color.XXXXXX")" || fail "could not create temporary color file"
chmod 600 "$CAPTURE_JSON" "$YOLO_JSON" "$COLOR_JSON" 2>/dev/null || true

CAPTURE_PAYLOAD=$(python3 - "$IMAGE_PATH" <<'PY'
import json
import sys
print(json.dumps({"output_path": sys.argv[1]}))
PY
) || fail "could not build capture payload"
printf '%s' "$CAPTURE_PAYLOAD" | NORA_TRUSTED_ROOTS="$CHILD_TRUSTED_ROOTS" python3 "$BASE_DIR/../capture_image/run.py" > "$CAPTURE_JSON" 2>&1
CAPTURE_STATUS=$?

if [ "$CAPTURE_STATUS" -eq 0 ] && python3 - "$CAPTURE_JSON" <<'PY'
import json
import sys
raw = open(sys.argv[1], errors="ignore").read()
start, end = raw.find("{"), raw.rfind("}")
if start < 0 or end <= start:
    sys.exit(1)
try:
    data = json.loads(raw[start:end + 1])
except Exception:
    sys.exit(1)
sys.exit(0 if isinstance(data, dict) and data.get("status") == "success" else 1)
PY
then
    YOLO_PAYLOAD=$(python3 - "$IMAGE_PATH" "$MODEL_PATH" "$THRESHOLD" <<'PY'
import json
import sys
print(json.dumps({
    "image_path": sys.argv[1],
    "model_path": sys.argv[2],
    "threshold": float(sys.argv[3]),
}))
PY
) || fail "could not build YOLO payload"
    printf '%s' "$YOLO_PAYLOAD" | "$BASE_DIR/../run_yolo/run.sh" > "$YOLO_JSON" 2>&1
    if [ -f "$BASE_DIR/../agri_color_index/run.py" ]; then
        COLOR_PAYLOAD=$(python3 - "$IMAGE_PATH" <<'PY'
import json
import sys
print(json.dumps({"image_path": sys.argv[1]}))
PY
) || fail "could not build color payload"
        printf '%s' "$COLOR_PAYLOAD" | python3 "$BASE_DIR/../agri_color_index/run.py" > "$COLOR_JSON" 2>&1
    else
        printf '{"status":"skipped","message":"agri_color_index unavailable"}' > "$COLOR_JSON"
    fi
else
    printf '{"status":"skipped","message":"capture failed"}' > "$YOLO_JSON"
    printf '{"status":"skipped","message":"capture failed"}' > "$COLOR_JSON"
fi

python3 - "$CAPTURE_JSON" "$YOLO_JSON" "$COLOR_JSON" "$IMAGE_PATH" "$LABEL" <<'PY'
import json
import sys
import time


def load(path):
    try:
        raw = open(path, errors="ignore").read()
        start = raw.find("{")
        end = raw.rfind("}")
        if start >= 0 and end > start:
            try:
                value = json.loads(raw[start:end + 1])
                if isinstance(value, dict):
                    return value
            except Exception:
                pass
        return {"status": "error", "message": raw[-400:]}
    except Exception as exc:
        return {"status": "error", "message": str(exc)}


capture = load(sys.argv[1])
yolo = load(sys.argv[2])
color = load(sys.argv[3])
capture_ok = capture.get("status") == "success"
yolo_ok = yolo.get("status") == "success"
if capture_ok and yolo_ok:
    status = "success"
elif capture_ok:
    status = "partial"
else:
    status = "error"
print(json.dumps({
    "status": status,
    "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    "label": sys.argv[5],
    "image_path": sys.argv[4],
    "capture": capture,
    "yolo": yolo,
    "color": color,
    "object_count": yolo.get("count", 0) if isinstance(yolo, dict) else 0
}))
sys.exit(0 if status == "success" else 1)
PY
