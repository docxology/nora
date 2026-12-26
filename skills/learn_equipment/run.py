#!/usr/bin/env python3
"""Learn equipment by experiment, and save what was learned as skills.

find    list what is connected
learn   try ways to read a device until one passes every check twice in a row
        (``learn`` with ``candidate_path`` tests a reader somebody else wrote)
control vary a control and measure its effect until the response is predictable
observe take one reading from every learned instrument into its journal
round   find, learn what is new, observe, and run one research cycle
list    learned skills, and devices that still need a reader

Each experiment is written down, also the failed ones. A saved skill carries
the experiments that support it.
"""

import datetime as dt
import glob
import json
import math
import os
import random
import re
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import controller  # noqa: E402
import reader  # noqa: E402

DEFAULTS = {
    "root": "/",
    "skills_dir": os.environ.get("NORA_SKILLS_DIR") or str(HERE.parent),
    "state_dir": os.environ.get("NORA_EQUIPMENT_DIR") or "/root/.picoclaw/workspace/equipment",
    "journal_dir": (os.environ.get("NORA_JOURNAL_DIRS") or "/tmp/monitors").split(",")[0],
}
BAUDS = (115200, 9600, 57600, 38400, 19200)
FORMS = ("json", "named", "columns")
# A reading outside these limits means that the way of reading is wrong.
LIMITS = {"_c": (-80, 1300), "_percent": (0, 100), "_kpa": (0, 2000), "_lux": (0, 200000)}
MAX_CANDIDATE_ATTEMPTS = 8

# Linux industrial I/O and hardware monitor units, from the kernel's sysfs ABI.
IIO = {"temp": ("temperature_c", 0.001), "humidityrelative": ("humidity_percent", 0.001),
       "pressure": ("pressure_kpa", 1), "illuminance": ("illuminance_lux", 1),
       "voltage": ("voltage_mv", 1), "current": ("current_ma", 1), "accel": ("acceleration_m_s2", 1),
       "anglvel": ("rotation_rad_s", 1), "magn": ("magnetic_field_gauss", 1),
       "concentration": ("concentration_percent", 1), "proximity": ("proximity", 1),
       "distance": ("distance_m", 1), "resistance": ("resistance_ohm", 1),
       "ph": ("ph", 1), "electricalconductivity": ("conductivity_s_m", 1)}
HWMON = {"temp": ("temperature_c", 0.001), "in": ("voltage_mv", 1), "curr": ("current_ma", 1),
         "power": ("power_w", 1e-6), "fan": ("fan_rpm", 1), "humidity": ("humidity_percent", 0.001)}
# I2C addresses of common parts that need a kernel driver or a reader of their own.
KNOWN_I2C = {0x23: "BH1750 light", 0x29: "VL53L0X distance or TSL2591 light", 0x40: "INA219 current or HTU21 humidity",
             0x48: "ADS1115 or PCF8591 analogue input, or TMP102 temperature", 0x57: "MAX30102 pulse",
             0x58: "SGP30 gas", 0x61: "SCD30 CO2", 0x62: "SCD4x CO2", 0x68: "DS3231 clock or MPU6050 motion",
             0x76: "BME280 or BMP280 climate", 0x77: "BME280, BMP280 or BMP180 climate"}


def now():
    return dt.datetime.now(dt.timezone.utc)


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".partial")
    partial.write_text(json.dumps(value, indent=1, ensure_ascii=False) + "\n")
    partial.replace(path)


def note(params, equipment, record):
    """Every experiment is kept, also the ones that failed."""
    path = Path(params["state_dir"]) / "experiments.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps({"timestamp": now().isoformat(), "equipment": equipment, **record},
                                ensure_ascii=False) + "\n")


# ---------------------------------------------------------------------------
# Finding equipment
# ---------------------------------------------------------------------------

def text_of(path):
    try:
        return Path(path).read_text().strip()
    except OSError:
        return ""


def find_kernel(root):
    """Instruments for which Linux already has a driver."""
    found, base = [], Path(root)
    for device in sorted(base.glob("sys/bus/iio/devices/iio:device*")):
        channels = []
        for path in sorted(list(device.glob("in_*_input")) + list(device.glob("in_*_raw"))):
            stem, _, form = path.name.rpartition("_")
            kind = re.match(r"in_([a-z]+)", stem).group(1)
            if form == "raw" and (device / f"{stem}_input").exists():
                continue
            name, unit = IIO.get(kind, (kind, 1))
            suffix = stem[len(f"in_{kind}"):].strip("_")
            scale = offset = None
            if form == "raw":
                shared = f"in_{kind}"
                scale = text_of(device / f"{stem}_scale") or text_of(device / f"{shared}_scale")
                offset = text_of(device / f"{stem}_offset") or text_of(device / f"{shared}_offset")
                if not scale:
                    name, unit = f"{kind}_raw", 1
            channels.append({"name": f"{name}_{suffix}" if suffix else name,
                             "path": "/" + str(path.relative_to(base)),
                             "scale": unit * float(scale or 1), "offset": float(offset or 0)})
        if channels:
            found.append({"id": f"iio_{text_of(device / 'name') or device.name}", "kind": "files",
                          "what": f"{text_of(device / 'name') or device.name}, through the Linux driver",
                          "channels": channels})
    for device in sorted(base.glob("sys/class/hwmon/hwmon*")):
        channels = []
        for path in sorted(device.glob("*_input")):
            kind, index = re.match(r"([a-z]+)(\d*)", path.name).groups()
            if kind in HWMON:
                name, unit = HWMON[kind]
                channels.append({"name": f"{name}_{index}", "scale": unit,
                                 "path": "/" + str(path.relative_to(base))})
        if channels:
            name = text_of(device / "name") or device.name
            found.append({"id": f"monitor_{name}", "kind": "files",
                          "what": f"{name} hardware monitor", "channels": channels})
    for device in sorted(base.glob("sys/bus/w1/devices/28-*")):
        found.append({"id": f"probe_{device.name[3:]}", "kind": "files",
                      "what": "DS18B20 temperature probe on the 1-Wire bus",
                      "channels": [{"name": "temperature_c", "scale": 0.001, "pattern": r"YES[\s\S]*t=(-?\d+)",
                                    "path": "/" + str((device / "w1_slave").relative_to(base))}]})
    zones = [zone for zone in sorted(base.glob("sys/class/thermal/thermal_zone*")) if text_of(zone / "temp")]
    if zones:
        found.append({"id": "board_temperature", "kind": "files", "what": "temperature of the computer itself",
                      "channels": [{"name": f"{reader.channel_name(text_of(zone / 'type') or zone.name)}_c",
                                    "scale": 0.001, "path": "/" + str((zone / "temp").relative_to(base))}
                                   for zone in zones]})
    return found


def find_i2c(root):
    """Addresses that answer. One byte is read; nothing is written."""
    found = []
    for path in sorted(Path(root).glob("dev/i2c-*")):
        for address in range(0x08, 0x78):
            try:
                reader.i2c_exchange(str(path), address, b"", 0, 1)
            except OSError:  # nobody there, or a kernel driver already owns it
                continue
            chips = [chip for chip, entry in reader.CHIPS.items() if address in entry[0]]
            guess = " or ".join(chips) or KNOWN_I2C.get(address)
            found.append({"id": f"{path.name.replace('-', '')}_{address:02x}", "kind": "i2c",
                          "path": str(path), "address": address, "chips": chips,
                          "what": f"{guess or 'unknown part'} at I2C address 0x{address:02x}"})
    return found


def find_tables(folders):
    found = []
    for folder in folders:
        for path in sorted(glob.glob(os.path.join(folder, "*.csv"))):
            found.append({"id": reader.channel_name(Path(path).stem), "kind": "table", "path": path,
                          "what": f"table written by an instrument, {Path(path).name}"})
    return found


def as_list(value):
    if isinstance(value, str):
        return [item.strip() for item in value.split(",") if item.strip()]
    return list(value or [])


def find(params):
    root = params["root"]
    found = find_kernel(root) + find_i2c(root)
    for path in sorted(glob.glob(os.path.join(root, "dev/ttyUSB*")) + glob.glob(os.path.join(root, "dev/ttyACM*"))):
        found.append({"id": f"serial_{Path(path).name.lower()}", "kind": "serial", "path": path,
                      "what": f"instrument on the serial port {Path(path).name}"})
    for path in as_list(params.get("serial_ports")):
        found.append({"id": f"serial_{reader.channel_name(Path(path).name)}", "kind": "serial", "path": path,
                      "what": f"instrument on the serial port {path}"})
    found += find_tables(as_list(params.get("table_dirs")))
    counts = {}
    for item in found:  # two identical sensors stay two instruments
        item["id"] = reader.channel_name(item["id"])
        counts[item["id"]] = counts.get(item["id"], 0) + 1
        if counts[item["id"]] > 1:
            item["id"] += f"_{counts[item['id']]}"
    return found


# ---------------------------------------------------------------------------
# Learning to read
# ---------------------------------------------------------------------------

def ways_to_read(item, root):
    """The experiments worth trying on this device, most likely first."""
    if item["kind"] == "files":
        yield "read the files of the Linux driver", {"kind": "files", "channels": item["channels"]}
        # One broken channel should not hide the good ones.
        for channel in item["channels"] if len(item["channels"]) > 1 else []:
            yield f"read only {channel['name']}", {"kind": "files", "channels": [channel]}
    elif item["kind"] == "serial":
        for baud in BAUDS:
            for form in FORMS:
                yield f"{baud} baud, {form} lines", {"kind": "serial", "path": item["path"],
                                                     "baud": baud, "form": form}
    elif item["kind"] == "i2c":
        for chip in item["chips"]:
            yield f"measure as {chip}", {"kind": "i2c", "path": item["path"],
                                         "address": item["address"], "chip": chip}
    elif item["kind"] == "table":
        yield "read the last row", {"kind": "table", "path": item["path"],
                                    "time_column": time_column(item["path"])}


def time_column(path):
    from datetime import datetime
    rows = reader.table_rows(path)[:5]
    for key in (rows[0] if rows else {}):
        try:
            for row in rows:
                datetime.fromisoformat(str(row[key]).replace("Z", "+00:00"))
            if any(mark in str(rows[0][key]) for mark in "-:"):
                return key
        except (TypeError, ValueError):
            continue
    return None


def examine(take, readings, interval, sleep=time.sleep):
    """One experiment: repeat a reading and describe what came back."""
    rows, errors, durations = [], [], []
    for index in range(readings):
        started = time.monotonic()
        try:
            rows.append(take())
        except Exception as exc:
            errors.append(str(exc)[:200])
            # A method that never answers is not worth the full series.
            if len(errors) >= 3 and not rows:
                break
        durations.append(time.monotonic() - started)
        if index + 1 < readings:
            sleep(interval)
    channels, problems = {}, []
    attempted = len(rows) + len(errors)
    if len(rows) < 0.9 * attempted:
        problems.append(f"only {len(rows)} of {attempted} readings worked"
                        + (f"; the last error: {errors[-1]}" if errors else ""))
    names = sorted(set().union(*rows)) if rows else []
    for name in names:
        values = [row[name] for row in rows if name in row]
        if len(values) < len(rows):
            problems.append(f"{name} was missing in {len(rows) - len(values)} readings")
            continue
        if not all(math.isfinite(value) for value in values):
            problems.append(f"{name} is not a finite number")
            continue
        low, high = next((limits for unit, limits in LIMITS.items() if name.endswith(unit)
                          or f"{unit}_" in name), (-math.inf, math.inf))
        if min(values) < low or max(values) > high:
            problems.append(f"{name} is outside what is possible ({min(values):g} to {max(values):g})")
        jumps = [abs(b - a) for a, b in zip(values, values[1:])]
        steps = [jump for jump in jumps if jump > 0]
        channels[name] = {
            "median": round(statistics.median(values), 6), "lowest": min(values), "highest": max(values),
            "noise": round(statistics.median(jumps), 6) if jumps else 0.0,
            "smallest_step": round(min(steps), 6) if steps else None, "changed": bool(steps),
        }
    if rows and not channels:
        problems.append("no channel was present in every reading")
    return {"passed": not problems, "problems": problems, "readings": len(rows), "attempted": attempted,
            "seconds_per_reading": round(statistics.median(durations), 4) if durations else None,
            "channels": channels}


def save_skill(params, name, files, description, body, equipment, history):
    """Put a finished skill in place in one step, next to the others."""
    target = Path(params["skills_dir"]) / name
    draft = Path(params["state_dir"]) / "drafts" / name
    if target.exists() and not (target / "equipment.json").exists():
        raise ValueError(f"a skill called {name} exists and was not learned here")
    shutil.rmtree(draft, ignore_errors=True)
    draft.mkdir(parents=True)
    for source, file_name in files:
        shutil.copy(source, draft / file_name)
    (draft / "run.sh").write_text('#!/bin/sh\nexec python3 "$(dirname "$0")/run.py"\n')
    (draft / "run.sh").chmod(0o755)
    write_json(draft / "equipment.json", equipment)
    (draft / "experiments.jsonl").write_text(
        "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in history))
    (draft / "SKILL.md").write_text(
        f"---\nname: {name}\nexec_type: shell\ncommand: ./run.sh\ninput_format: stdin\n"
        f"output_format: json\ntimeout: 60\ndescription: {json.dumps(description, ensure_ascii=False)}\n---\n{body}")
    replaced = target.with_name(f".{name}.old")
    shutil.rmtree(replaced, ignore_errors=True)
    if target.exists():
        target.rename(replaced)
    # The state folder may be on another disk, where a rename is not possible.
    arriving = target.with_name(f".{name}.new")
    shutil.rmtree(arriving, ignore_errors=True)
    shutil.copytree(draft, arriving)
    arriving.rename(target)
    shutil.rmtree(replaced, ignore_errors=True)
    shutil.rmtree(draft, ignore_errors=True)
    return str(target)


def channel_table(channels):
    lines = ["| Channel | Seen while learning | Noise | Smallest step |", "|---|---|---|---|"]
    for name, item in channels.items():
        step = item["smallest_step"] if item["changed"] else "did not change"
        lines.append(f"| `{name}` | {item['lowest']:g} to {item['highest']:g} | {item['noise']:g} | {step} |")
    return "\n".join(lines)


def learn_to_read(params, item):
    """Try one way after another until one passes, then check it once more."""
    readings, interval = int(params.get("readings") or 12), float(params.get("interval") or 0.2)
    history, name = [], f"read_{item['id']}"
    for way, source in ways_to_read(item, params["root"]):
        take = lambda: reader.read(source, params["root"])  # noqa: E731
        for series in (1, 2):
            result = examine(take, readings, interval)
            record = {"experiment": len(history) + 1, "way": way, "series": series, **result}
            history.append(record)
            note(params, item["id"], record)
            if not result["passed"]:
                break
        else:
            equipment = {"name": item["id"], "what": item["what"], "source": source,
                         "learned_at": now().isoformat(), "way": way, "experiments": len(history),
                         "seconds_per_reading": result["seconds_per_reading"], "channels": result["channels"]}
            path = save_skill(
                params, name, [(HERE / "reader.py", "run.py")], f"Read {item['what']}",
                f"# Read {item['what']}\n\nLearned by experiment on {now().date()}: {way}. "
                f"{len(history)} series of readings, of which the last two passed every check.\n\n"
                f"{channel_table(result['channels'])}\n\nThe experiments are in `experiments.jsonl`.\n",
                equipment, history)
            forget_failure(params, item["id"])
            return {"equipment": item["id"], "learned": True, "skill": name, "path": path, "way": way,
                    "experiments": len(history), "channels": result["channels"]}
    problem = history[-1]["problems"][-1] if history else "no way of reading it is built in"
    failure = {"equipment": item["id"], "learned": False, "what": item["what"],
               "experiments": len(history), "problem": problem,
               "next": ("Write a reader from the manual of the device, as a skill folder with SKILL.md and "
                        "run.sh that prints its values as JSON, and call learn with its candidate_path.")}
    remember_failure(params, item, failure)
    return failure


def failures(params):
    try:
        return json.loads((Path(params["state_dir"]) / "not_learned.json").read_text())
    except (OSError, ValueError):
        return {}


def remember_failure(params, item, failure):
    write_json(Path(params["state_dir"]) / "not_learned.json",
               {**failures(params), item["id"]: {**failure, "tried_at": now().isoformat()}})


def forget_failure(params, identity):
    known = failures(params)
    if known.pop(identity, None) is not None:
        write_json(Path(params["state_dir"]) / "not_learned.json", known)


def learn_candidate(params):
    """Experiment with a reader that PicoClaw or a person wrote.

    The answer lists every problem in words, so the author can correct the
    draft and call again. It is installed when two series in a row pass.
    """
    candidate = Path(params["candidate_path"]).resolve()
    name = str(params.get("name") or candidate.name)
    if not re.fullmatch(r"[a-z][a-z0-9_]{1,60}", name):
        raise ValueError("the name of a skill is lower-case letters, digits and underscores")
    if (Path(params["skills_dir"]) / name).exists():
        raise ValueError(f"a skill called {name} exists already")
    counter = Path(params["state_dir"]) / "candidates.json"
    attempts = json.loads(counter.read_text()) if counter.exists() else {}
    if attempts.get(name, 0) >= MAX_CANDIDATE_ATTEMPTS:
        return {"equipment": name, "learned": False, "experiments": attempts[name],
                "problem": f"{MAX_CANDIDATE_ATTEMPTS} drafts failed. A person should look at the device."}
    attempts[name] = attempts.get(name, 0) + 1
    write_json(counter, attempts)
    check = subprocess.run([sys.executable, str(HERE.parent / "validate_skill" / "run.py")],
                           input=json.dumps({"candidate_path": str(candidate)}).encode(),
                           capture_output=True, timeout=60, check=False)
    verdict = json.loads(check.stdout or b"{}")
    history = []
    if verdict.get("status") != "success":
        result = {"passed": False, "channels": {},
                  "problems": [verdict.get("message") or f"failed checks: {verdict.get('failed_checks')}"]}
        history.append(result)
    else:
        def take():
            answer = controller.call_skill(candidate.parent, candidate.name, params.get("params") or {})
            return {key: float(value) for key, value in answer.items()
                    if isinstance(value, (int, float)) and not isinstance(value, bool)}
        for _ in range(2):
            result = examine(take, int(params.get("readings") or 12), float(params.get("interval") or 0.2))
            history.append(result)
            if not result["passed"]:
                break
    for record in history:
        note(params, name, {"draft": attempts[name], **record})
    answer = {"equipment": name, "learned": result["passed"], "draft": attempts[name],
              "drafts_left": MAX_CANDIDATE_ATTEMPTS - attempts[name], "problems": result["problems"],
              "channels": result["channels"]}
    if not result["passed"]:
        return answer
    target = Path(params["skills_dir"]) / name
    shutil.copytree(candidate, target)
    with open(target / "experiments.jsonl", "w", encoding="utf-8") as handle:
        handle.writelines(json.dumps(item, ensure_ascii=False) + "\n" for item in history)
    write_json(target / "equipment.json", {
        "name": name, "what": str(params.get("what") or name), "learned_at": now().isoformat(),
        "source": None, "call": {"skill": name, "params": params.get("params") or {}},
        "experiments": len(history), "channels": result["channels"]})
    attempts.pop(name)
    write_json(counter, attempts)
    if params.get("equipment"):
        forget_failure(params, str(params["equipment"]))
    return {**answer, "skill": name, "path": str(target)}


# ---------------------------------------------------------------------------
# Learning to control
# ---------------------------------------------------------------------------

def learn_to_control(params, sleep=time.sleep):
    """Vary one setting, predict each result before measuring it, stop when right.

    The person gives the control and the range that is safe. The first
    experiments cover the range. Each later one goes where the response is
    known least, and is predicted first. Three correct predictions in a row
    and an old setting that still gives its old value end the learning.
    """
    control, observe = params.get("control"), params.get("observe")
    if not isinstance(control, dict) or not isinstance(observe, dict):
        raise ValueError("control needs a control and an observe description")
    for key in ("skill", "parameter", "min", "max"):
        if control.get(key) is None:
            raise ValueError(f"the control needs its {key}: the safe range is a person's decision")
    low, high = float(control["min"]), float(control["max"])
    rest = float(control.get("rest", low))
    if not low < high or not low <= rest <= high:
        raise ValueError("the safe range needs min below max, and rest inside it")
    control = {**control, "min": low, "max": high, "rest": rest}
    name = str(params.get("name") or f"set_{reader.channel_name(observe.get('key'))}")
    if not re.fullmatch(r"[a-z][a-z0-9_]{1,60}", name):
        raise ValueError("the name of a skill is lower-case letters, digits and underscores")
    spec = {"control": control, "observe": observe,
            "settle_seconds": float(params.get("settle_seconds", 2)), "readings": int(params.get("readings") or 3)}
    bench = controller.Bench(params["skills_dir"], spec, sleep)
    limit = max(8, min(100, int(params.get("max_experiments") or 30)))
    order = random.Random(params.get("seed"))
    points, history, streak = {}, [], 0

    def run(setting, predicted=None, purpose="cover the range"):
        setting = bench.set(setting)
        measured = bench.measure()
        record = {"experiment": len(history) + 1, "purpose": purpose, "setting": setting,
                  "predicted": predicted, "measured": measured}
        history.append(record)
        note(params, name, record)
        return setting, measured

    def outcome(learned, **extra):
        return {"equipment": name, "learned": learned, "experiments": len(history),
                "response": [[x, y] for x, y in sorted(points.items())], **extra}

    try:
        bench.set(rest)
        still = [bench.measure(settle=index == 0) for index in range(5)]
        noise = statistics.median(abs(b - a) for a, b in zip(still, still[1:]))
        first = [low + (high - low) * share for share in (0, 0.25, 0.5, 0.75, 1)]
        order.shuffle(first)  # so that a slow drift does not look like a response
        for setting in first:
            setting, measured = run(setting)
            points[setting] = measured
        span = max(points.values()) - min(points.values())
        if span <= max(4 * noise, 1e-9):
            return outcome(False, noise=noise, problem="changing the setting had no measurable effect")
        tolerance = float(params.get("tolerance") or max(3 * noise, 0.02 * span))
        while len(history) < limit:
            known = sorted(points.items())
            # The widest unexplored step in the measured value, or in the setting.
            (x0, _), (x1, _) = max(zip(known, known[1:]), key=lambda pair: (
                abs(pair[1][1] - pair[0][1]) / span + (pair[1][0] - pair[0][0]) / (high - low)))
            setting = x0 + (x1 - x0) * order.uniform(0.35, 0.65)
            if control.get("whole_numbers"):
                setting = float(round(setting))
                if setting in points:
                    streak = 3  # no setting left between the known ones
            if streak < 3:
                predicted = controller.interpolate(known, setting)
                setting, measured = run(setting, predicted, "test a prediction")
                streak = streak + 1 if abs(measured - predicted) <= tolerance else 0
                points[setting] = measured
                continue
            setting = order.choice([x for x, _ in known])
            _, again = run(setting, points[setting], "repeat an old setting")
            if abs(again - points[setting]) > 1.5 * tolerance:
                return outcome(False, noise=noise, tolerance=tolerance, problem=(
                    f"setting {setting:g} gave {points[setting]:g} before and {again:g} now: something else "
                    "changes the measurement, or it needs longer to settle"))
            # A few quiet readings can make the noise look too small. The misses
            # of the predictions show it as well, and the effect must stand
            # clear of both before it counts as something learned.
            misses = [abs(item["measured"] - item["predicted"]) for item in history
                      if item["predicted"] is not None]
            span = max(points.values()) - min(points.values())
            if span < 8 * max(noise, statistics.median(misses)):
                return outcome(False, noise=noise, tolerance=tolerance, problem=(
                    "changing the setting had no effect that stands clear of the noise"))
            known = sorted(points.items())
            rises = [b[1] - a[1] for a, b in zip(known, known[1:])]
            # Noise can bend a flat stretch, so only a clear turn counts.
            up, down = sum(r for r in rises if r > 0), -sum(r for r in rises if r < 0)
            one_direction = min(up, down) <= 2 * tolerance
            backwards = []  # (value, setting), rising, so that a value leads to one setting
            if one_direction:
                sign = 1 if up >= down else -1
                for x, y in known:
                    if not backwards or sign * y > sign * backwards[-1][0]:
                        backwards.append([y, x])
                backwards.sort()
            errors = [abs(item["measured"] - item["predicted"]) for item in history
                      if item["purpose"] == "test a prediction"][-3:]
            equipment = {"name": name, "bench": spec, "response": [list(point) for point in known],
                         "setting_for": backwards, "tolerance": tolerance, "noise": noise, "one_direction": one_direction,
                         "learned_at": now().isoformat(), "experiments": len(history)}
            path = save_skill(
                params, name, [(HERE / "controller.py", "run.py")],
                f"Set {observe['key']} with {control['parameter']} of {control['skill']}",
                f"# Set {observe['key']}\n\nLearned in {len(history)} experiments on {now().date()}. "
                f"`{control['parameter']}` of `{control['skill']}` from {low:g} to {high:g} moves "
                f"`{observe['key']}` from {known[0][1]:g} to {known[-1][1]:g}. The last predictions were right "
                f"within {max(errors, default=0):.3g}; the tolerance is {tolerance:.3g}.\n\n"
                "Call it with `target` (the value wanted) or `setting`. It answers with the value measured "
                "afterwards. Values outside the range that was tried are refused.\n\n"
                "The experiments are in `experiments.jsonl`.\n", equipment, history)
            return outcome(True, skill=name, path=path, noise=noise, tolerance=tolerance,
                           one_direction=one_direction, prediction_errors=errors)
        return outcome(False, noise=noise, tolerance=tolerance, problem=(
            f"after {len(history)} experiments the response is still not predictable within {tolerance:.3g}"))
    finally:
        bench.set(rest)  # whatever happened, leave the equipment at rest


# ---------------------------------------------------------------------------
# Using what was learned
# ---------------------------------------------------------------------------

def learned(params):
    result = []
    for path in sorted(Path(params["skills_dir"]).glob("*/equipment.json")):
        try:
            result.append((path.parent.name, json.loads(path.read_text())))
        except (OSError, ValueError):
            continue
    return result


def new_table_rows(params, name, source):
    """Rows added since the last look, each with its own time."""
    path = reader.newest_file(source["path"])
    rows = reader.table_rows(path)
    marks = Path(params["state_dir"]) / "tables.json"
    seen = json.loads(marks.read_text()) if marks.exists() else {}
    start = seen.get(name, 0) if seen.get(name, 0) <= len(rows) else 0
    column, entries = source.get("time_column"), []
    for row in rows[start:]:
        values = reader.table_values(row, column)
        if values:
            entries.append({"timestamp": row[column] if column else now().isoformat(), **values})
    write_json(marks, {**seen, name: len(rows)})
    return entries


def observe(params):
    """One reading of every learned instrument, each into its own journal."""
    taken, problems = [], []
    for name, equipment in learned(params):
        if "bench" in equipment:
            continue
        try:
            source = equipment.get("source")
            if source and source["kind"] == "table":
                entries = new_table_rows(params, name, source)
            elif source:
                entries = [{"timestamp": now().isoformat(), **reader.read(source, params["root"])}]
            else:
                call = equipment["call"]
                answer = controller.call_skill(params["skills_dir"], call["skill"], call["params"])
                entries = [{"timestamp": now().isoformat(),
                            **{key: answer[key] for key in equipment["channels"] if key in answer}}]
            journal = Path(params["journal_dir"]) / f"{name}.jsonl"
            journal.parent.mkdir(parents=True, exist_ok=True)
            with open(journal, "a", encoding="utf-8") as handle:
                handle.writelines(json.dumps(entry) + "\n" for entry in entries)
            taken.append({"skill": name, "rows": len(entries)})
        except Exception as exc:
            problems.append({"skill": name, "problem": str(exc)[:200]})
    return {"observed": taken, "problems": problems}


def learn(params):
    if params.get("candidate_path"):
        return [learn_candidate(params)]
    wanted = params.get("equipment")
    found = find(params)
    if wanted:
        found = [item for item in found if item["id"] == wanted]
        if not found:
            raise ValueError(f"{wanted} is not connected; mode find lists what is")
    else:  # only what is new: neither learned nor tried without success
        known = {equipment.get("name") for _, equipment in learned(params)} | set(failures(params))
        found = [item for item in found if item["id"] not in known]
    return [learn_to_read(params, item) for item in found]


def round_of_work(params):
    results, readings = learn(params), observe(params)
    answer = {"learned": [item for item in results if item["learned"]],
              "needs_a_reader": sorted(failures(params)), **readings}
    if str(params.get("research", "true")).lower() not in {"false", "0", "no"}:
        research = {"mode": "cycle", "journal_dirs": params["journal_dir"]}
        research.update({key: params[key] for key in ("evidence_journal", "pack_dirs") if key in params})
        if params.get("research_state_dir"):
            research["state_dir"] = params["research_state_dir"]
        done = subprocess.run([sys.executable, str(HERE.parent / "research_agent" / "run.py")],
                              input=json.dumps(research).encode(), capture_output=True, timeout=90, check=False)
        cycle = json.loads(done.stdout or b"{}")
        answer["research"] = {key: cycle.get(key) for key in ("status", "raised", "reason", "error") if cycle.get(key)}
        answer["research"]["findings"] = [
            {key: item.get(key) for key in ("subject", "analysis", "verdict", "open_question")}
            for item in cycle.get("investigated") or [] if item.get("verdict") in
            {"material_unresolved", "resolved_local"}]
    return answer


def main():
    try:
        text = sys.stdin.read().strip()
        params = {**DEFAULTS, **{key: value for key, value in (json.loads(text) if text else {}).items()
                                 if value not in (None, "")}}
        mode = str(params.get("mode") or "find")
        if mode == "find":
            result = {"found": [{key: item[key] for key in ("id", "what", "kind")} for item in find(params)]}
        elif mode == "learn":
            result = {"results": learn(params)}
        elif mode == "control":
            result = learn_to_control(params)
        elif mode == "observe":
            result = observe(params)
        elif mode == "round":
            result = round_of_work(params)
        elif mode == "list":
            result = {"learned": [{"skill": name, "what": item.get("what") or item["name"],
                                   "experiments": item["experiments"], "learned_at": item["learned_at"]}
                                  for name, item in learned(params)],
                      "needs_a_reader": failures(params)}
        else:
            raise ValueError(f"unknown mode: {mode}")
        print(json.dumps({"status": "success", "mode": mode, **result}, ensure_ascii=False))
        return 0
    except Exception as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    sys.exit(main())
