#!/usr/bin/env python3
import collections
import json
import os
import sys


LEGACY_JOURNAL_DIRS = ("/tmp/monitors", "/opt/nora/monitors")


def get_path(dct, path):
    cur = dct
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def numeric(v):
    try:
        return float(v)
    except Exception:
        return None


def split_env(name):
    value = os.environ.get(name, "")
    return [part.strip() for part in value.replace(",", os.pathsep).split(os.pathsep) if part.strip()]


def allowed_read_roots():
    raw_roots = []
    for var in ("NORA_JOURNAL_DIRS", "NORA_TRUSTED_ROOTS"):
        raw_roots.extend(split_env(var))
    state_dir = os.environ.get("NORA_STATE_DIR", "").strip()
    if state_dir:
        raw_roots.append(os.path.join(state_dir, "media"))
    raw_roots.extend(LEGACY_JOURNAL_DIRS)
    resolved = []
    for root in raw_roots:
        try:
            real = os.path.realpath(root)
        except OSError:
            continue
        if real and real not in resolved:
            resolved.append(real)
    return resolved


def is_confined(path, roots):
    if not isinstance(path, str) or not path or any(ch in path for ch in ("\x00", "\n", "\r")):
        return False
    if not os.path.isabs(path) or ".." in path.split("/"):
        return False
    try:
        real = os.path.realpath(path)
    except OSError:
        return False
    for root in roots:
        try:
            if os.path.commonpath([real, root]) == root:
                return True
        except ValueError:
            continue
    return False


def fail(message, journal_path, **extra):
    payload = {"status": "error", "message": message, "journal_path": journal_path}
    payload.update(extra)
    print(json.dumps(payload))
    sys.exit(1)


def main():
    try:
        params = json.load(sys.stdin)
    except Exception:
        params = {}
    if not isinstance(params, dict):
        params = {}
    journal_path = params.get("journal_path", "/tmp/monitors/grape_growth.jsonl")
    tail_raw = params.get("tail", 200)
    try:
        if isinstance(tail_raw, bool):
            raise ValueError("boolean is not an integer")
        tail = int(tail_raw)
    except (TypeError, ValueError):
        fail("tail must be a non-negative integer", journal_path, tail=tail_raw)
    if tail < 0:
        fail("tail must be a non-negative integer", journal_path, tail=tail)

    if not isinstance(journal_path, str) or not journal_path:
        fail("journal_path must be a non-empty string", journal_path)
    if not is_confined(journal_path, allowed_read_roots()):
        fail("journal path is outside allowed read roots", journal_path)
    if not os.path.isfile(journal_path):
        fail("journal not found", journal_path)

    rows = []
    if tail > 0:
        parsed = collections.deque(maxlen=tail)
        try:
            with open(journal_path, encoding="utf-8", errors="replace") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        value = json.loads(line)
                    except Exception:
                        continue
                    if isinstance(value, dict):
                        parsed.append(value)
        except OSError as exc:
            fail(f"could not read journal: {exc}", journal_path)
        rows = list(parsed)

    fields = {
        "object_count": "result.object_count",
        "green_ratio": "result.color.green_ratio",
        "purple_ratio": "result.color.purple_ratio",
        "yellow_ratio": "result.color.yellow_ratio",
        "brown_ratio": "result.color.brown_ratio",
        "ripeness_estimate": "result.color.ripeness_estimate",
        "stress_estimate": "result.color.stress_estimate",
    }
    trends = {}
    for name, path in fields.items():
        series = [numeric(get_path(row, path)) for row in rows]
        series = [v for v in series if v is not None]
        if not series:
            continue
        trends[name] = {
            "first": series[0],
            "last": series[-1],
            "min": min(series),
            "max": max(series),
            "delta": series[-1] - series[0],
            "samples": len(series),
        }

    print(json.dumps({
        "status": "success",
        "journal_path": journal_path,
        "count": len(rows),
        "first_timestamp": rows[0].get("timestamp") if rows else None,
        "last_timestamp": rows[-1].get("timestamp") if rows else None,
        "trends": trends,
    }))


if __name__ == "__main__":
    main()
