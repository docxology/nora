#!/bin/sh
BASE_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
SKILLS_DIR="$(dirname "$BASE_DIR")"

MODEL="${SKILL_MODEL_PATH:-/root/models/agri_disease_yolo_320.cvimodel}"
IMAGE="${SKILL_IMAGE_PATH:-/tmp/capture.jpg}"
THRESHOLD="${SKILL_THRESHOLD:-0.4}"
FAMILY="${SKILL_MODEL_FAMILY:-auto}"

if [ ! -x "$SKILLS_DIR/run_yolo/run.sh" ]; then
    echo '{"status":"error","message":"run_yolo skill is not available"}'
    exit 1
fi

PAYLOAD=$(python3 - "$FAMILY" "$MODEL" "$IMAGE" "$THRESHOLD" <<'PY'
import json
import math
import sys

family, model, image, threshold_raw = sys.argv[1:5]
try:
    threshold = float(threshold_raw)
except ValueError:
    raise SystemExit("threshold must be numeric")
if not math.isfinite(threshold):
    raise SystemExit("threshold must be finite")
print(json.dumps({
    "backend": "maix",
    "model_family": family,
    "model_path": model,
    "image_path": image,
    "threshold": threshold,
}))
PY
) || {
    echo '{"status":"error","message":"threshold must be a finite number"}'
    exit 1
}
printf '%s' "$PAYLOAD" | "$SKILLS_DIR/run_yolo/run.sh"
