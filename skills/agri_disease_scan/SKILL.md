---
name: agri_disease_scan
exec_type: shell
command: ./run.sh
input_format: env
output_format: json
timeout: 60
requires_hardware: true
parameters:
  - name: model_path
    type: string
    default: /root/models/agri_disease_yolo_320.cvimodel
  - name: image_path
    type: string
    default: /tmp/capture.jpg
  - name: threshold
    type: string
    default: "0.4"
  - name: model_family
    type: string
    default: auto
---
# Agricultural Disease Detection (TPU)
Uses a specialized NPU model to detect common vine diseases (e.g., Mildew, Botrytis).

### Inputs
*   `SKILL_MODEL_PATH`: Path to the agri-tuned .cvimodel
*   `SKILL_IMAGE_PATH`: Path to capture (Default: /tmp/capture.jpg)
*   `SKILL_THRESHOLD`: Finite numeric threshold (Default: 0.4)
*   `SKILL_MODEL_FAMILY`: Model family passed to `run_yolo` (Default: auto)

Payloads are built with a JSON encoder; invalid thresholds, a missing
`run_yolo` skill or an underlying `run_yolo` failure exit nonzero.
Early detection of outbreaks in vineyards, allowing for targeted treatment instead of blanket spraying.
