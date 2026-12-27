---
name: run_tdl_detection
exec_type: shell
command: ./run.sh
input_format: stdin
output_format: json
timeout: 90
requires_hardware: true
parameters:
  - name: mode
    type: string
    default: fd
  - name: image_path
    type: string
    default: /tmp/capture.jpg
  - name: model_path
    type: string
    default: /root/cvitek-tdl-sdk-sg200x/cvimodel/scrfd_768_432_int8_1x.cvimodel
  - name: capture
    type: boolean
    default: false
returns:
  - status
  - detections
  - count
---
# run_tdl_detection Skill

NPU-accelerated object detection using the CVI TDL SDK on LicheeRV Nano (SG2002).

## Hardware
- **NPU**: SG2002 TPU (CV181x architecture)
- **ION Memory**: 22 MB carveout
- **Camera**: OpenCV capture (software fallback) / MMF CSI (when available)

## Working Modes

| Mode | Executable | Model | Status |
|---|---|---|---|
| `fd` | `test_img_fd` | `scrfd_768_432_int8_1x.cvimodel` | ✅ **Working** |
| `hand_cls` | `test_img_hand_cls` | scrfd model | ⚠️ Partial |

## Usage

```json
{
  "mode": "fd",
  "image_path": "/tmp/capture.jpg",
  "model_path": "/root/cvitek-tdl-sdk-sg200x/cvimodel/scrfd_768_432_int8_1x.cvimodel"
}
```

Or for capture+analyze pipeline:
```json
{
  "mode": "fd",
  "capture": true
}
```

## Parameters
- `mode`, `image_path`, `capture` as above.
- `model_path` is read and forwarded to both the inference and pipeline engines;
  the default is `/root/cvitek-tdl-sdk-sg200x/cvimodel/scrfd_768_432_int8_1x.cvimodel`.
  A missing model file returns `status: "error"` and exits nonzero before
  invoking an engine.

## Engine discovery and exit behavior
- The Python wrapper is POSIX `sh` (no bash/BASH_SOURCE dependency).
- Engines are looked up only as `run_tdl_inference.py` / `pipeline_analyze.py`
  inside fixed `vision_npu` / `vision-npu` skill directories (installed skills
  and `/root/.picoclaw/workspace/skills`). `SKILL_TDL_INFERENCE_ENGINE` /
  `SKILL_TDL_PIPELINE_ENGINE` overrides are accepted only when they resolve to
  an expected filename inside those directories, are not group/world writable,
  and are owned by root or the current user; other values are ignored.
- Missing engines/models, non-JSON engine output, engine timeouts and engine
  error statuses emit JSON and exit nonzero.

## Known Limitations
- YOLO object detection executables (sample_yolo, eval_yolov8, test_img_od) fail due to **ION OOM** - they try to allocate VPSS buffers at 1920×1080 which exceeds the 22MB ION carveout
- Some executables (eval_yolov8, test_img_fdfr) hit `std::logic_error` due to argument handling
- **Solution**: Need custom compilation with smaller VPSS resolution or use CVI_TDL_LoadBinImage (no VPSS)

## Dependencies
Located at `/root/cvitek-tdl-sdk-sg200x/`:
- `bin/` - Pre-compiled TDL executables
- `lib/` - Shared libraries (libcvi_tdl.so, etc.)
- `cvimodel/` - Model files (.cvimodel)
- LD_LIBRARY_PATH must include middleware/v2/lib and OpenCV paths
