---
name: audio_interaction
exec_type: shell
command: ./run.sh
input_format: env
output_format: json
timeout: 60
requires_hardware: true
parameters:
  - name: action
    type: string
    default: record
  - name: duration
    type: string
    default: 3
  - name: output_path
    type: string
    default: /tmp/record.wav
---
# Audio Interaction Skill
Handles audio recording and microphone configuration for the LicheeRV Nano.

## Usage
- **Record**: `action=record duration=5 output_path=/tmp/record.wav`
- **Background**: `action=record duration=0` starts `arecord` and records its PID
  in `<output_path>.pid`.
- **Stop**: `action=stop output_path=/tmp/record.wav` stops only the recorded
  `arecord` PID (verified against `/proc/<pid>/cmdline`) and refuses to kill
  other processes.

`duration` must be a non-negative integer. `output_path` must be absolute,
contain no `..` traversal, and stay under configured media/capture roots
(`NORA_TRUSTED_ROOTS`, `NORA_MEDIA_DIRS`, `NORA_MEDIA_DIR`, `NORA_CAPTURE_DIR`,
`$NORA_STATE_DIR/media`), the dedicated `/tmp/nora` root, or the exact legacy
audio files (`/tmp/record.wav`, `/tmp/capture.wav`, `/tmp/test_audio.wav`,
`/tmp/environment_event.wav`, `/tmp/audio.wav`, `/tmp/test_mic.wav`); symlink
targets and arbitrary `/tmp` files are refused. Background PID files must stay
in the same approved location. The skill checks `amixer` and `arecord` exit
statuses, verifies a non-empty RIFF/WAVE file before moving it into place,
returns JSON-encoded output, and exits nonzero on any error.
