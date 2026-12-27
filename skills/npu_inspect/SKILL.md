---
name: npu_inspect
exec_type: native
command: npu_inspect
input_format: env
output_format: json
timeout: 10
requires_hardware: true
parameters:
  - name: model_path
    type: string
    default: ""
---
# NPU Information
Checks for Cvitek/Sophgo TPU device and logs driver status.
Useful for verifying that the NPU is ready for inference. Output is JSON-encoded
with `status` `available` or `missing`.
