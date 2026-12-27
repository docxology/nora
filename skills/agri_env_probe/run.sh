#!/bin/sh
# Generic I2C Environmental Probe for LicheeRV Nano
# Example: Reading an SHT3x or AHT20 sensor on /dev/i2c-1
exec python3 - <<'PY'
import json
import os
import re
import shutil
import subprocess
import sys

BUS = os.environ.get("SKILL_BUS", "/dev/i2c-1")
ADDR = os.environ.get("SKILL_ADDRESS", "0x44")


def emit(payload, code):
    print(json.dumps(payload))
    sys.exit(code)


if not re.fullmatch(r"(?:/dev/i2c-)?[0-9]+", BUS):
    emit({"status": "error", "message": "bus must look like /dev/i2c-1 or a bus number", "bus": BUS}, 1)
if not re.fullmatch(r"0x[0-9a-fA-F]{2}", ADDR):
    emit({"status": "error", "message": "address must look like 0x44", "address": ADDR}, 1)
if not shutil.which("i2cget"):
    emit({"status": "error", "message": "i2c-tools not found. Run 'apt-get install i2c-tools'"}, 1)

proc = subprocess.run(["i2cget", "-y", BUS, ADDR, "0x00"], capture_output=True, text=True)
if proc.returncode == 0:
    emit({
        "status": "ok",
        "sensor": "i2c-device",
        "raw_data": proc.stdout.strip(),
        "bus": BUS,
        "address": ADDR,
    }, 0)

bus_number = BUS.rsplit("-", 1)[-1] if "/dev/i2c-" in BUS else BUS
scan = ""
if shutil.which("i2cdetect"):
    detected = subprocess.run(["i2cdetect", "-y", "-r", bus_number], capture_output=True, text=True)
    if detected.returncode == 0:
        lines = [
            line for line in detected.stdout.splitlines()
            if line.strip() and not line.lstrip().startswith("0 1 2 3 4 5 6 7") and not line.startswith("00:")
        ]
        scan = "\n".join(lines)
emit({
    "status": "offline",
    "bus": BUS,
    "address": ADDR,
    "raw_data_error": proc.stderr.strip()[-300:],
    "bus_scan": scan,
}, 1)
PY
