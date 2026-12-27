#!/bin/sh
exec python3 - <<'PY'
import json
import os
import shutil
import subprocess
import sys
import tempfile

OUT = os.environ.get("SKILL_OUTPUT", "/tmp/capture.jpg")
WIDTH = os.environ.get("SKILL_WIDTH", "1920")
HEIGHT = os.environ.get("SKILL_HEIGHT", "1080")
LD_LIBRARY_PATH = "/root/libs_patch/tpu_sdk_libs:/root/libs_patch/lib:/root/libs_patch/middleware_v2:/root/libs_patch/middleware_v2_3rd:/root/libs_patch:/root/libs_patch/opencv:/lib:/lib64"

LEGACY_IMAGE_FILES = (
    "/tmp/capture.jpg",
    "/tmp/test_photo.jpg",
    "/tmp/test_capture.jpg",
    "/tmp/sync_frame.jpg",
    "/tmp/frame.jpg",
)


def emit(status, **extra):
    payload = {"status": status}
    payload.update(extra)
    print(json.dumps(payload))
    sys.exit(0 if status == "ok" else 1)


def split_env(name):
    value = os.environ.get(name, "")
    return [part.strip() for part in value.replace(",", os.pathsep).split(os.pathsep) if part.strip()]


def allowed_roots():
    values = []
    for var in ("NORA_TRUSTED_ROOTS", "NORA_MEDIA_DIRS", "NORA_MEDIA_DIR", "NORA_CAPTURE_DIR"):
        values.extend(split_env(var))
    state_dir = os.environ.get("NORA_STATE_DIR", "").strip()
    if state_dir:
        values.append(os.path.join(state_dir, "media"))
    values.append("/tmp/nora")
    values.append(os.path.join(tempfile.gettempdir(), "nora"))
    resolved = []
    for value in values:
        try:
            real = os.path.realpath(value)
        except OSError:
            continue
        if real and real not in resolved:
            resolved.append(real)
    return resolved


def confined_target(path):
    if not isinstance(path, str) or not path or any(ch in path for ch in ("\x00", "\n", "\r")):
        return None
    if not os.path.isabs(path) or ".." in path.split("/"):
        return None
    absolute = os.path.normpath(path)
    base = os.path.basename(absolute)
    parent = os.path.dirname(absolute)
    if base in ("", ".", "..") or not os.path.isdir(parent):
        return None
    real_target = os.path.join(os.path.realpath(parent), base)
    if os.path.islink(absolute) or os.path.islink(real_target) or os.path.isdir(real_target):
        return None
    if real_target in {os.path.realpath(item) for item in LEGACY_IMAGE_FILES}:
        return absolute
    for root in allowed_roots():
        try:
            if os.path.commonpath([real_target, root]) == root:
                return absolute
        except ValueError:
            continue
    return None


if not WIDTH.isdigit() or int(WIDTH) <= 0 or not HEIGHT.isdigit() or int(HEIGHT) <= 0:
    emit("error", message="width and height must be positive integers", width=WIDTH, height=HEIGHT)

target = confined_target(OUT)
if target is None:
    emit("error", message="output path is outside allowed media roots", path=OUT)

env = os.environ.copy()
env["LD_LIBRARY_PATH"] = LD_LIBRARY_PATH


def attempt(binary, make_args, label):
    if not (os.path.isfile(binary) and os.access(binary, os.X_OK)):
        return None, "not found or not executable"
    tmpdir = tempfile.mkdtemp(prefix=".fast_capture_", dir=os.path.dirname(target))
    tmp_out = os.path.join(tmpdir, "frame.jpg")
    try:
        proc = subprocess.run([binary] + make_args(tmp_out), capture_output=True, text=True, env=env, timeout=25)
        if proc.returncode != 0:
            return None, f"{label} failed with exit {proc.returncode}"
        if not os.path.isfile(tmp_out) or os.path.getsize(tmp_out) == 0:
            return None, f"{label} did not create a non-empty output file"
        try:
            os.replace(tmp_out, target)
        except OSError as exc:
            return None, f"could not move captured frame into place: {exc}"
        return os.path.getsize(target), None
    except Exception as exc:
        return None, f"{label} failed: {exc}"
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


size, error = attempt(
    "/root/sensor_test",
    lambda out: ["-c", "0", "-o", out, "-w", WIDTH, "-h", HEIGHT],
    "sensor_test",
)
if error is None:
    emit("ok", path=target, size=size, binary="/root/sensor_test")

size, error2 = attempt("/usr/bin/sample_vi", lambda out: [out], "sample_vi")
if error2 is None:
    emit("ok", path=target, size=size, binary="/usr/bin/sample_vi")

if error == "not found or not executable" and error2 == "not found or not executable":
    emit("error", message="No native capture binary found")
emit("error", message="Native capture failed", sensor_test=error, sample_vi=error2)
PY
