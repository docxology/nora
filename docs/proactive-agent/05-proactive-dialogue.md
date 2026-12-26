---
title: Questions to People
summary: Nora asks when an answer is missing that only a person can give.
order: 5
eyebrow: Chapter 5
---

# Questions to People

Nora studies its own data first. A question goes to a person when the answer
needs their eyes, their knowledge or their decision.

```text
Nora: PF-12. Please inspect the north field for symptoms.
You:  PF-12: no symptoms on the inspected leaves.
```

The number connects the reply to the field, the day and the measurement.

## From reply to record

1. Nora finds the question that the reply belongs to.
2. It writes a draft and asks for what is missing.
3. You confirm the draft.
4. The record is saved.

```text
You:  I applied sulfur yesterday.
Nora: Which field, which product, dose per hectare, treated area and
      application method should I record?
```

## How often it writes

- at most one new question for each subject in a round
- a subject already covered by the daily report is left out
- a "no" closes the question
- everything else is in the notebook, to read at any time

## The working example

[`proactive_field_agent`](https://github.com/vbaulin/nora/tree/main/skills/proactive_field_agent)
does this for vineyards, by Telegram.

| Mode | What it does |
|---|---|
| `observe` | reads the current records |
| `tick` | reads them and prepares at most one question for each subject |
| `status` | lists subjects, records and open questions |
| `proposal_context` | finds the question a reply belongs to |
| `record_decision` | saves a yes, no, later or correction |
| `draft_operation` | prepares a record and lists what is missing |
| `record_operation` | saves the confirmed record |
| `notify` | sends a prepared question |

Next: [find and test questions](06-research-and-adaptation.md).
