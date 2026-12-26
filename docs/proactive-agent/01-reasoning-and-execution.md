---
title: The Parts of Nora
summary: Combine open-ended scientific reasoning with a physical system that can keep measuring reliably on its own.
order: 1
eyebrow: Chapter 1
---

# The Parts of Nora

A language model can help choose a measurement, find the skill for a request, or
explain why a step failed. The measurements themselves run without it: a camera
captures on time when the network is down, and a study of a week needs no open
chat.

```text
scientific question -> repeatable task -> physical observation -> evidence
```

## A system that can keep working

| Part | What it does | Left to the others |
|---|---|---|
| PicoClaw | Intent interpretation, capability selection, explanation, and chat/Telegram interaction | Continuous hardware loops or unverified board facts |
| nano-os-agent | Task execution, retries, timeouts, expectations, metrics, journals, and MCP tools | Open-ended scientific interpretation |
| Research engine | Bounded analyses over recorded evidence, and the verdict each one supports | Domain meaning, message delivery, or any action |
| Application adapter | Domain observations, proposal rules, and confirmed domain events | Universal hardware control or unrestricted action |

The research engine works with statistics, within a limit of time and memory,
and needs no language model.

The rules for each part are in
[AGENTS.md](https://github.com/vbaulin/nora/blob/main/AGENTS.md) and
[HARDWARE_BOUNDARY.md](https://github.com/vbaulin/nora/blob/main/HARDWARE_BOUNDARY.md).

## Start from what the instrument can already do

Before answering a board question, PicoClaw should inspect registered skills,
current nano-os-agent tasks, and existing artifacts. A current structured
result comes before the chat history. If no skill exists, Nora
[learns the equipment](03-skill-lifecycle.md), or PicoClaw drafts a skill that
is tested before use.

```mermaid
flowchart TD
    U["User or scheduled intent"] --> L["List skills and current tasks"]
    L --> F{"Matching capability exists?"}
    F -->|yes| C["Call skill, MCP tool, or task"]
    F -->|no| D["Create bounded draft"]
    D --> V["Validate and experiment"]
    V --> C
    C --> E["Read structured result and artifacts"]
    E --> A["Explain only released evidence"]
```

## Why named capabilities matter

A skill holds the controls that a small board needs. Camera initialization, NPU memory, I2C writes, and
repeated monitors require retries, memory limits, evidence capture, and a clear
owner.

Use this order:

1. An existing MCP tool for an immediate one-shot operation.
2. A task YAML for an experiment, repeated measurement, or monitor.
3. A registered skill for a reusable board capability.
4. A draft skill followed by validation and promotion.

After an error, the failure is recorded and the skill is corrected, so the next
attempt is recorded too.

## Why it can work between visits

nano-os-agent measures and records while PicoClaw is offline. A summary or an
unusual result can later start a conversation.

Next: [encode that deterministic work as a task](02-task-contract.md).
