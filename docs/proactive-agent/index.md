---
title: Research automation for the laboratory and the field
summary: Nora learns your equipment, measures on schedule, finds questions in the data and tests the answers on new observations.
order: 0
eyebrow: nora
---

# Research automation for the laboratory and the field

<picture>
  <source media="(max-width: 600px)" srcset="../../assets/readme/research-loop-mobile.svg">
  <img src="../../assets/readme/research-loop.svg" alt="Learn equipment, measure, ask, test, confirm on new data, and start again">
</picture>

Nora runs on a computer of a few watts beside the instruments, on a laptop or
on a server. Measuring and analysis need no language model and no internet.

## Learns the equipment

<picture>
  <source media="(max-width: 600px)" srcset="../../assets/readme/learning-mobile.svg">
  <img src="../../assets/readme/learning.svg" alt="Light against lamp power: each later measurement was predicted first, and the predictions lie close to the measurements">
</picture>

Connect an instrument and Nora tries ways to read it until one passes every
check twice. Give it a control with a safe range, and it experiments until it
can predict the result. Both are saved as skills for later experiments.
[How Nora learns equipment](03-skill-lifecycle.md)

## Finds the questions

<picture>
  <source media="(max-width: 600px)" srcset="../../assets/readme/relationship-mobile.svg">
  <img src="../../assets/readme/relationship.svg" alt="Peaks in heater power are followed by peaks in temperature three samples later">
</picture>

Nora compares the signals with each other and with their own past. A
relationship it finds is tested again on data recorded afterwards, and the
notebook says whether it held.
[How Nora finds and tests questions](06-research-and-adaptation.md)

## Try it

Python 3 on macOS or Linux is enough. The example simulates a bench with a
lamp, a light meter and a reactor, and takes about a minute.

```bash
git clone https://github.com/vbaulin/nora.git
cd nora
python3 examples/virtual_bench.py
```

```text
1. Nora experiments with the lamp and the light meter
   learned after 10 experiments, saved as the skill set_light
   asked for 500 lux: power 33.2, measured 505 lux
2. The reactor is connected and runs
   learned to read it: heater_w, stirrer_rpm, temperature
3. The notebook

## Confirmed on new observations

- temperature follows heater_w after 0.3 seconds in read_reactor,
  in the same direction (30 new pairs, rank correlation 0.96)
```

## Where it helps

| Study | Nora does | You decide |
|---|---|---|
| **Bench** | learns controls, measures responses, finds delays between signals | safe ranges, the next material or method |
| **Microscope** | takes images on schedule and measures growth | what a shape means |
| **Fermentation** | follows temperature, gas and sound, compares batches | when to act on a batch |
| **Machine** | follows sound and temperature, reports a change | when to stop and repair |
| **Field station** | follows weather and images through a season | what is seen on the plants, and what is done |

## The guide

1. [The parts of Nora](01-reasoning-and-execution.md)
2. [Describe an experiment](02-task-contract.md)
3. [Learn equipment](03-skill-lifecycle.md)
4. [Records and their sources](04-evidence-release.md)
5. [Questions to people](05-proactive-dialogue.md)
6. [Find and test questions](06-research-and-adaptation.md)
7. [Run your first study](07-run-an-experiment.md)
8. [Build an application](08-vineyard-guard.md)

To install, choose the
[board guide](https://github.com/vbaulin/nora/blob/main/INSTALL_BOARD.md) or
the [server guide](../../deploy/README.md).
