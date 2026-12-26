---
title: Describe an Experiment
summary: Write the steps, the expected results and the schedule once. Nora repeats them and keeps the record.
order: 2
eyebrow: Chapter 2
---

# Describe an Experiment

An experiment is a YAML file that another person can read and run again.

## One measurement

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
      max_retries: 1
      on_fail: block
```

| Field | Meaning |
|---|---|
| `action` | what to do, such as `call_skill` or `capture_image` |
| `parameters` | the inputs |
| `expect` | what the result must look like for the step to pass |
| `timeout` | the longest one attempt may take, in seconds |
| `max_retries` | how often to try again |
| `on_fail` | `continue`, or `block` the steps that follow |
| `save_as` | a name for the result |
| `repeat` | how often and how long to repeat |

A later step can use an earlier result as `${system.ram_total_mb}`.

## Repeat it

```yaml
repeat:
  interval_sec: 300
  max_iterations: 288
  journal_path: /tmp/monitors/environmental_baseline.jsonl
  continue_on_fail: true
```

This records one day, every five minutes. Each repetition adds one line to the
journal, and the [research engine](06-research-and-adaptation.md) reads the
same journal.

## The record of a run

Each run is saved with its name, its measurements before and after, how many
steps passed, how long it took, and the result.

## Files that wait

An experiment with `status: template` waits. Change it to `pending` to start it.

Next: [learn equipment](03-skill-lifecycle.md).
