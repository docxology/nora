---
name: observe_scene
exec_type: shell
command: ./run.sh
input_format: env
output_format: json
timeout: 90
requires_hardware: true
parameters:
  - name: output_dir
    type: string
    default: /tmp/nora/observations
  - name: label
    type: string
    default: scene
  - name: model_path
    type: string
    default: /root/models/yolov8n_coco_320.cvimodel
  - name: threshold
    type: float
    default: 0.5
returns:
  - status
  - image_path
  - yolo
  - color
---
# observe_scene
Composite camera + TPU + color observation.

This is intended for long-running local monitoring tasks where picoClaw should
request one high-level action and let the board collect compact JSON evidence.

Status is `success` only when capture and YOLO inference both succeed;
capture failure yields `status: "error"`, YOLO failure yields
`status: "partial"`, and both exit nonzero. Input payloads are JSON-encoded so
paths/labels with quotes or backslashes cannot corrupt or inject fields.

`output_dir` is confined to configured capture/media roots (`NORA_TRUSTED_ROOTS`,
`NORA_MEDIA_DIR(S)`, `NORA_CAPTURE_DIR`, `NORA_STATE_DIR/media`), the dedicated
`/tmp/nora` temporary root, or the legacy `/tmp/observations` directory.
Traversal, symlink targets, and arbitrary `/tmp` directories are rejected, and
capture outputs are written only inside approved capture roots. Internal
capture/YOLO/color handoff files are created with `mktemp` (0600) in a private
temporary directory and removed on exit.
