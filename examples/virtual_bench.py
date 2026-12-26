#!/usr/bin/env python3
"""A simulated laboratory bench, to see Nora learn and investigate in a minute.

    python3 examples/virtual_bench.py

The bench has a lamp with a light meter, and a reactor whose software writes a
table with the heater power, the temperature and the stirrer speed. In the
simulation the temperature follows the heater three samples later and the
stirrer is unrelated. Nora is told neither. Everything stays in a temporary
folder, and only the Python standard library is used.
"""

import datetime as dt
import json
import random
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[1] / "skills"
SAMPLE_SECONDS = 0.1

LAMP = """#!/usr/bin/env python3
import json, os
open("../lamp", "w").write(os.environ["SKILL_POWER"])
print(json.dumps({"status": "success"}))
"""
METER = """#!/usr/bin/env python3
import json, math, random
power = float(open("../lamp").read())
print(json.dumps({"status": "success", "lux": 900 * (1 - math.exp(-power / 40)) + random.gauss(0, 2)}))
"""


def call(skill, **params):
    done = subprocess.run([str(SKILLS / skill / "run.sh")], input=json.dumps(params),
                          text=True, capture_output=True, check=False)
    answer = json.loads(done.stdout)
    if answer["status"] == "error":
        raise SystemExit(f"{skill}: {answer['error']}")
    return answer


def install(folder, name, script):
    skill = folder / name
    skill.mkdir()
    (skill / "SKILL.md").write_text(f"---\nname: {name}\nexec_type: shell\ncommand: ./run.sh\n"
                                    "input_format: env\noutput_format: json\n---\n")
    (skill / "run.sh").write_text(script)
    (skill / "run.sh").chmod(0o755)


class Reactor:
    def __init__(self, path):
        self.path, self.heater = path, [0.0] * 3
        path.write_text("time,heater_w,temperature,stirrer_rpm\n")

    def run(self, samples):
        with open(self.path, "a") as table:
            for _ in range(samples):
                self.heater.append(random.gauss(0, 1))
                now = dt.datetime.now(dt.timezone.utc).isoformat()
                table.write(f"{now},{50 + 5 * self.heater[-1]:.2f},"
                            f"{37 + 0.8 * self.heater[-4] + random.gauss(0, 0.25):.3f},"
                            f"{300 + random.gauss(0, 4):.1f}\n")
                table.flush()
                time.sleep(SAMPLE_SECONDS)


def main():
    folder = Path(tempfile.mkdtemp(prefix="nora-bench-"))
    try:
        learned = folder / "skills"
        (folder / "tables").mkdir()
        learned.mkdir()
        (learned / "lamp").write_text("0")
        install(learned, "lamp_power", LAMP)
        install(learned, "light_meter", METER)
        places = {"root": str(folder), "skills_dir": str(learned), "state_dir": str(folder / "equipment"),
                  "journal_dir": str(folder / "journals"), "table_dirs": str(folder / "tables"), "interval": 0.01}

        print("1. Nora experiments with the lamp and the light meter")
        result = call("learn_equipment", mode="control", name="set_light", settle_seconds=0,
                      control={"skill": "lamp_power", "parameter": "power", "min": 0, "max": 100},
                      observe={"skill": "light_meter", "key": "lux"}, **places)
        if not result["learned"]:
            raise SystemExit(f"   not learned: {result['problem']}")
        print(f"   learned after {result['experiments']} experiments, saved as the skill set_light")
        answer = subprocess.run([str(learned / "set_light" / "run.sh")], input='{"target": 500}',
                                text=True, capture_output=True, check=False)
        answer = json.loads(answer.stdout)
        print(f"   asked for 500 lux: power {answer['setting']:.1f}, measured {answer['measured']:.0f} lux")

        print("2. The reactor is connected and runs")
        reactor = Reactor(folder / "tables" / "reactor.csv")
        research = {"research_state_dir": str(folder / "research"), "pack_dirs": [],
                    "evidence_journal": str(folder / "evidence.jsonl")}
        reactor.run(100)
        for part in range(4):
            result = call("learn_equipment", mode="round", **places, **research)
            for item in result["learned"]:
                print(f"   learned to read it: {', '.join(item['channels'])}")
            for item in (result["research"].get("raised") or []):
                print(f"   question: {item}")
            reactor.run(45)
        call("learn_equipment", mode="round", **places, **research)

        print("3. The notebook\n")
        print(call("research_agent", mode="notebook", state_dir=str(folder / "research"),
                   pack_dirs=[])["text"])
    finally:
        shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    main()
