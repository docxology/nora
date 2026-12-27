#!/bin/sh
# capture_audio - Record audio via maix Python library
# IMPORTANT: PicoClaw (PID 550) holds the ALSA device hw:0,0 in non-blocking mode.
# So we MUST use the maix.audio.Recorder API to avoid conflicts.
#
# Environment inputs: SKILL_DURATION, SKILL_OUTPUT_PATH, SKILL_SAMPLE_RATE

DURATION="${SKILL_DURATION:-5}"
OUTPUT_PATH="${SKILL_OUTPUT_PATH:-/tmp/record.wav}"
SAMPLE_RATE="${SKILL_SAMPLE_RATE:-16000}"

BASE_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
SKILLS_DIR="$(dirname "$BASE_DIR")"

export SKILL_DURATION="$DURATION"
export SKILL_OUTPUT_PATH="$OUTPUT_PATH"
export SKILL_SAMPLE_RATE="$SAMPLE_RATE"

exec python3 - "$SKILLS_DIR" << 'PYEOF'
import gc
import json
import os
import secrets
import signal
import stat
import sys
import tempfile
import wave
from pathlib import Path


SKILLS_ROOT = Path(sys.argv[1]).resolve()
LEGACY_OUTPUTS = (
    "/tmp/capture.wav", "/tmp/record.wav", "/tmp/test_audio.wav",
    "/tmp/environment_event.wav", "/tmp/audio.wav", "/tmp/test_mic.wav", "/tmp/event.wav",
)
PROTECTED_NAMES = {
    "program.yaml", "nora.env", ".env", "agent_config.yaml", "equipment.json",
    "proactive_field.db", "proposals.db", "config", "configuration",
}
PROTECTED_SUFFIXES = {
    ".yaml", ".yml", ".env", ".db", ".sqlite", ".json", ".jsonl", ".toml", ".ini", ".conf", ".cfg",
}


def sigsegv_handler(sig, frame):
    print(json.dumps({"status": "error", "code": "SIGSEGV", "message": "Audio driver crash"}))
    sys.exit(1)


signal.signal(signal.SIGSEGV, sigsegv_handler)


def fail(message):
    print(json.dumps({"status": "error", "message": message}))
    sys.exit(1)


def split_env(name):
    value = os.environ.get(name) or ""
    parts = value.replace(",", os.pathsep).split(os.pathsep)
    return [part.strip() for part in parts if part.strip()]


def protected_roots():
    roots = [Path("/root/.picoclaw/workspace")]
    for raw in split_env("PICOCLAW_HOME"):
        roots.append(Path(raw) / "workspace")
    roots.append(SKILLS_ROOT)
    for raw in split_env("NORA_SKILLS_DIR"):
        roots.append(Path(raw))
    resolved = []
    for root in roots:
        real = root.resolve(strict=False)
        if real not in resolved:
            resolved.append(real)
    return resolved


def trusted_roots():
    roots = []
    for var in (
        "NORA_TRUSTED_ROOTS", "NORA_MEDIA_DIRS", "NORA_MEDIA_DIR",
        "NORA_CAPTURE_DIR", "NORA_OUTBOX_DIR", "PICOCLAW_OUTBOX",
    ):
        roots.extend(split_env(var))
    for state in split_env("NORA_STATE_DIR"):
        roots.extend([
            os.path.join(state, "media"),
            os.path.join(state, "capture"),
            os.path.join(state, "outbox"),
        ])
    roots.append("/tmp/nora")
    roots.append(os.path.join(tempfile.gettempdir(), "nora"))
    resolved = []
    for root in roots:
        real = Path(root).resolve(strict=False)
        if str(real) not in resolved:
            resolved.append(str(real))
    return resolved


def overwritable_files():
    return {
        Path("/tmp/nora/vision_sync.jpg").resolve(strict=False),
        Path(tempfile.gettempdir()).resolve(strict=False) / "nora" / "vision_sync.jpg",
    }


def reject_symlinks(candidate, root):
    current = candidate
    seen = set()
    while str(current) not in seen:
        seen.add(str(current))
        try:
            info = os.lstat(current)
        except OSError:
            info = None
        if info is not None and stat.S_ISLNK(info.st_mode):
            target = current.resolve(strict=False)
            allowed_ancestor = root is None or target == root or target in root.parents
            if not allowed_ancestor:
                raise ValueError(f"output_path must not contain symlinks: {current}")
        if current.parent == current:
            break
        current = current.parent


def validate_output(raw):
    if not isinstance(raw, str) or not raw or "\x00" in raw or "\n" in raw or "\r" in raw:
        raise ValueError("output_path is required")
    candidate = Path(raw)
    if not candidate.is_absolute() or ".." in candidate.parts:
        raise ValueError("output_path must be an absolute path without '..'")
    if os.path.islink(candidate):
        raise ValueError("output_path must not be a symlink")
    resolved = candidate.resolve(strict=False)
    for forbidden in protected_roots():
        if resolved == forbidden or forbidden in resolved.parents:
            raise ValueError("output_path must not be inside workspace or skills directories")
    if resolved.name in PROTECTED_NAMES or resolved.suffix.lower() in PROTECTED_SUFFIXES:
        raise ValueError("output_path must not overwrite a protected config or data file")
    legacy = {Path(os.path.realpath(path)) for path in LEGACY_OUTPUTS}
    legacy_match = resolved in legacy
    matched_root = resolved.parent if legacy_match else None
    if not legacy_match:
        for root in trusted_roots():
            root_path = Path(root)
            if resolved == root_path or root_path in resolved.parents:
                matched_root = root_path
                break
        if matched_root is None:
            raise ValueError("output_path is outside the allowed capture directories")
    reject_symlinks(candidate, matched_root)
    if os.path.lexists(resolved):
        info = os.lstat(resolved)
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
            raise ValueError("output_path must be a regular file path")
        if not legacy_match and resolved not in overwritable_files():
            raise ValueError("output_path must not overwrite an existing file")
    parent = resolved.parent
    if legacy_match:
        if parent.is_symlink() or not parent.is_dir():
            raise ValueError("output_path parent must be a real directory")
    else:
        parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if parent.is_symlink() or not parent.is_dir():
            raise ValueError("output_path parent must be a real directory")
    return resolved


try:
    try:
        duration = int(os.environ.get("SKILL_DURATION", "5"))
    except ValueError:
        raise ValueError("duration must be an integer")
    if duration <= 0 or duration > 60:
        raise ValueError("duration must be between 1 and 60 seconds")
    try:
        sample_rate = int(os.environ.get("SKILL_SAMPLE_RATE", "16000"))
    except ValueError:
        raise ValueError("sample_rate must be an integer")
    if sample_rate < 8000 or sample_rate > 96000:
        raise ValueError("sample_rate must be between 8000 and 96000")
    output_raw = os.environ.get("SKILL_OUTPUT_PATH", "/tmp/record.wav")
    output_path = validate_output(output_raw)
    display_path = str(Path(output_raw))
except Exception as exc:
    fail(str(exc))

result = {"status": "error", "message": ""}
rec = None
frames = []
temporary = None

try:
    from maix import audio, app
    import numpy as np

    # Use blocking mode for nano-os-agent (PicoClaw uses non-blocking)
    rec = audio.Recorder(sample_rate=sample_rate, channel=1, block=False)
    rec.volume(24)
    rec.reset(True)

    total_samples = int(sample_rate * duration)
    chunk_size = 4096
    collected = 0

    while collected < total_samples:
        frame = rec.record(chunk_size, format="s16")
        if frame is not None and len(frame) > 0:
            frames.append(np.asarray(frame, dtype=np.int16))
            collected += len(frame)
        if app.get_exit_flag():
            break

    rec = None
    gc.collect()

    if len(frames) == 0:
        raise RuntimeError("No audio frames captured")

    # Save as WAV using numpy + wave, through a unique temporary file.
    audio_data = np.concatenate(frames)
    suffix = output_path.suffix if output_path.suffix.replace(".", "").isalnum() else ".wav"
    temporary = output_path.parent / (
        f".{output_path.stem}.{os.getpid()}.{secrets.token_hex(6)}{suffix}"
    )
    fd = os.open(
        temporary,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
        0o600,
    )
    os.close(fd)
    with wave.open(str(temporary), "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)  # 16-bit
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(audio_data.tobytes())

    info = os.lstat(temporary)
    if not stat.S_ISREG(info.st_mode) or info.st_size <= 0:
        raise RuntimeError("recorded WAV is empty")
    if output_path.is_symlink():
        raise ValueError("output_path must not be a symlink")
    os.replace(temporary, output_path)
    os.chmod(output_path, 0o600)
    temporary = None
    file_size = info.st_size
    result = {
        "status": "success",
        "path": display_path,
        "duration": duration,
        "sample_rate": sample_rate,
        "channels": 1,
        "format": "WAV",
        "size": file_size,
        "samples": int(collected),
    }
    print(json.dumps(result))
except Exception as exc:
    if temporary and os.path.lexists(temporary):
        try:
            os.unlink(temporary)
        except OSError:
            pass
    result["message"] = str(exc)
    print(json.dumps(result))
    sys.exit(1)
finally:
    rec = None
    gc.collect()
PYEOF
