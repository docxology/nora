---
name: native_compile
exec_type: shell
command: ./run.sh
input_format: env
output_format: json
timeout: 120
parameters:
  - name: source_file
    type: string
    default: /tmp/skill.cpp
  - name: output_bin
    type: string
    default: /tmp/skill.bin
  - name: libs
    type: string
    default: "-lcvi_tdl -lcvi_ive_tpu -lcviruntime"
---
# Native C++ Compiler Skill
Compiles C++ source code directly on the LicheeRV Nano using the verified SDK toolchain.

### Inputs
*   `SKILL_SOURCE_FILE`: Path to the .cpp source (Default: /tmp/skill.cpp)
*   `SKILL_OUTPUT_BIN`: Path for the resulting binary (Default: /tmp/skill.bin)
*   `SKILL_LIBS`: Additional libraries to link (e.g., -lcvitdl -lopencv_core)

### Path confinement and build safety
- Source and output paths must be absolute, contain no `..` traversal, and
  resolve under configured build roots (`NORA_TRUSTED_ROOTS`, `NORA_MEDIA_DIR(S)`,
  `NORA_CAPTURE_DIR`, `NORA_STATE_DIR/media`), the dedicated `/tmp/nora` root,
  or the exact legacy `/tmp/skill.cpp` / `/tmp/skill.bin` filenames. Arbitrary
  `/tmp` paths are rejected.
- Symlink inputs/targets, directories as output files, and identical source and
  output paths are rejected.
- `SKILL_LIBS` may only contain `-l<library>` linker flags; other compiler or
  linker arguments are rejected so callers cannot redirect output.
- Compilation writes to a private staging directory and atomically installs the
  resulting executable; existing outputs are untouched on failure.

### Use Case
Allows the autonomous agent to "learn" new hardware capabilities by compiling C++ SDK examples on-the-fly.
