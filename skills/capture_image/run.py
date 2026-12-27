#!/usr/bin/env python3
"""
capture_image - Fixed 320x240 camera capture via maix library.
Uses ION heap memory (not CMA). Single atomic operation.
"""
import gc
import json
import os
import secrets
import stat
import sys
import tempfile
from pathlib import Path

try:
    from maix import camera, image
except ImportError:
    class MockCamera:
        def __init__(self, *args, **kwargs):
            pass

        def read(self):
            return None

    camera = type("Mock", (), {"Camera": MockCamera})()


SKILLS_ROOT = Path(__file__).resolve().parents[1]
LEGACY_OUTPUTS = (
    "/tmp/capture.jpg",
    "/tmp/test_photo.jpg",
    "/tmp/test_capture.jpg",
    "/tmp/sync_frame.jpg",
    "/tmp/frame.jpg",
)
PROTECTED_NAMES = {
    "program.yaml", "nora.env", ".env", "agent_config.yaml", "equipment.json",
    "proactive_field.db", "proposals.db", "config", "configuration",
}
PROTECTED_SUFFIXES = {
    ".yaml", ".yml", ".env", ".db", ".sqlite", ".json", ".jsonl", ".toml", ".ini", ".conf", ".cfg",
}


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
    result = {"status": "error", "message": ""}
    cam = None
    img = None
    temporary = None

    try:
        width = 320
        height = 240
        output_raw = "/tmp/capture.jpg"
        text = sys.stdin.read().strip()
        params = json.loads(text) if text else {}
        if not isinstance(params, dict):
            raise ValueError("parameters must be a JSON object")
        output_raw = params.get("output_path", "/tmp/capture.jpg")
        output_path = validate_output(output_raw)
        display_path = str(Path(output_raw))

        # CRITICAL: Hardcap to 320x240 for ION heap stability
        width = 320
        height = 240

        # Initialize camera with 2 buffers (ION heap, not CMA)
        cam = camera.Camera(width, height, buff_num=2)

        # Read frame
        img = cam.read()
        if img is None:
            raise RuntimeError("camera.read() returned None")

        suffix = output_path.suffix if output_path.suffix.replace(".", "").isalnum() else ".jpg"
        temporary = output_path.parent / (
            f".{output_path.stem}.{os.getpid()}.{secrets.token_hex(6)}{suffix}"
        )
        fd = os.open(
            temporary,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
            0o600,
        )
        os.close(fd)
        img.save(str(temporary))
        info = os.lstat(temporary)
        if not stat.S_ISREG(info.st_mode) or info.st_size <= 0:
            raise RuntimeError("camera saved no image data")
        if output_path.is_symlink():
            raise ValueError("output_path must not be a symlink")
        os.replace(temporary, output_path)
        os.chmod(output_path, 0o600)
        temporary = None

        result = {
            "status": "success",
            "path": display_path,
            "width": width,
            "height": height,
            "size": info.st_size,
            "format": "JPEG",
        }
        print(json.dumps(result))
        return 0

    except Exception as exc:
        result["message"] = str(exc)
        print(json.dumps(result))
        return 1
    finally:
        if temporary and os.path.lexists(temporary):
            try:
                os.unlink(temporary)
            except OSError:
                pass
        # CRITICAL: Explicit ION heap cleanup
        cam = None
        img = None
        gc.collect()


if __name__ == "__main__":
    sys.exit(main())
