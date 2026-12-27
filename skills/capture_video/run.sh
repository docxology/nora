#!/bin/sh
# capture_video/run.sh — record a short clip with ffmpeg through a fresh temporary file.
set -u

DURATION="${SKILL_DURATION:-5}"
OUTPUT_PATH="${SKILL_OUTPUT_PATH:-/tmp/capture.mp4}"
FPS="${SKILL_FPS:-15}"

BASE_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
SKILLS_DIR="$(dirname "$BASE_DIR")"

exec python3 - "$DURATION" "$FPS" "$OUTPUT_PATH" "$SKILLS_DIR" <<'PY'
import json
import os
import secrets
import stat
import subprocess
import sys
import tempfile
from pathlib import Path


duration_raw, fps_raw, output_raw = sys.argv[1], sys.argv[2], sys.argv[3]
SKILLS_ROOT = Path(sys.argv[4]).resolve()
LEGACY_OUTPUTS = ("/tmp/capture.mp4", "/tmp/test_video.mp4")
PROTECTED_NAMES = {
    "program.yaml", "nora.env", ".env", "agent_config.yaml", "equipment.json",
    "proactive_field.db", "proposals.db", "config", "configuration",
}
PROTECTED_SUFFIXES = {
    ".yaml", ".yml", ".env", ".db", ".sqlite", ".json", ".jsonl", ".toml", ".ini", ".conf", ".cfg",
}


def fail(message, log=""):
    payload = {"status": "error", "message": message}
    if log:
        payload["log"] = log[-2000:]
    print(json.dumps(payload))
    raise SystemExit(1)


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


def main():
    try:
        try:
            duration_value = float(duration_raw)
        except ValueError:
            raise ValueError("duration must be an integer")
        if not duration_value.is_integer() or not (1 <= int(duration_value) <= 300):
            raise ValueError("duration must be an integer between 1 and 300 seconds")
        duration = int(duration_value)
        try:
            fps = int(fps_raw)
        except ValueError:
            raise ValueError("fps must be an integer")
        if not (1 <= fps <= 120):
            raise ValueError("fps must be an integer between 1 and 120")
        resolved = validate_output(output_raw)
        display_path = str(Path(output_raw))
    except Exception as exc:
        fail(str(exc))

    parent = resolved.parent
    suffix = resolved.suffix if resolved.suffix.replace(".", "").isalnum() else ".mp4"
    temporary = parent / f".{resolved.stem}.{os.getpid()}.{secrets.token_hex(6)}{suffix}"
    log_path = parent / f".{resolved.stem}.{os.getpid()}.{secrets.token_hex(6)}.log"

    try:
        fd = os.open(
            temporary,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
            0o600,
        )
        os.close(fd)
        command = [
            "ffmpeg", "-y", "-f", "v4l2", "-video_size", "320x240", "-i", "/dev/video0",
            "-t", str(duration), "-r", str(fps), "-c:v", "libx264", "-preset", "ultrafast",
            "-pix_fmt", "yuv420p", str(temporary),
        ]
        with open(log_path, "wb") as log_handle:
            done = subprocess.run(
                command, stdout=log_handle, stderr=subprocess.STDOUT, timeout=55, check=False
            )
        if done.returncode != 0:
            log = ""
            if os.path.lexists(log_path) and not os.path.islink(log_path):
                log = Path(log_path).read_text(encoding="utf-8", errors="replace")
            fail(f"ffmpeg failed with exit code {done.returncode}", log)
        info = os.lstat(temporary)
        if not stat.S_ISREG(info.st_mode) or info.st_size <= 0:
            fail("ffmpeg produced no video output")
        if resolved.is_symlink():
            fail("output_path must not be a symlink")
        os.replace(temporary, resolved)
        os.chmod(resolved, 0o600)
        temporary = None
        print(json.dumps({
            "status": "success",
            "path": display_path,
            "duration": duration,
            "size": info.st_size,
        }))
        return 0
    except SystemExit:
        raise
    except Exception as exc:
        fail(str(exc))
    finally:
        for path in (temporary, log_path):
            if path and os.path.lexists(path):
                try:
                    os.unlink(path)
                except OSError:
                    pass


if __name__ == "__main__":
    sys.exit(main())
PY
