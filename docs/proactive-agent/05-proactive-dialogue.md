---
title: Ask a Person When It Matters
summary: Send one useful question from a new observation and connect an ordinary-language answer to the right experiment.
order: 5
eyebrow: Chapter 5
---

# Ask a Person When It Matters

The adapter turns a result into a question to a person, and the reply into a
record.

The reference implementation is
[`proactive-field-agent`](https://github.com/vbaulin/nora/tree/main/skills/proactive_field_agent).
It takes one step at a time:

```text
observe -> compare -> propose one next step -> wait -> record decision
```

## What a useful question needs

A proactive application should make these objects explicit:

1. **Subject:** instrument, sample, batch, machine, field, or experimental unit.
2. **Observation:** current measurement with time, source, and units.
3. **Memory:** released observations and confirmed facts for that subject.
4. **Rule:** declared condition that makes a question useful.
5. **Proposal:** one bounded next action or clarification.
6. **Decision:** acceptance, rejection, deferral, or correction.
7. **Outcome:** a later confirmed observation, stored without automatic causal
   interpretation.

The same works in other fields. A microscope can propose a focus check;
a fermenter can ask whether a sample was taken; a machine monitor can request a
bearing inspection.

## How the example processes a reply

| Mode | Purpose |
|---|---|
| `observe` | Ingest current evidence without creating proposals |
| `tick` | Observe and create at most one new proposal per subject |
| `status` | Return profiles, evidence, pending proposals, and research queue |
| `next_proposal` | Select the highest-priority pending proposal |
| `proposal_context` | Resolve a reply to one proposal without writing |
| `record_decision` | Store an explicit accepted/rejected/deferred/corrected decision |
| `draft_operation` | Structure a general operation and identify missing fields |
| `record_operation` | Write only a complete, explicitly confirmed operation |
| `notify` | Package an existing proposal through the normal notification route |

## Give every open question a stable reference

Farmer-facing proposals include an identifier such as `PF-12`. A short reply
can then be resolved to the exact field, disease, or operation follow-up that
created the question.

```text
Board: PF-12 - Please inspect the north field for compatible symptoms.
Human: PF-12: no symptoms on inspected leaves.
```

The first processing step is read-only `proposal_context`. If it resolves one
subject and one domain route, the domain capture skill prepares a structured
draft. Only an explicit second confirmation writes the result.

## Ask when the subject is ambiguous

When a message could refer to more than one field, sample, or operation, the
adapter asks which one is meant.

For example:

```text
Human: I applied sulfur yesterday.
Agent: Which field, which product/code, dose per hectare, treated area, and
       application method should I record?
```

You write in your own words, the adapter drafts the record, and it is saved
after you confirm it.

## How often it writes

The example adapter:

- creates no more than one new proposal per field per tick;
- suppresses a proactive message already covered by the daily disease report;
- preserves the proposal in evidence memory even when delivery is suppressed;
- attaches only artifacts belonging to the relevant alert disease;
- records an operation only after the person confirms that it was done.

## Investigate locally before asking

Many questions can be answered from the records. The next chapter shows how Nora
studies them first, and asks a person when their observation is needed.

Next: [research the evidence on idle time](06-research-and-adaptation.md).
