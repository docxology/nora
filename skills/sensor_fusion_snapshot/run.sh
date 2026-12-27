#!/bin/sh

TEMP="unknown"
for t in /sys/class/thermal/thermal_zone*/temp; do
  if [ -f "$t" ]; then
    TEMP="$(cat "$t" 2>/dev/null | head -n 1)"
    break
  fi
done

MEM_AVAIL="$(awk '/MemAvailable:/ {print $2}' /proc/meminfo 2>/dev/null || true)"
VIDEO_COUNT="$(ls /dev/video* 2>/dev/null | wc -l | tr -d ' ')"
I2C_COUNT="unknown"
if command -v i2cdetect >/dev/null 2>&1; then
  I2C_COUNT="$(i2cdetect -y -r 1 2>/dev/null | grep -Eo '[0-9a-f][0-9a-f]' | wc -l | tr -d ' ')"
fi
RECENT_DMESG="$(dmesg 2>/dev/null | tail -n 5 | tr '\n' ' ')"
TIMESTAMP="$(date -Iseconds 2>/dev/null || date)"

python3 - "$TIMESTAMP" "$TEMP" "${MEM_AVAIL:-unknown}" "$VIDEO_COUNT" "$I2C_COUNT" "$RECENT_DMESG" <<'PY'
import json
import sys

timestamp, temp, mem_avail, video_count, i2c_count, recent_dmesg = sys.argv[1:7]
print(json.dumps({
    "status": "success",
    "timestamp": timestamp,
    "temperature_raw": temp,
    "mem_available_kb": mem_avail,
    "video_device_count": video_count,
    "i2c_device_count": i2c_count,
    "recent_dmesg": recent_dmesg,
}))
PY
