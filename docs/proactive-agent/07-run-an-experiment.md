---
title: Run Your First Study
summary: Start on a laptop, then let a board learn its instruments and study them.
order: 7
eyebrow: Chapter 7
---

# Run Your First Study

The first part runs on a laptop with Python 3.

## Part 1: On your laptop

### The simulated bench

```bash
python3 examples/virtual_bench.py
```

Nora learns a lamp and a light meter, learns to read a reactor, and finds what
moves its temperature.

### Your own data

Write one JSON object with a time on each line. This makes an example, a scale
whose reading jumps by 14 g:

```bash
mkdir -p /tmp/nora-lab && python3 - <<'PY'
import json, datetime as dt
now = dt.datetime.now(dt.timezone.utc)
rows = [
    {
        "timestamp": (now - dt.timedelta(hours=(36 - i))).isoformat(),
        "weight_g": round(200 + (0 if i < 18 else 14) + (i % 3) * 0.4, 2),
    }
    for i in range(36)
]
open("/tmp/nora-lab/scale.jsonl", "w").write("\n".join(json.dumps(r) for r in rows))
PY
printf '%s' '{"mode":"investigate","state_dir":"/tmp/nora-lab/state","analysis":"level_shift","subject":"scale","params":{"source":{"kind":"journal","path":"/tmp/nora-lab/scale.jsonl"},"key":"weight_g"}}' | ./skills/research_agent/run.sh
```

The result is `material_unresolved`: the second half of the record is about
14 g above the first.

### Let Nora find the question

```bash
printf '%s' '{"mode":"cycle","state_dir":"/tmp/nora-lab/state","journal_dirs":"/tmp/nora-lab"}' | ./skills/research_agent/run.sh
```

`raised` lists the questions Nora found. A question that is already known is
checked again after some hours, with the new data.

### Read the results

```bash
printf '%s' '{"mode":"notebook","state_dir":"/tmp/nora-lab/state"}' | ./skills/research_agent/run.sh
printf '%s' '{"mode":"questions","state_dir":"/tmp/nora-lab/state"}' | ./skills/research_agent/run.sh
printf '%s' '{"mode":"reportable","state_dir":"/tmp/nora-lab/state"}' | ./skills/research_agent/run.sh
```

`notebook` is the page to read, `questions` lists everything that was asked, and
`reportable` lists what an application would send to a person.

## Part 2: On the board

Install the program with the
[board guide](https://github.com/vbaulin/nora/blob/main/INSTALL_BOARD.md). It
ends with the first study running: Nora learns the connected instruments, reads
them every five minutes and studies the results.

### Run one experiment by hand

Save this as `/tmp/tutorial_system_snapshot.yaml`:

```yaml
- id: tutorial_system_snapshot
  name: "Tutorial system snapshot"
  priority: 1
  status: pending
  steps:
    - id: read_system
      action: call_skill
      save_as: system
      parameters:
        skill_name: system_info
      expect:
        ram_total_mb: ">=1"
      timeout: 15
      on_fail: block
```

Run and inspect it:

```bash
/root/nano-os-agent/nano-os-agent --once /tmp/tutorial_system_snapshot.yaml
tail -1 /root/nano-os-agent/experiments.jsonl 2>/dev/null || tail -1 /tmp/experiments.jsonl
```

The record shows the steps that passed, the duration and the measurements.

### Repeat it

Replace `system_info` with a skill of your own and add a schedule:

```yaml
repeat:
  interval_sec: 600
  max_iterations: 144
  journal_path: /tmp/monitors/tutorial_observation.jsonl
  continue_on_fail: true
```

The research engine reads every journal in `/tmp/monitors`.

### Learn a control

Choose something harmless first, such as a small lamp and a light sensor. Write
the safe range into the request, as in
[chapter 3](03-skill-lifecycle.md), and stay beside the equipment during the
first series.

## Ideas for a first study

| Subject | What to record | What Nora may find |
|---|---|---|
| Room | temperature, humidity, light | how the room follows the weather or the heating |
| Fermentation | temperature, gas, sound | when activity starts and slows |
| Machine | sound level, temperature | a change from its normal state |
| Plant | images, soil moisture | growth, and how it follows water |

Next: [build an application](08-vineyard-guard.md).
