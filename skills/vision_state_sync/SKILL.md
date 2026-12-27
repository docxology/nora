---
name: vision_state_sync
exec_type: shell
command: ./run.sh
input_format: env
output_format: json
timeout: 90
requires_hardware: true
parameters:
  - name: image_path
    type: string
    default: /tmp/nora/vision_sync.jpg
  - name: model_path
    type: string
    default: /root/models/yolov8n_coco_320.cvimodel
  - name: threshold
    type: string
    default: "0.5"
  - name: model_family
    type: string
    default: auto
---
# Vision State Synchronizer
High-level skill that orchestrates a full vision cycle:
1. Capture image from CSI camera.
2. Run NPU YOLO inference.
3. Update the engine state with detected objects.
Returns a summary of "Visual Truth" for the engine.

Status is `success` only when both capture and YOLO succeed. Capture failure
returns `status: "error"` and exits nonzero; YOLO failure returns
`status: "partial"` and exits nonzero. Input payloads are JSON-encoded.

`image_path` is confined to configured capture/media roots (`NORA_TRUSTED_ROOTS`,
`NORA_MEDIA_DIR(S)`, `NORA_CAPTURE_DIR`, `NORA_STATE_DIR/media`), the dedicated
`/tmp/nora` temporary root, or the exact legacy capture filenames
(`/tmp/capture.jpg`, `/tmp/test_photo.jpg`, `/tmp/test_capture.jpg`,
`/tmp/sync_frame.jpg`, `/tmp/frame.jpg`). Traversal, symlink targets, and
arbitrary `/tmp` paths are rejected. Internal capture/YOLO handoff files are
created with `mktemp` (0600) in a private temporary directory and removed on
exit.
