#!/bin/sh
# npu_inspect/run.sh — Check NPU status using native tools
# Usage: SKILL_MODEL_PATH=/path/to/model.cvimodel ./run.sh
exec python3 - <<'PY'
import json
import os
import subprocess

TPU_DEV = "/dev/cvitpu0"
STATUS = "missing"
PROBE_INFO = ""
LD_LIBRARY_PATH = "/root/libs_patch/tpu_sdk_libs:/root/libs_patch/lib:/root/libs_patch/middleware_v2:/root/libs_patch/middleware_v2_3rd:/root/libs_patch:/root/libs_patch/opencv:/lib:/lib64"

if os.path.exists(TPU_DEV):
    STATUS = "available"
    model_path = os.environ.get("SKILL_MODEL_PATH", "")
    if model_path and os.path.isfile(model_path):
        try:
            env = os.environ.copy()
            env["LD_LIBRARY_PATH"] = LD_LIBRARY_PATH
            env["SDK_PATCH"] = "/root/libs_patch"
            proc = subprocess.run(
                ["/usr/bin/cvimodel_tool", "-i", model_path],
                capture_output=True,
                text=True,
                errors="replace",
                timeout=5,
                env=env,
            )
            output = (proc.stdout + "\n" + proc.stderr).splitlines()
            lines = [
                line.strip() for line in output
                if any(token in line for token in ("Chip", "Version", "Output")) and line.strip()
            ]
            PROBE_INFO = " ".join(lines)
        except Exception as exc:
            PROBE_INFO = f"probe failed: {exc}"

print(json.dumps({
    "device": TPU_DEV,
    "status": STATUS,
    "probe": PROBE_INFO or "N/A",
    "libs": LD_LIBRARY_PATH,
}))
PY
