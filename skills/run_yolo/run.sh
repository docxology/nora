#!/bin/sh
# run_yolo - Canonical Maix-Python YOLO orchestrator.
# Maix Python is the primary supported path for YOLOv8/YOLOv11-style
# .cvimodel inference. Native CVI/TDL binaries remain an optional fallback.
SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"

get_field() {
    printf '%s' "$INPUT" | python3 -c '
import json
import sys
key, default = sys.argv[1], sys.argv[2]
try:
    data = json.loads(sys.stdin.read())
except Exception:
    data = {}
if not isinstance(data, dict):
    data = {}
value = data.get(key)
if value is None:
    value = default
print(value)
' "$1" "$2" 2>/dev/null
}

json_status_is_success() {
    python3 -c '
import json
import sys
raw = sys.stdin.read()
data = None
try:
    data = json.loads(raw)
except Exception:
    start, end = raw.find("{"), raw.rfind("}")
    if start >= 0 and end > start:
        try:
            data = json.loads(raw[start:end + 1])
        except Exception:
            data = None
sys.exit(0 if isinstance(data, dict) and data.get("status") == "success" else 1)
' 2>/dev/null
}

# 1. Parse Input from stdin
INPUT=$(cat)
BACKEND=$(get_field backend maix)
MODEL_PATH=$(get_field model_path /root/models/yolov8n_coco_320.cvimodel)
IMAGE_PATH=$(get_field image_path /tmp/capture.jpg)
THRESHOLD=$(get_field threshold 0.5)
[ -n "$BACKEND" ] || BACKEND=maix
[ -n "$MODEL_PATH" ] || MODEL_PATH=/root/models/yolov8n_coco_320.cvimodel
[ -n "$IMAGE_PATH" ] || IMAGE_PATH=/tmp/capture.jpg
[ -n "$THRESHOLD" ] || THRESHOLD=0.5

# 2. Maix Python is now the preferred working path.
if [ "$BACKEND" != "native" ]; then
    MAIX_LIB="/usr/lib/python3.11/site-packages/maix/dl_lib"
    OUT=$(printf '%s' "$INPUT" | env LD_LIBRARY_PATH="$MAIX_LIB:/usr/lib:/lib:/lib64" python3 "$SCRIPT_DIR/run.py" 2>&1)
    STATUS=$?
    if [ "$STATUS" -eq 0 ] && printf '%s' "$OUT" | json_status_is_success; then
        printf '%s\n' "$OUT" | tee /tmp/yolo_output.txt
        exit 0
    fi
    if [ "$BACKEND" = "maix" ]; then
        ERR=$(printf '%s' "$OUT" | python3 -c '
import json
import sys
raw = sys.stdin.read()
status = int(sys.argv[1])
model_path, image_path = sys.argv[2], sys.argv[3]
print(json.dumps({
    "status": "error",
    "backend": "maix_python",
    "returncode": status,
    "signal": "SIGSEGV" if status in (139, -11) or "SIGSEGV" in raw else "",
    "message": raw[-1200:] or "maix yolo failed",
    "model_path": model_path,
    "image_path": image_path,
}))
' "$STATUS" "$MODEL_PATH" "$IMAGE_PATH")
        printf '%s\n' "$ERR" | tee /tmp/yolo_output.txt
        exit 1
    fi
fi

# 3. Optional native fallback for explicit backend=native or backend=auto.
export LD_LIBRARY_PATH=/root/libs_patch/tpu_sdk_libs:/root/libs_patch/lib:/root/libs_patch/middleware_v2:/root/libs_patch/middleware_v2_3rd:/root/libs_patch:/root/libs_patch/opencv:/lib:/lib64

BIN_PATH=$(command -v cvi_tdl_yolo 2>/dev/null || command -v sample_yolov8 2>/dev/null || command -v yolo_detect 2>/dev/null || true)

if [ -z "$BIN_PATH" ]; then
    for p in "/root/libs_patch/bin/sample_yolov8" \
             "/root/libs_patch/bin/cvi_tdl_yolo" \
             "/usr/bin/sample_yolov8" \
             "/usr/bin/cvi_tdl_yolo" \
             "/root/yolo_detect" \
             "/mnt/system/usr/bin/cvi_tdl_yolo"; do
        if [ -x "$p" ]; then
            BIN_PATH="$p"
            break
        fi
    done
fi

if [ -n "$BIN_PATH" ]; then
    OUT=$("$BIN_PATH" "$MODEL_PATH" "$IMAGE_PATH" "$THRESHOLD" 2>&1)
    if [ $? -eq 0 ]; then
        printf '%s\n' "$OUT" | tee /tmp/yolo_output.txt
        exit 0
    fi
fi

ERR=$(BACKEND="$BACKEND" MODEL_PATH="$MODEL_PATH" IMAGE_PATH="$IMAGE_PATH" python3 -c '
import json
import os
print(json.dumps({
    "status": "error",
    "message": "YOLO failed: Maix path failed and no native fallback succeeded",
    "backend": os.environ["BACKEND"],
    "model_path": os.environ["MODEL_PATH"],
    "image_path": os.environ["IMAGE_PATH"],
}))
')
printf '%s\n' "$ERR" | tee /tmp/yolo_output.txt
exit 1
