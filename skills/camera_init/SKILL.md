---
name: camera_init
exec_type: shell
command: ./run.sh
input_format: env
output_format: json
timeout: 30
requires_hardware: true
parameters:
  - name: method
    type: string
    default: "auto"
returns:
  - sensor_bound
  - video_device
  - method_used
  - status
---
# Camera Sensor Initialization
Initialize the CSI camera sensor on LicheeRV Nano.
Tries multiple methods: sensor_test binary, manual I2C probe, driver reload.
PLACEHOLDER: The actual sensor_test binary path may vary per installation.

`sensor_test` output is discarded from stdout so the result is pure JSON.
Method must be `auto`, `sensor_test` or `manual`; when initialization fails the
skill returns `status: "error"` with `sensor_bound: false` and exits nonzero.
