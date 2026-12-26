<p align="center">
  <img src="assets/readme/hero.svg" width="100%" alt="nora: research automation for the laboratory and the field">
</p>

Nora runs experiments and studies the results. It learns by experiment how to
read and control the equipment you connect, measures on schedule, finds
questions in the data, and tests each answer on observations made later.

It runs on a computer of a few watts beside the instruments, on a laptop or on
a server. Measuring and analysis need no language model and no internet. A
chat assistant, [PicoClaw](https://github.com/sipeed/picoclaw), can be added to
plan experiments and write readers for new devices.

[Website](https://vbaulin.github.io/nora/) ·
[Install on a board](INSTALL_BOARD.md) ·
[Install on a server](deploy/README.md) ·
[Examples](docs/applications)

## How it works

<p align="center">
  <picture>
    <source media="(max-width: 600px)" srcset="assets/readme/research-loop-mobile.svg">
    <img src="assets/readme/research-loop.svg" width="100%" alt="Learn equipment, measure, ask, test, confirm on new data, and start again">
  </picture>
</p>

## Try it

Python 3.9 or later on macOS or Linux is enough. The example simulates a bench
with a lamp, a light meter and a reactor, and takes about a minute.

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
   question: heater_w in read_reactor and stirrer_rpm in read_reactor are related
   question: heater_w in read_reactor and temperature in read_reactor are related
   question: stirrer_rpm in read_reactor and temperature in read_reactor are related
3. The notebook

## Confirmed on new observations

- temperature follows heater_w after 0.3 seconds in read_reactor, in the same
  direction (30 new pairs, rank correlation 0.96)
```

## Learning equipment

<picture>
  <source media="(max-width: 600px)" srcset="assets/readme/learning-mobile.svg">
  <img src="assets/readme/learning.svg" width="100%" alt="Light against lamp power: each later measurement was predicted first, and the predictions lie close to the measurements">
</picture>

**To read an instrument**, Nora tries one way after another until two series of
readings in a row pass: the readings arrive, every channel is present, and the
values are physically possible.

| Connected by | What Nora learns by itself |
|---|---|
| Linux driver | sensors for temperature, humidity, pressure, light, voltage, motion and others |
| USB serial port | speed and line format of instruments that print their values |
| I2C | SHT3x, SHT4x and AHT20 climate sensors |
| Table | CSV files written by the instrument's own software |
| Anything else | reports the device, then tests the reader that PicoClaw or you write and lists what to correct |

**To control equipment**, you give the setting, its safe range and the
measurement to watch. Nora varies the setting and predicts each result before
measuring it. The skill is saved when the predictions are right and an earlier
setting still gives the same value.

Each learned skill keeps the experiments behind it. The learning has been tested
with simulated instruments; watch the first series on real equipment.
[Learning equipment in detail](skills/learn_equipment/SKILL.md)

## Finding and testing questions

<picture>
  <source media="(max-width: 600px)" srcset="assets/readme/relationship-mobile.svg">
  <img src="assets/readme/relationship.svg" width="100%" alt="Peaks in heater power are followed by peaks in temperature three samples later">
</picture>

| Nora looks for | Example |
|---|---|
| a change | the level of a signal moved further than its noise |
| a relationship | temperature follows the heater after ten minutes |
| a difference | this month against the last, or one site against another, when an application sets up the comparison |
| a fault in the record | a sensor stopped, reached its limit, or missed part of each day |

A search through many signals finds some relationships by chance. Nora
therefore fixes the delay, the direction and the number of observations when it
finds one, and repeats the test on data recorded afterwards. The notebook lists
what was confirmed, what did not hold and what is still being tested.

[The research engine in detail](skills/research_agent/SKILL.md)

## Running a study

An experiment is a short text file: the steps, what each result must look like,
and how often to repeat. This one learns new instruments, reads all of them
every five minutes and studies the results:

```yaml
- id: learn_equipment_and_research
  name: "Learn new equipment, take readings and study them"
  priority: 4
  status: pending
  steps:
    - id: round
      action: call_skill
      parameters:
        skill_name: learn_equipment
        mode: round
      timeout: 600
      on_fail: continue
      repeat:
        interval_sec: 300
        max_iterations: 288
        continue_on_fail: true
```

Read the notebook at any time:

```bash
echo '{"mode":"notebook"}' | ./skills/research_agent/run.sh
```

## What the person decides

- the safe range of every control
- which physical procedures may run
- what a result means, and whether a relationship is a cause

## Hardware

<p align="center">
  <img src="assets/readme/licheerv-nano.jpg" width="560" alt="LicheeRV Nano with a camera and an antenna, beside a pen and a coin">
</p>

The board in use is the LicheeRV Nano (SG2002, 256 MB of memory). It has a
camera connector, audio, I2C and a small neural processor, and Nora has skills
for them. The program also builds for ordinary Linux computers and servers.

## Used in the field

Vineyard Guard is an application built on Nora. Boards in vineyards calculate
disease risk from the weather, compare months, seasons and sites, and ask the
grower for the observations that only a person can make.
[Vineyard Guard](VINEYARD_GUARD.md) ·
[Build an application for your own field](docs/proactive-agent/08-vineyard-guard.md)

## In this repository

| Path | Contents |
|---|---|
| [`skills/learn_equipment`](skills/learn_equipment) | learning to read and control equipment |
| [`skills/research_agent`](skills/research_agent) | questions, analyses and the notebook |
| [`main.go`](main.go) | the program that runs experiments |
| [`skills/`](skills), [`tasks/`](tasks) | instrument skills and experiment files |
| [`examples/`](examples) | the simulated bench |
| [`docs/`](docs) | the website, examples and the [development plan](docs/autonomous-research-roadmap.md) |

Run the tests with `python3 -m pytest tests`.
