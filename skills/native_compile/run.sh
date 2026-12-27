#!/bin/sh
# Set Gold Standard Environment for Compiling
export TOOLCHAIN=/root/licheerv-toolchain/riscv64-linux-musl-x86_64/bin
export PATH="$PATH:$TOOLCHAIN"
export LD_LIBRARY_PATH=/root/libs_patch/tpu_sdk_libs:/root/libs_patch/lib:/root/libs_patch/middleware_v2:/root/libs_patch/middleware_v2_3rd:/root/libs_patch:/root/libs_patch/opencv:/lib:/lib64

exec python3 - <<'PY'
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile

SOURCE = os.environ.get("SKILL_SOURCE_FILE", "/tmp/skill.cpp")
OUTPUT = os.environ.get("SKILL_OUTPUT_BIN", "/tmp/skill.bin")
LIBS = os.environ.get("SKILL_LIBS", "-lcvi_tdl -lcvi_ive_tpu -lcviruntime")
TOOLCHAIN = os.environ.get("TOOLCHAIN", "/root/licheerv-toolchain/riscv64-linux-musl-x86_64/bin")

LEGACY_SOURCES = ("/tmp/skill.cpp",)
LEGACY_OUTPUTS = ("/tmp/skill.bin",)


def emit(payload, code):
    print(json.dumps(payload))
    sys.exit(code)


def split_env(name):
    value = os.environ.get(name, "")
    return [part.strip() for part in value.replace(",", os.pathsep).split(os.pathsep) if part.strip()]


def approved_roots():
    raw_roots = []
    for var in ("NORA_TRUSTED_ROOTS", "NORA_MEDIA_DIRS", "NORA_MEDIA_DIR", "NORA_CAPTURE_DIR"):
        raw_roots.extend(split_env(var))
    state_dir = os.environ.get("NORA_STATE_DIR", "").strip()
    if state_dir:
        raw_roots.append(os.path.join(state_dir, "media"))
    raw_roots.append("/tmp/nora")
    raw_roots.append(os.path.join(tempfile.gettempdir(), "nora"))
    resolved = []
    for root in raw_roots:
        try:
            real = os.path.realpath(root)
        except OSError:
            continue
        if real and real not in resolved:
            resolved.append(real)
    return resolved


def check_lexical(raw, label):
    if not isinstance(raw, str) or not raw or any(ch in raw for ch in ("\x00", "\n", "\r")):
        emit({"status": "error", "message": f"{label} must be a non-empty single-line path"}, 1)
    if not os.path.isabs(raw) or ".." in raw.split("/"):
        emit({"status": "error", "message": f"{label} must be an absolute path without '..'"}, 1)
    if raw.endswith("/") or os.path.basename(raw) in ("", ".", ".."):
        emit({"status": "error", "message": f"{label} must name a file path"}, 1)
    return raw


def resolve_confined(raw, label, legacy_paths):
    check_lexical(raw, label)
    try:
        real = os.path.realpath(raw)
    except OSError as exc:
        emit({"status": "error", "message": f"Could not resolve {label}: {exc}"}, 1)
    legacy = {os.path.realpath(path) for path in legacy_paths}
    allowed = real in legacy
    if not allowed:
        for root in approved_roots():
            try:
                if os.path.commonpath([real, root]) == root:
                    allowed = True
                    break
            except ValueError:
                continue
    if not allowed:
        emit({"status": "error", "message": f"{label} is outside allowed build roots", label: raw}, 1)
    if os.path.islink(raw):
        emit({"status": "error", "message": f"{label} must not be a symlink", label: raw}, 1)
    return real


source_real = resolve_confined(SOURCE, "source_file", LEGACY_SOURCES)
if not os.path.isfile(source_real):
    emit({"status": "error", "message": "Source file not found", "source_file": SOURCE}, 1)
try:
    if not stat.S_ISREG(os.stat(source_real).st_mode):
        emit({"status": "error", "message": "Source path must be a regular file", "source_file": SOURCE}, 1)
except OSError as exc:
    emit({"status": "error", "message": f"Could not stat source file: {exc}", "source_file": SOURCE}, 1)

output_real = resolve_confined(OUTPUT, "output_bin", LEGACY_OUTPUTS)
if output_real == source_real:
    emit({"status": "error", "message": "Output binary must differ from source file", "binary": OUTPUT}, 1)
if os.path.lexists(output_real):
    if os.path.islink(output_real) or not os.path.isfile(output_real):
        emit({"status": "error", "message": "Output binary must be a regular file path", "binary": OUTPUT}, 1)
    try:
        if not stat.S_ISREG(os.lstat(output_real).st_mode):
            emit({"status": "error", "message": "Output binary must be a regular file path", "binary": OUTPUT}, 1)
    except OSError as exc:
        emit({"status": "error", "message": f"Could not inspect output binary: {exc}", "binary": OUTPUT}, 1)

output_parent = os.path.dirname(output_real)
try:
    os.makedirs(output_parent, mode=0o700, exist_ok=True)
except OSError as exc:
    emit({"status": "error", "message": f"Could not create output directory: {exc}", "binary": OUTPUT}, 1)
if not os.path.isdir(output_parent):
    emit({"status": "error", "message": "Output directory is not a directory", "binary": OUTPUT}, 1)

compiler = os.path.join(TOOLCHAIN, "g++")
if not (os.path.isfile(compiler) and os.access(compiler, os.X_OK)):
    compiler = shutil.which("g++")
if not compiler:
    emit({"status": "error", "message": "No C++ compiler found in toolchain or system PATH"}, 1)

try:
    extra_libs = shlex.split(LIBS)
except ValueError as exc:
    emit({"status": "error", "message": f"Invalid SKILL_LIBS value: {exc}", "libs": LIBS}, 1)
for token in extra_libs:
    if not re.fullmatch(r"-l[A-Za-z0-9_+.\-]+", token):
        emit({
            "status": "error",
            "message": "SKILL_LIBS may only contain -l<library> flags",
            "libs": LIBS,
            "rejected": token,
        }, 1)

staging_dir = None
try:
    try:
        staging_dir = tempfile.mkdtemp(prefix=".native_compile_", dir=output_parent)
        staged_output = os.path.join(staging_dir, "output.bin")
    except OSError as exc:
        emit({"status": "error", "message": f"Could not create build staging directory: {exc}", "binary": OUTPUT}, 1)

    args = [
        compiler, source_real, "-o", staged_output,
        "-I/root/opencv-mobile-4.10.0-licheerv-nano/include/opencv4/",
        "-I/root/libs_patch/include",
        "-L/root/libs_patch/lib",
        "-L/root/libs_patch/tpu_sdk_libs",
        "-L/root/libs_patch/middleware_v2",
    ] + extra_libs + ["-lpthread", "-ldl"]

    try:
        proc = subprocess.run(args, capture_output=True, text=True, errors="replace")
    except OSError as exc:
        emit({"status": "error", "message": f"Could not run compiler: {exc}"}, 1)
    if proc.returncode != 0:
        emit({
            "status": "error",
            "message": "Compilation failed",
            "returncode": proc.returncode,
            "detail": (proc.stderr or proc.stdout)[-1000:],
        }, 1)

    try:
        info = os.lstat(staged_output)
    except OSError as exc:
        emit({"status": "error", "message": f"Compiler produced no output binary: {exc}"}, 1)
    if not stat.S_ISREG(info.st_mode) or info.st_size <= 0:
        emit({"status": "error", "message": "Compiler produced no usable output binary"}, 1)

    try:
        os.chmod(staged_output, 0o700)
        if os.path.lexists(output_real) and (os.path.islink(output_real) or os.path.isdir(output_real)):
            emit({"status": "error", "message": "Output binary must be a regular file path", "binary": OUTPUT}, 1)
        os.replace(staged_output, output_real)
    except OSError as exc:
        emit({"status": "error", "message": f"Could not install output binary: {exc}", "binary": OUTPUT}, 1)

    emit({"status": "ok", "binary": OUTPUT}, 0)
finally:
    if staging_dir:
        shutil.rmtree(staging_dir, ignore_errors=True)
PY
