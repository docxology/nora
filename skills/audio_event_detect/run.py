#!/usr/bin/env python3
import array
import json
import math
import os
import sys
import tempfile
import wave


LEGACY_AUDIO_FILES = (
    "/tmp/capture.wav",
    "/tmp/record.wav",
    "/tmp/test_audio.wav",
    "/tmp/environment_event.wav",
    "/tmp/audio.wav",
    "/tmp/test_mic.wav",
)


def split_env(name):
    value = os.environ.get(name, "")
    return [part.strip() for part in value.replace(",", os.pathsep).split(os.pathsep) if part.strip()]


def allowed_read_roots():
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


def confined_read_path(path, roots):
    if not isinstance(path, str) or not path or any(ch in path for ch in ("\x00", "\n", "\r")):
        return None
    if not os.path.isabs(path) or ".." in path.split("/"):
        return None
    try:
        real = os.path.realpath(path)
    except OSError:
        return None
    if real in {os.path.realpath(item) for item in LEGACY_AUDIO_FILES}:
        return real
    for root in roots:
        try:
            if os.path.commonpath([real, root]) == root:
                return real
        except ValueError:
            continue
    return None


def decode_samples(frames, width):
    if width == 1:
        return [byte - 128 for byte in frames]
    if width == 2:
        samples = array.array("h")
        samples.frombytes(frames[: len(frames) - (len(frames) % 2)])
        if sys.byteorder != "little":
            samples.byteswap()
        return samples
    if width == 4:
        samples = array.array("i")
        if samples.itemsize != 4:
            raise ValueError("4-byte WAV samples are not supported by this array type")
        samples.frombytes(frames[: len(frames) - (len(frames) % 4)])
        if sys.byteorder != "little":
            samples.byteswap()
        return samples
    if width == 3:
        samples = []
        usable = len(frames) - (len(frames) % 3)
        for offset in range(0, usable, 3):
            value = frames[offset] | (frames[offset + 1] << 8) | (frames[offset + 2] << 16)
            if value & 0x800000:
                value -= 0x1000000
            samples.append(value)
        return samples
    raise ValueError(f"unsupported sample width: {width}")


def main():
    try:
        params = json.load(sys.stdin)
    except Exception:
        params = {}
    if not isinstance(params, dict):
        params = {}
    path = params.get("audio_path", "/tmp/capture.wav")

    try:
        threshold = float(params.get("threshold_rms", 600))
        if not isinstance(path, str) or not path:
            raise ValueError("audio_path must be a non-empty string")
        audio_real = confined_read_path(path, allowed_read_roots())
        if audio_real is None:
            raise ValueError("audio path is outside allowed media roots")
        with wave.open(audio_real, "rb") as wf:
            width = wf.getsampwidth()
            rate = wf.getframerate()
            channels = wf.getnchannels()
            frames = wf.readframes(wf.getnframes())
        samples = decode_samples(frames, width)
        if len(samples):
            rms = int(math.sqrt(sum(float(v) * v for v in samples) / len(samples)))
            peak = max(abs(v) for v in samples)
        else:
            rms = 0
            peak = 0
        print(json.dumps({
            "status": "success",
            "audio_path": path,
            "sample_rate": rate,
            "channels": channels,
            "rms": rms,
            "peak": peak,
            "event_detected": rms >= threshold,
            "threshold_rms": threshold,
        }))
    except Exception as exc:
        print(json.dumps({"status": "error", "audio_path": path, "message": str(exc)}))
        sys.exit(1)


if __name__ == "__main__":
    main()
