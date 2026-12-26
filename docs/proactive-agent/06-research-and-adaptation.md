---
title: Find and Test Questions
summary: Nora searches its records for changes and relationships, and tests each one on new observations.
order: 6
eyebrow: Chapter 6
---

# Find and Test Questions

<picture>
  <source media="(max-width: 600px)" srcset="../../assets/readme/relationship-mobile.svg">
  <img src="../../assets/readme/relationship.svg" alt="Peaks in heater power are followed by peaks in temperature three samples later">
</picture>

The research engine works in the time between measurements. It reads any
journal or SQLite table with times and numbers, so a new instrument is studied
as soon as it writes records.

## Where questions come from

| Source | Example |
|---|---|
| The records | a level moved, a sensor stopped, two signals move together |
| People | two refusals on one subject: is Nora asking too often? |
| An application | the questions its field always asks, see [chapter 8](08-vineyard-guard.md) |

## What Nora can test

![Six analyses drawn as the data shape each one detects](../../assets/readme/analysis-shapes.svg)

**In any record**

| Analysis | Question |
|---|---|
| `level_shift` | Did the level move further than its noise? |
| `ceiling_saturation` | Does a sensor reach its limit? |
| `data_gap` | Did a source stop? |
| `timed_association` | Do two signals move together, or one after the other, within an experiment? |
| `lagged_association` | Does one signal follow another by some days? |
| `confirm_association` | Does a relationship hold on new observations? |

**When an application sets them up**

| Analysis | Question |
|---|---|
| `period_comparison` | How does this month compare with the last, and with earlier years? |
| `explain_difference` | Why do two sites or seasons differ? |
| `daily_completeness` | Is every hour of the day recorded? |
| `baseline_deviation` | Is this period unlike the earlier ones? |
| `source_disagreement` | Do two sources of one quantity agree? |
| `threshold_materiality` | Does the uncertainty change a decision? |
| `outcome_calibration` | Were the alerts right? |
| `neighbour_reports` | Do nearby stations report something else? |
| `relationship_forecast` | What does a confirmed relationship say about the next days? |

## Find a relationship

Nora compares the changes from one sample to the next, so two signals that
merely drift stay apart. To be reported, a relationship must

- have at least 40 pairs of changes within an experiment, or 30 days for daily values
- be strong enough after correction for the number of delays tried
- appear in both halves of the record with the same sign

## Confirm it on new data

When a relationship is found, Nora fixes the two signals, the delay, the
direction and the number of new observations it needs. Only data recorded after
that moment count. The test is decided once.

| Result | What happens |
|---|---|
| it holds | the notebook lists it as confirmed |
| it does not hold | the finding is withdrawn and the pair is not proposed again |

Checked with simulated signals: in 150 pairs of unrelated drifting signals, at
most 4 were reported as related. Of 60 real relationships, at least 54 were
confirmed.

A confirmed relationship says that one signal follows the other. Both may
follow a third. To show a cause, change the first one yourself: this is what
[learning a control](03-skill-lifecycle.md) does.

## Read the notebook

```bash
echo '{"mode":"notebook"}' | ./skills/research_agent/run.sh
```

It has five parts: confirmed on new observations, being tested, did not hold,
other findings, and being studied.

## Results of an analysis

| Result | Meaning |
|---|---|
| `material_unresolved` | there is something here; it is studied further, or a person is asked |
| `resolved_local` | answered from the records |
| `not_material` | no effect worth reporting |
| `insufficient_data` | too few observations so far |

Each finding keeps its numbers, method and sample size.

## Ask one question yourself

This makes a record of a light sensor that reaches its limit of 100, and lets
Nora look at it:

```bash
mkdir -p /tmp/nora-demo/monitors

python3 - <<'PY'
import datetime as dt
import json
import random

random.seed(1)
now = dt.datetime.now(dt.timezone.utc)
rows = [
    {
        "timestamp": (now - dt.timedelta(minutes=(48 - i) * 30)).isoformat(),
        "lux": min(100.0, round(random.gauss(86, 15), 1)),
        "temp_c": round(21 + random.gauss(0, 0.4), 2),
    }
    for i in range(48)
]
open("/tmp/nora-demo/monitors/light_probe.jsonl", "w").write(
    "\n".join(json.dumps(row) for row in rows)
)
PY

printf '%s' '{"mode":"cycle","state_dir":"/tmp/nora-demo/state","journal_dirs":"/tmp/nora-demo/monitors","pack_dirs":[]}' \
  | ./skills/research_agent/run.sh
```

Nora raises "lux piles up against 100 instead of passing it". Now ask about the
temperature directly:

```bash
printf '%s' '{"mode":"investigate","state_dir":"/tmp/nora-demo/state","analysis":"level_shift","subject":"light_probe","params":{"source":{"kind":"journal","path":"/tmp/nora-demo/monitors/light_probe.jsonl"},"key":"temp_c"}}' | ./skills/research_agent/run.sh
```

The result is `not_material`: the temperature stayed level.

## Compare sites and seasons

An unfinished month is compared with the same days of earlier years. A value
is called an anomaly against eight or more seasons; with fewer, Nora says how
many seasons it is beyond.

To explain a difference, Nora works in this order:

1. **The record.** Does each side hold every hour?
2. **Known events.** Was something done on one side only?
3. **The conditions.** The model of one side is calculated again with one
   condition taken from the other. The share of the difference that this closes
   belongs to that condition.
4. **What is left** stays an open question.

An example from two vineyard stations 25 km apart, days with high risk of
powdery mildew:

| | Apr | May | Jun | Jul | Aug | Sep | Season |
|---|---|---|---|---|---|---|---|
| Coastal site | 4 | 17 | 30 | 31 | 31 | 30 | 143 |
| Inland site | 21 | 17 | 17 | 21 | 31 | 30 | 137 |

The totals are close and the months are different. Calculated again with the
coastal site's hours at 21–29 °C, the inland site gives the coastal numbers in
April, June and July. The inland site goes from cool nights to hot afternoons
and spends fewer hours in a row at the temperature the fungus prefers.

## Learn which questions are useful

An analysis that finds nothing in six attempts runs less often. So does one
whose findings people decline. One that gives results runs a little more often.

## Use published work

PicoClaw can search for publications on an open question and keep them with
their sources. A model from a publication is saved as a draft skill. It is
tested on local records, and a person decides whether to use it.

## Keep it running

`tasks/029_autonomous_research_cycle.yaml` runs a cycle every fifteen minutes.
On a server, use the
[research service](../../deploy/README.md#unattended-research). Each cycle is
limited in time and size, so measurements keep their schedule on a board with
256 MB of memory:

```json
{"mode":"cycle","max_questions":3,"max_seconds":20,"max_files":12,"max_lines":400}
```

Next: [run your first study](07-run-an-experiment.md).
