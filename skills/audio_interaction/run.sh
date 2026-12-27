#!/bin/sh
# SKILL_ACTION, SKILL_DURATION, SKILL_OUTPUT_PATH (with legacy aliases)

exec python3 - <<'PY'
import json
import os
import signal
import subprocess
import sys
import tempfile
import time

ACTION = os.environ.get("SKILL_ACTION") or os.environ.get("SKILL_AUDIO_INTERACTION_ACTION") or "record"
DURATION = os.environ.get("SKILL_DURATION") or os.environ.get("SKILL_AUDIO_INTERACTION_DURATION") or "3"
OUTPUT_PATH = os.environ.get("SKILL_OUTPUT_PATH") or os.environ.get("SKILL_AUDIO_INTERACTION_OUTPUT_PATH") or "/tmp/record.wav"

LEGACY_AUDIO_FILES = (
    "/tmp/record.wav",
    "/tmp/capture.wav",
    "/tmp/test_audio.wav",
    "/tmp/environment_event.wav",
    "/tmp/audio.wav",
    "/tmp/test_mic.wav",
)


def emit(payload, code=0):
    print(json.dumps(payload))
    sys.exit(code)


def split_env(name):
    value = os.environ.get(name, "")
    return [part.strip() for part in value.replace(",", os.pathsep).split(os.pathsep) if part.strip()]


def allowed_write_roots():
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


def path_in_roots(real_path, roots):
    for root in roots:
        try:
            if os.path.commonpath([real_path, root]) == root:
                return True
        except ValueError:
            continue
    return False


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
    if real_target in {os.path.realpath(item) for item in LEGACY_AUDIO_FILES}:
        return absolute
    if path_in_roots(real_target, allowed_write_roots()):
        return absolute
    return None


def confined_pid_path(pid_path):
    if not isinstance(pid_path, str) or not pid_path or any(ch in pid_path for ch in ("\x00", "\n", "\r")):
        return False
    if not os.path.isabs(pid_path) or ".." in pid_path.split("/"):
        return False
    base = os.path.basename(pid_path)
    parent = os.path.dirname(pid_path)
    if base in ("", ".", "..") or not os.path.isdir(parent):
        return False
    real_pid = os.path.join(os.path.realpath(parent), base)
    if os.path.islink(pid_path) or os.path.islink(real_pid):
        return False
    if real_pid in {os.path.realpath(item + ".pid") for item in LEGACY_AUDIO_FILES}:
        return True
    return path_in_roots(real_pid, allowed_write_roots())


def looks_like_arecord(pid):
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as handle:
            return b"arecord" in handle.read()
    except OSError:
        return True


def main():
    if ACTION not in ("record", "stop"):
        emit({"status": "error", "message": "action must be record or stop", "action": ACTION}, 1)
    target = confined_target(OUTPUT_PATH)
    if target is None:
        emit({"status": "error", "message": "output_path is outside allowed media roots", "path": OUTPUT_PATH}, 1)
    pid_path = target + ".pid"
    if not confined_pid_path(pid_path):
        emit({"status": "error", "message": "pid file path is outside allowed media roots", "path": target}, 1)

    if ACTION == "stop":
        if os.path.islink(pid_path):
            emit({"status": "error", "message": "pid file must not be a symlink", "path": target}, 1)
        try:
            with open(pid_path, "r", encoding="utf-8") as handle:
                pid = int(handle.read().strip())
        except Exception:
            emit({"status": "error", "message": "no background recording pid found", "path": target}, 1)
        try:
            os.kill(pid, 0)
        except OSError:
            try:
                os.unlink(pid_path)
            except OSError:
                pass
            emit({"status": "error", "message": "background recording is not running", "pid": pid, "path": target}, 1)
        if not looks_like_arecord(pid):
            emit({"status": "error", "message": "recorded pid does not belong to arecord; refusing to kill", "pid": pid}, 1)
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError as exc:
            emit({"status": "error", "message": f"could not stop recording: {exc}", "pid": pid, "path": target}, 1)
        try:
            os.unlink(pid_path)
        except OSError:
            pass
        emit({"status": "stopped", "path": target, "pid": pid})

    if not DURATION.isdigit():
        emit({"status": "error", "message": "duration must be a non-negative integer", "duration": DURATION}, 1)
    duration = int(DURATION)

    try:
        mixer = subprocess.run(
            ["amixer", "-Dhw:0", "cset", "name=ADC Capture Volume", "24"],
            capture_output=True, text=True,
        )
    except OSError as exc:
        emit({"status": "error", "message": f"amixer could not be run: {exc}"}, 1)
    if mixer.returncode != 0:
        emit({
            "status": "error",
            "message": "amixer failed to configure capture volume",
            "returncode": mixer.returncode,
            "detail": (mixer.stderr or mixer.stdout)[-500:],
        }, 1)

    if duration == 0:
        try:
            with open(pid_path, "r", encoding="utf-8") as handle:
                old_pid = int(handle.read().strip())
            os.kill(old_pid, 0)
            if looks_like_arecord(old_pid):
                emit({"status": "error", "message": "a background recording is already running", "pid": old_pid, "path": target}, 1)
        except Exception:
            pass
        try:
            os.unlink(pid_path)
        except OSError:
            pass
        try:
            proc = subprocess.Popen(
                ["arecord", "-Dhw:0,0", "-r", "48000", "-f", "S16_LE", "-t", "wav", target],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        except OSError as exc:
            emit({"status": "error", "message": f"could not start arecord: {exc}", "path": target}, 1)
        time.sleep(0.2)
        if proc.poll() is not None:
            emit({
                "status": "error",
                "message": "arecord exited immediately",
                "returncode": proc.returncode,
                "path": target,
            }, 1)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        try:
            fd = os.open(pid_path, flags, 0o600)
        except OSError as exc:
            os.kill(proc.pid, signal.SIGTERM)
            emit({"status": "error", "message": f"could not write pid file: {exc}", "path": target}, 1)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(str(proc.pid))
        emit({"status": "recording_background", "path": target, "pid": proc.pid})

    parent = os.path.dirname(target)
    fd, tmp_path = tempfile.mkstemp(prefix=".audio_", suffix=".wav", dir=parent)
    os.close(fd)
    try:
        result = subprocess.run(
            ["arecord", "-Dhw:0,0", "-d", str(duration), "-r", "48000", "-f", "S16_LE", "-t", "wav", tmp_path],
            capture_output=True, text=True, timeout=max(10, duration + 10),
        )
    except Exception as exc:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        emit({"status": "error", "message": f"arecord failed: {exc}", "path": target}, 1)
    if result.returncode != 0:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        emit({
            "status": "error",
            "message": "arecord failed",
            "returncode": result.returncode,
            "detail": (result.stderr or result.stdout)[-500:],
            "path": target,
        }, 1)
    try:
        size = os.path.getsize(tmp_path)
        with open(tmp_path, "rb") as handle:
            header = handle.read(12)
    except OSError as exc:
        size, header = 0, b""
    if size <= 12 or header[:4] != b"RIFF" or header[8:12] != b"WAVE":
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        emit({"status": "error", "message": "arecord produced no valid WAV output", "path": target}, 1)
    os.replace(tmp_path, target)
    os.chmod(target, 0o644)
    emit({"status": "completed", "path": target, "duration": duration, "size": size})


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as exc:
        print(json.dumps({"status": "error", "message": f"audio_interaction failed: {exc}"}))
        sys.exit(1)
PY
