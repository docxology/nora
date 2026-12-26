---
title: Build an Application
summary: Give Nora the subjects, the questions and the language of your field.
order: 8
eyebrow: Chapter 8
---

# Build an Application

![Four layers: the engine holds the analyses, a pack declares questions as parameters, an adapter speaks to a person, and the private application holds models and data](../../assets/readme/domain-layers.svg)

An application adds two things to Nora:

- a **pack**: the questions your field always asks
- an **adapter**: how a finding reaches a person, and how the answer comes back

The example here is Vineyard Guard, which runs on boards in vineyards. Its
code is in its own repository. The paths below are paths in that application.

## Write the questions first

Write each question in one sentence, and what you would do differently for each
answer. Most questions fit an analysis that Nora already has:

| Your question | Analysis |
|---|---|
| Do two estimates lead to different decisions? | `threshold_materiality` |
| Does a sensor ever reach the value my rule needs? | `ceiling_saturation` |
| Do two sources agree? | `source_disagreement` |
| Were the predictions right? | `outcome_calibration` |
| How does this month compare? | `period_comparison` |
| Why do two sites differ? | `explain_difference` |

## Declare them in a pack

A pack is one file, `pack.py`, in the folder of a skill:

```python
PACK = {
    "name": "my_domain",
    "questions": declare_questions,
    "journal_dirs": ["/tmp/monitors/my_domain"],  # optional
    "analyses": {"my_analysis": my_callable},     # optional
    "calibration_sources": calibration_sources,   # optional
}
```

One question from the vineyard pack: rain and humidity give a lower and an
upper estimate of leaf wetness. Does the gap change a decision about black rot?

```python
{
    "subject": f"vineyard:{field_id}",
    "claim": "the unmeasured canopy-wetness assumption changes a black-rot decision",
    "analysis": "threshold_materiality",
    "params": {
        "source": black_rot_source(repo, field_id, [
            "infection_index", "potential_infection_index", "measured_wet_hours",
        ]),
        "lower_key": "infection_index",
        "upper_key": "potential_infection_index",
        "threshold": 85.0,
        "resolved_key": "measured_wet_hours",
        "coverage_tolerance": 2,
    },
}
```

Check that the pack is loaded:

```bash
printf '%s' '{"mode":"self_test"}' | ./skills/research_agent/run.sh
```

`checks.packs` lists the packs, and `checks.pack_errors` says what to correct.

## Bring the finding to a person

The engine returns findings. The adapter writes the message, sends it and
records the answer. Vineyard Guard's adapter writes in the grower's language by
Telegram. A laboratory may prefer a screen or an email.

A good message has the result, the numbers behind it and what the person can
do, with the free option first:

```text
North field: I compared 60 days, 2 May to 30 June.
On 2 days the humidity was between 90% and 95% without rain, and the risk of
black rot depends on whether the leaves were wet: 31 May and 18 June.

You can help in two ways:
1. On a day I mark, look at first light whether the leaves are wet.
   Three mornings are enough.
2. Install a leaf-wetness sensor.

Reply 1, 2 or "none".
```

A result with its cause:

```text
Powdery mildew in June: 30 high-risk days in your field, 17 at the nearby
station. With the hours at 21-29 °C of your field, the nearby station would
have had 30. The longer mild hours explain the difference.
```

## What Vineyard Guard adds

- fields, varieties and languages, from one settings file for each board
- models for downy mildew, powdery mildew and black rot, each kept separate
- the history of treatments and inspections, confirmed by the grower
- comparisons of months, seasons and sites
- a daily summary during the growing season, and studies all year
- exchange of confirmed reports between boards

A treatment is the grower's decision. Nora records it after the grower confirms
the field, date, product and dose.

## Keep private data out of the code

Copy the example settings and fill in the copy. It stays outside the
repository:

```bash
mkdir -p ~/.config/nano-os-agent/boards
cp config/vineyard-board.example.json ~/.config/nano-os-agent/boards/my-board.json
```

What belongs to Nora and what belongs to an application is listed in
[REPO_BOUNDARY.md](https://github.com/vbaulin/nora/blob/main/REPO_BOUNDARY.md).
