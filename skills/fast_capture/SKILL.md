---
name: fast_capture
exec_type: shell
command: ./run.sh
input_format: env
output_format: json
timeout: 30
requires_hardware: true
parameters:
  - name: output
    type: string
    default: /tmp/capture.jpg
  - name: width
    type: integer
    default: 1920
  - name: height
    type: integer
    default: 1080
---
# Fast Native Image Capture
Captures a frame using the native Cvitek ISP binaries. Extremely low RAM footprint.

### Inputs
*   `SKILL_OUTPUT`: Path to save the image (Default: /tmp/capture.jpg). Must be
    absolute, contain no `..` traversal, and resolve under configured
    media/capture roots (`NORA_TRUSTED_ROOTS`, `NORA_MEDIA_DIRS`,
    `NORA_MEDIA_DIR`, `NORA_CAPTURE_DIR`, `$NORA_STATE_DIR/media`), the
    dedicated `/tmp/nora` root, or the exact legacy capture files
    (`/tmp/capture.jpg`, `/tmp/test_photo.jpg`, `/tmp/test_capture.jpg`,
    `/tmp/sync_frame.jpg`, `/tmp/frame.jpg`); symlink targets and arbitrary
    `/tmp` files are refused.
*   `SKILL_WIDTH`: Image width (Default: 1920), positive integer
*   `SKILL_HEIGHT`: Image height (Default: 1080), positive integer

### Behavior
Capture binaries are run with a fresh temporary output path. Success is
reported only when the binary is executable, exits 0, and produces a non-empty
file that is then atomically moved to `SKILL_OUTPUT`; stale pre-existing files
are never treated as new captures. JSON is properly encoded and failures emit
`status: "error"` with a nonzero exit code.
