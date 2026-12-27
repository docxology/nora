#!/usr/bin/env python3
"""Bring a measured value to a target, using what was learned by experiment.

``equipment.json`` beside this file holds the control, the reader, the range
that was tried and the measured response. A request outside that range is
refused: nothing is known there.
"""

import json
import math
import os
import pwd
import re
import resource
import signal
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path


DEFAULT_OUTPUT_LIMIT = 4 * 1024 * 1024


class SandboxViolation(RuntimeError):
    fatal = True


def unprivileged_identity():
    """Return an unprivileged (uid, gid) when running as root, else None."""
    if os.geteuid() != 0:
        return None
    for name in ("nobody", "nogroup", "daemon"):
        try:
            entry = pwd.getpwnam(name)
        except KeyError:
            continue
        uid, gid = int(entry.pw_uid), int(entry.pw_gid)
        if uid == 0 or gid == 0:
            continue
        if uid < 0 or gid < 0:
            uid, gid = 65534, 65534
        return uid, gid
    raise SandboxViolation("refusing to run candidate skill as root: no unprivileged user is available")


def _apply_sandbox(spec):
    os.umask(0o077)
    try:
        _, hard = resource.getrlimit(resource.RLIMIT_CORE)
        resource.setrlimit(resource.RLIMIT_CORE, (0, hard if hard != resource.RLIM_INFINITY else 0))
    except (ValueError, OSError, AttributeError):
        pass

    def lower(kind, value):
        try:
            _, hard = resource.getrlimit(kind)
            if hard != resource.RLIM_INFINITY:
                value = min(value, hard)
            resource.setrlimit(kind, (value, value))
        except (ValueError, OSError, AttributeError):
            pass

    if spec.get("cpu_seconds"):
        lower(resource.RLIMIT_CPU, max(1, int(spec["cpu_seconds"])))
    if spec.get("memory_bytes"):
        lower(resource.RLIMIT_AS, int(spec["memory_bytes"]))
    if spec.get("fsize_bytes"):
        lower(resource.RLIMIT_FSIZE, int(spec["fsize_bytes"]))
    if spec.get("max_processes"):
        lower(resource.RLIMIT_NPROC, int(spec["max_processes"]))
    uid, gid = spec.get("uid"), spec.get("gid")
    if uid is not None and gid is not None and os.geteuid() == 0:
        try:
            os.setgroups([])
        except OSError:
            pass
        os.setgid(int(gid))
        os.setuid(int(uid))


def _kill_process_group(pgid, wait=1.0):
    try:
        os.killpg(pgid, signal.SIGKILL)
    except ProcessLookupError:
        return True
    except PermissionError:
        return False
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        try:
            os.killpg(pgid, 0)
        except ProcessLookupError:
            return True
        except PermissionError:
            return False
        time.sleep(0.01)
    try:
        os.killpg(pgid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return True
    except PermissionError:
        return False
    return False


def _run_process(arguments, stdin_data, cwd, environment, timeout, sandbox):
    output_limit = int((sandbox or {}).get("output_limit") or DEFAULT_OUTPUT_LIMIT)
    stdin_file = tempfile.TemporaryFile()
    stdout_file = tempfile.TemporaryFile()
    stderr_file = tempfile.TemporaryFile()
    try:
        stdin_file.write(stdin_data)
        stdin_file.seek(0)
        preexec_fn = None
        if sandbox is not None:
            def preexec_fn():
                _apply_sandbox(sandbox)
        proc = subprocess.Popen(
            arguments,
            stdin=stdin_file,
            stdout=stdout_file,
            stderr=stderr_file,
            cwd=cwd,
            env=environment,
            start_new_session=True,
            preexec_fn=preexec_fn,
            close_fds=True,
        )
        try:
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                try:
                    proc.kill()
                except OSError:
                    pass
                proc.wait()
            _kill_process_group(proc.pid, wait=2.0)
            exc = subprocess.TimeoutExpired(arguments, timeout)
            exc.fatal = True
            raise exc
        except BaseException:
            _kill_process_group(proc.pid, wait=2.0)
            raise
        try:
            os.killpg(proc.pid, 0)
            group_alive = True
        except ProcessLookupError:
            group_alive = False
        except PermissionError:
            group_alive = True
        if group_alive:
            killed = _kill_process_group(proc.pid)
            if sandbox is not None:
                raise SandboxViolation(
                    "skill left a surviving child process" if killed
                    else "skill left a surviving child process that could not be stopped"
                )
        returncode = proc.returncode
        stdout_file.seek(0)
        stdout_data = stdout_file.read(output_limit + 1)
        stderr_file.seek(0)
        stderr_data = stderr_file.read(output_limit + 1)
        if len(stdout_data) > output_limit or len(stderr_data) > output_limit:
            raise SandboxViolation(f"skill output exceeded {output_limit} bytes")
        return returncode, stdout_data, stderr_data
    finally:
        for handle in (stdin_file, stdout_file, stderr_file):
            try:
                handle.close()
            except OSError:
                pass


def frontmatter(path):
    meta = {}
    for line in path.read_text(encoding="utf-8").split("---", 2)[1].splitlines():
        if ":" in line and not line.startswith((" ", "-", "#")):
            key, value = line.split(":", 1)
            meta[key.strip()] = value.strip().strip("\"'")
    return meta


def call_skill(skills_dir, name, params, timeout=60, sandbox=None):
    """Run an installed skill the way the executor does."""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", str(name)):
        raise ValueError(f"unsafe skill name: {name}")
    folder = Path(skills_dir) / name
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError(f"the skill {name} is not a real directory")
    if (folder / "SKILL.md").is_symlink():
        raise ValueError(f"the SKILL.md of {name} must not be a symlink")
    meta = frontmatter(folder / "SKILL.md")
    requested = folder / meta.get("command", "./run.sh")
    if requested.is_symlink():
        raise ValueError(f"the command of {name} must not be a symlink")
    command = requested.resolve()
    if folder.resolve() not in command.parents:
        raise ValueError(f"the command of {name} is outside its folder")
    if sandbox is None:
        environment = dict(os.environ)
    else:
        environment = dict(sandbox.get("env") or {})
    data, arguments = b"", [str(command)]
    if meta.get("exec_type") == "python":
        arguments = [sys.executable, str(command)]
    if meta.get("input_format", "env") == "stdin" or meta.get("exec_type") == "python":
        data = json.dumps(params).encode()
    elif meta.get("input_format") == "args":
        arguments += [f"--{key}={value}" for key, value in params.items()]
    else:
        environment.update({f"SKILL_{key.upper()}": str(value) for key, value in params.items()})
    returncode, stdout_data, stderr_data = _run_process(
        arguments, data, folder, environment, timeout, sandbox
    )
    text = stdout_data.decode("utf-8", "replace")
    try:
        result = json.loads(text[text.index("{"):text.rindex("}") + 1])
    except ValueError:
        detail = stderr_data.decode("utf-8", "replace").strip()[-200:]
        raise ValueError(f"{name} answered without JSON{': ' + detail if detail else ''}")
    if returncode or str(result.get("status")) in {"error", "failed", "skipped"}:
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
        try:
            number = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"{value!r} is not a number")
        if not math.isfinite(number):
            raise ValueError(f"{value!r} is not a finite number")
        low, high = float(control["min"]), float(control["max"])
        if control.get("whole_numbers"):
            rounded = int(round(number))
            if not (low <= rounded <= high):
                raise ValueError(
                    f"{number:g} rounds to {rounded}, outside the allowed range"
                )
            value = rounded
        else:
            if not (low <= number <= high):
                raise ValueError(f"{number:g} is outside the allowed range")
            value = number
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
        equipment_path = folder / "equipment.json"
        if equipment_path.is_symlink():
            raise ValueError("equipment.json must not be a symlink")
        saved = json.loads(equipment_path.read_text())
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
