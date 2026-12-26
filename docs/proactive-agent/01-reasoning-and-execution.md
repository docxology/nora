---
title: The Parts of Nora
summary: One program runs the experiments, one studies the results, and a chat assistant helps to plan.
order: 1
eyebrow: Chapter 1
---

# The Parts of Nora

| Part | What it does | Needs a language model |
|---|---|---|
| **nano-os-agent** | runs experiments, repeats failed steps within limits, records results | no |
| **Skills** | read an instrument, set a control, analyse a file | no |
| **Research engine** | finds questions in the records and tests them | no |
| **PicoClaw** | chat, planning, explanations, writing readers for new devices | yes |
| **Application** | names the subjects of a field and speaks to its people | as it chooses |

Experiments continue when the network or the chat is off. A week of
measurements runs from a file on the board.

```mermaid
flowchart LR
    P["Person or PicoClaw"] --> T["Experiment file"]
    T --> N["nano-os-agent"]
    N --> S["Skills"]
    S --> J["Journals"]
    J --> R["Research engine"]
    R --> B["Notebook"]
    B --> P
```

## From a request to a measurement

1. PicoClaw looks at the installed skills and the experiments that are running.
2. If a skill fits, it uses the skill.
3. If none fits, Nora [learns the equipment](03-skill-lifecycle.md) first.
4. The answer is given from the recorded result.

## Why everything goes through skills

A camera, a neural processor or an I2C sensor on a small board needs the right
start-up, a time limit and a memory limit. A skill holds these in one place, so
every experiment uses the device in the same way and leaves the same record.

The rules for each part are in
[AGENTS.md](https://github.com/vbaulin/nora/blob/main/AGENTS.md) and
[HARDWARE_BOUNDARY.md](https://github.com/vbaulin/nora/blob/main/HARDWARE_BOUNDARY.md).

Next: [describe an experiment](02-task-contract.md).
