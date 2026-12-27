#!/bin/sh
BASE_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
SKILLS_DIR="$(dirname "$BASE_DIR")"

MODEL="${SKILL_MODEL_PATH:-/root/models/retinaface_320.cvimodel}"
IMAGE="${SKILL_IMAGE_PATH:-/tmp/capture.jpg}"
THRESHOLD="${SKILL_THRESHOLD:-0.5}"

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

if [ -x "$SKILLS_DIR/run_tdl_detection/run.sh" ]; then
    PAYLOAD=$(python3 - "$MODEL" "$IMAGE" "$THRESHOLD" <<'PY'
import json
import sys
print(json.dumps({
    "mode": "fd",
    "model_path": sys.argv[1],
    "image_path": sys.argv[2],
    "threshold": float(sys.argv[3]),
}))
PY
) || fail "could not build TDL payload"
    printf '%s' "$PAYLOAD" | "$SKILLS_DIR/run_tdl_detection/run.sh"
elif [ -x "$SKILLS_DIR/run_yolo/run.sh" ]; then
    PAYLOAD=$(python3 - "$MODEL" "$IMAGE" "$THRESHOLD" <<'PY'
import json
import sys
print(json.dumps({
    "backend": "maix",
    "model_family": "auto",
    "model_path": sys.argv[1],
    "image_path": sys.argv[2],
    "threshold": float(sys.argv[3]),
}))
PY
) || fail "could not build YOLO payload"
    printf '%s' "$PAYLOAD" | "$SKILLS_DIR/run_yolo/run.sh"
else
    fail "run_tdl_detection and run_yolo skills are not available"
fi
