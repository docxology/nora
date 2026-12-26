---
title: Records and Their Sources
summary: Every value keeps its time, its source and its status.
order: 4
eyebrow: Chapter 4
---

# Records and Their Sources

## Five kinds of record

| Kind | Example | What it supports |
|---|---|---|
| Measurement | a sensor read `31.2 °C` at 14:05 | the sensor gave this value at this time |
| Result of a run | a focus test passed all its checks | this run passed |
| Confirmed by a person | the operator confirmed which sample it was | the person reported it |
| Publication | a paper or manual, with its address and date | the source states it |
| Proposal | inspect a sample, move a sensor | a next step to consider |

## What is kept with a value

- the subject or sample
- the time
- the skill, sensor or person it came from
- the units and the version of the model
- whether the checks passed

## Which results may be used

| Result of the run | Use |
|---|---|
| passed | for conclusions and advice |
| failed or incomplete | to find the fault |
| too old for the question | as history; Nora measures again |

## Order in time

A result that follows an action is saved as an association:

```json
{
  "relation": "observed_association",
  "operation_id": 41,
  "outcome_id": 57,
  "causal_claim": false
}
```

To show a cause, change one condition at a time, use a control and repeat.

Next: [questions to people](05-proactive-dialogue.md).
