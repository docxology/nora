---
title: Keep Records with Their Sources
summary: Preserve what was measured, where it came from, how fresh it is, and what remains uncertain.
order: 4
eyebrow: Chapter 4
---

# Keep Records with Their Sources

Each record says what kind of evidence it is. nano-os-agent journals attempted experiments. Application
adapters maintain observations and confirmed facts. PicoClaw explains released
evidence, and reads the state of the board from its records.

## Different records answer different questions

| Class | Example | Permitted statement |
|---|---|---|
| Observation | A calibrated sensor read `31.2 C` at a timestamp | The sensor reported this value under the recorded conditions |
| Released experiment result | A focus-control task passed all declared checks | This run passed its checks |
| Human-confirmed fact | The operator confirmed a treatment or sample identity | The event was reported and confirmed |
| Public source | A paper or manual with URL and retrieval time | The source states or supports a candidate method |
| Proposal | Inspect a sample or test a sensor placement | This is a suggested next action, not an executed fact |

## Decide what may be used as current evidence

Field-related nano-os-agent results use a narrow release rule:

- **Passing and internally consistent:** retain as `observed_success` with the
  scope of that run.
- **Failed, partial, blocked, or step-inconsistent:** retain the result as
  diagnostic evidence but exclude its measurements from operational advice.
- **Missing current application state:** create an internal refresh or
  investigation request.

Failed runs stay in the record, where they help to find the fault.

## Keep the path back to the source

Every durable item should answer:

1. What subject or sample did this concern?
2. When was it observed or reported?
3. Which skill, task, sensor, person, or source produced it?
4. Which units, model version, and configuration applied?
5. Did release checks pass?
6. Was the item observed, confirmed, inferred, or proposed?

With these fields, a value can be checked and used again later.

## Order in time and cause

Suppose a farmer confirms an operation and a later observation is clean. The
agent may store:

```json
{
  "relation": "observed_association",
  "operation_id": 41,
  "outcome_id": 57,
  "causal_claim": false
}
```

The sequence suggests a question. To show that the operation caused the
outcome, use controls and repeat the experiment.

## Old measurements need an age label

Evidence also has a useful lifetime. A fresh dashboard, sensor snapshot, or task
result can answer a current question. Yesterday's value may remain valid
history. Application
adapters therefore define freshness and regeneration rules.

Next: [use released evidence to initiate a bounded dialogue](05-proactive-dialogue.md).
