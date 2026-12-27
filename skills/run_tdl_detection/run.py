#!/usr/bin/env python3
"""
run_tdl_detection - NPU-accelerated detection using CVI TDL SDK on SG2002

Takes JSON via stdin or file path via argv[1].
Uses pre-compiled TDL SDK executables.

Working modes:
  - fd: Face Detection using scrfd model ✅
  - hand_cls: Hand Classification (partial) ⚠️
"""
import json
import os
import subprocess
import sys


DEFAULT_MODEL = "/root/cvitek-tdl-sdk-sg200x/cvimodel/scrfd_768_432_int8_1x.cvimodel"
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SKILLS_DIR = os.path.dirname(SCRIPT_DIR)
ENGINE_ROOTS = (
    os.path.join(SKILLS_DIR, "vision_npu"),
    os.path.join(SKILLS_DIR, "vision-npu"),
    "/root/.picoclaw/workspace/skills/vision_npu",
    "/root/.picoclaw/workspace/skills/vision-npu",
)


def emit(payload, code):
    print(json.dumps(payload))
    sys.exit(code)


def as_bool(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return bool(value)


def trusted_engine(path, expected_name):
    """Accept only an expected engine file inside a fixed vision_npu directory.

    An admin-provided environment override is subject to the same containment,
    ownership and permission checks as the built-in paths.
    """
    if not path or os.path.basename(path) != expected_name:
        return ""
    try:
        real = os.path.realpath(path)
    except OSError:
        return ""
    contained = False
    for root in ENGINE_ROOTS:
        try:
            root_real = os.path.realpath(root)
            if os.path.commonpath([real, root_real]) == root_real:
                contained = True
                break
        except ValueError:
            continue
    if not contained or not os.path.isfile(real):
        return ""
    try:
        stat = os.stat(real)
    except OSError:
        return ""
    if stat.st_mode & 0o022:
        return ""
    if stat.st_uid not in (0, os.geteuid()):
        return ""
    return real


def first_trusted(candidates):
    for path, expected_name in candidates:
        chosen = trusted_engine(path, expected_name)
        if chosen:
            return chosen
    return ""


INFERENCE_ENGINE = first_trusted([
    (os.environ.get("SKILL_TDL_INFERENCE_ENGINE", ""), "run_tdl_inference.py"),
    (os.path.join(SKILLS_DIR, "vision_npu", "run_tdl_inference.py"), "run_tdl_inference.py"),
    (os.path.join(SKILLS_DIR, "vision-npu", "run_tdl_inference.py"), "run_tdl_inference.py"),
    ("/root/.picoclaw/workspace/skills/vision_npu/run_tdl_inference.py", "run_tdl_inference.py"),
    ("/root/.picoclaw/workspace/skills/vision-npu/run_tdl_inference.py", "run_tdl_inference.py"),
])
PIPELINE_ENGINE = first_trusted([
    (os.environ.get("SKILL_TDL_PIPELINE_ENGINE", ""), "pipeline_analyze.py"),
    (os.path.join(SKILLS_DIR, "vision_npu", "pipeline_analyze.py"), "pipeline_analyze.py"),
    (os.path.join(SKILLS_DIR, "vision-npu", "pipeline_analyze.py"), "pipeline_analyze.py"),
    ("/root/.picoclaw/workspace/skills/vision_npu/pipeline_analyze.py", "pipeline_analyze.py"),
    ("/root/.picoclaw/workspace/skills/vision-npu/pipeline_analyze.py", "pipeline_analyze.py"),
])


def run_engine(engine, payload, timeout, detail):
    try:
        result = subprocess.run(
            [sys.executable, engine],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        emit({"status": "error", "message": "TDL engine timed out", **detail}, 1)
    except Exception as exc:
        emit({"status": "error", "message": f"TDL engine could not be run: {exc}", **detail}, 1)
    parsed = None
    try:
        parsed = json.loads(result.stdout)
    except Exception:
        parsed = None
    if not isinstance(parsed, dict):
        emit({
            "status": "error",
            "message": "TDL engine did not return a JSON object",
            "returncode": result.returncode,
            "stdout": result.stdout[-500:],
            "stderr": result.stderr[-500:],
            **detail,
        }, 1)
    status = parsed.get("status")
    if result.returncode != 0:
        parsed.setdefault("status", "error")
        parsed.setdefault("message", result.stderr[-500:] or "TDL engine failed")
        parsed["returncode"] = result.returncode
        emit(parsed, 1)
    emit(parsed, 1 if status in ("error", "failed", "partial", "partial_success") else 0)


def main():
    params = {}
    try:
        params = json.load(sys.stdin)
    except Exception:
        if len(sys.argv) > 1:
            try:
                with open(sys.argv[1]) as f:
                    params = json.load(f)
            except Exception:
                params = {"image_path": sys.argv[1]}
    if not isinstance(params, dict):
        params = {}

    mode = params.get("mode", "fd")
    image_path = params.get("image_path", params.get("image"))
    capture = as_bool(params.get("capture", False))
    model_path = params.get("model_path") or DEFAULT_MODEL

    if capture or not image_path:
        if not PIPELINE_ENGINE:
            emit({
                "status": "error",
                "message": "TDL pipeline engine not found",
                "searched": "vision_npu/pipeline_analyze.py and legacy vision-npu paths",
                "mode": mode,
            }, 1)
        if not isinstance(model_path, str) or not os.path.isfile(model_path):
            emit({
                "status": "error",
                "message": "TDL model not found",
                "model_path": model_path,
                "mode": mode,
            }, 1)
        input_data = {
            "capture_source": 1,
            "mode": mode,
            "image_path": image_path,
            "model_path": model_path,
        }
        run_engine(PIPELINE_ENGINE, input_data, 60, {"mode": mode, "model_path": model_path})
    else:
        if not INFERENCE_ENGINE:
            emit({
                "status": "error",
                "message": "TDL inference engine not found",
                "searched": "vision_npu/run_tdl_inference.py and legacy vision-npu paths",
                "mode": mode,
                "image_path": image_path,
            }, 1)
        if not isinstance(model_path, str) or not os.path.isfile(model_path):
            emit({
                "status": "error",
                "message": "TDL model not found",
                "model_path": model_path,
                "image_path": image_path,
                "mode": mode,
            }, 1)
        input_data = {"mode": mode, "image_path": image_path, "model_path": model_path}
        run_engine(INFERENCE_ENGINE, input_data, 35, {"mode": mode, "model_path": model_path})


if __name__ == "__main__":
    main()
