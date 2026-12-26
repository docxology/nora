#!/usr/bin/env python3
"""Bring a measured value to a target, using what was learned by experiment.

``equipment.json`` beside this file holds the control, the reader, the range
that was tried and the measured response. A request outside that range is
refused: nothing is known there.
"""

import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path


def frontmatter(path):
    meta = {}
    for line in path.read_text(encoding="utf-8").split("---", 2)[1].splitlines():
        if ":" in line and not line.startswith((" ", "-", "#")):
            key, value = line.split(":", 1)
            meta[key.strip()] = value.strip().strip("\"'")
    return meta


def call_skill(skills_dir, name, params, timeout=60):
    """Run an installed skill the way the executor does."""
    if not str(name).replace("-", "_").replace("_", "a").isalnum():
        raise ValueError(f"unsafe skill name: {name}")
    folder = Path(skills_dir) / name
    meta = frontmatter(folder / "SKILL.md")
    command = (folder / meta.get("command", "./run.sh")).resolve()
    if folder.resolve() not in command.parents:
        raise ValueError(f"the command of {name} is outside its folder")
    environment, data, arguments = dict(os.environ), b"", [str(command)]
    if meta.get("exec_type") == "python":
        arguments = [sys.executable, str(command)]
    if meta.get("input_format", "env") == "stdin" or meta.get("exec_type") == "python":
        data = json.dumps(params).encode()
    elif meta.get("input_format") == "args":
        arguments += [f"--{key}={value}" for key, value in params.items()]
    else:
        environment.update({f"SKILL_{key.upper()}": str(value) for key, value in params.items()})
    done = subprocess.run(arguments, input=data, env=environment, cwd=folder,
                          capture_output=True, timeout=timeout, check=False)
    text = done.stdout.decode("utf-8", "replace")
    try:
        result = json.loads(text[text.index("{"):text.rindex("}") + 1])
    except ValueError:
        detail = done.stderr.decode("utf-8", "replace").strip()[-200:]
        raise ValueError(f"{name} answered without JSON{': ' + detail if detail else ''}")
    if done.returncode or str(result.get("status")) in {"error", "failed", "skipped"}:
        raise ValueError(f"{name}: {result.get('error') or result.get('reason') or result.get('status')}")
    return result


def pluck(record, key):
    for part in str(key).split("."):
        record = record[part]
    return float(record)


class Bench:
    """One control and one reading, used the same way in learning and in use."""

    def __init__(self, skills_dir, spec, sleep=time.sleep):
        self.skills_dir, self.spec, self.sleep = skills_dir, spec, sleep

    def set(self, value):
        control = self.spec["control"]
        if not control["min"] <= value <= control["max"]:
            raise ValueError(f"{value:g} is outside the allowed range")
        value = int(round(value)) if control.get("whole_numbers") else value
        call_skill(self.skills_dir, control["skill"],
                   {**(control.get("params") or {}), control["parameter"]: value})
        return value

    def measure(self, settle=True):
        observe = self.spec["observe"]
        if settle:
            self.sleep(float(self.spec.get("settle_seconds", 2)))
        return statistics.median(
            pluck(call_skill(self.skills_dir, observe["skill"], observe.get("params") or {}),
                  observe["key"])
            for _ in range(int(self.spec.get("readings", 3))))


def interpolate(points, x):
    """Piecewise straight line through (x, y) points sorted by x."""
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if x0 <= x <= x1:
            return y0 if x1 == x0 else y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    raise ValueError(f"{x:g} is outside what was learned "
                     f"({points[0][0]:g} to {points[-1][0]:g})")


def main():
    try:
        folder = Path(__file__).resolve().parent
        saved = json.loads((folder / "equipment.json").read_text())
        params = json.loads(sys.stdin.read() or "{}")
        bench = Bench(folder.parent, saved["bench"])
        if params.get("target") is not None:
            if not saved["one_direction"]:
                raise ValueError("this response turns back on itself: give a setting, not a target")
            setting = interpolate(saved["setting_for"], float(params["target"]))
        elif params.get("setting") is not None:
            setting = float(params["setting"])
        else:
            raise ValueError("give a target or a setting")
        expected = interpolate(saved["response"], setting)
        setting = bench.set(setting)
        value = bench.measure()
        print(json.dumps({
            "status": "success", "setting": setting, "expected": round(expected, 6),
            "measured": value, "as_learned": abs(value - expected) <= saved["tolerance"],
        }))
        return 0
    except Exception as exc:
        print(json.dumps({"status": "error", "error": str(exc)}))
        return 1


if __name__ == "__main__":
    sys.exit(main())
