---
title: Teach Nora a New Instrument
summary: Nora runs a series of experiments on a device until it can use it, and saves the skill.
order: 3
eyebrow: Chapter 3
---

# Teach Nora a New Instrument

<picture>
  <source media="(max-width: 600px)" srcset="../../assets/readme/learning-mobile.svg">
  <img src="../../assets/readme/learning.svg" alt="Light against lamp power: each later measurement was predicted first, and the predictions lie close to the measurements">
</picture>

The figure shows a simulated lamp. Each green dot is one experiment: Nora set
the power and measured the light. An open circle is what Nora expected before
it measured. When the predictions are right, the skill is saved.

An instrument that only measures is learned in a similar way: Nora tries ways
to read it, and keeps the one that gives complete and possible readings.

## See what is connected

```bash
echo '{"mode":"find"}' | ./skills/learn_equipment/run.sh
```

## Learn to read an instrument

```bash
echo '{"mode":"learn"}' | ./skills/learn_equipment/run.sh
```

| Connected by | What Nora tries |
|---|---|
| Linux driver | the files of the driver, with their units |
| USB serial port | five speeds, and three common line formats |
| I2C | SHT3x, SHT4x and AHT20, recognised by the checksum of their answer |
| Table | CSV files that the instrument's software writes, from the folders in `table_dirs` |

One series is twelve readings. It passes when nine in ten arrive, every channel
is present, and the values are physically possible. After two passing series in
a row, Nora saves the skill `read_<name>` with the range and noise it measured.

## Learn to control equipment

You give the control, its safe range and the measurement to watch:

```json
{"mode": "control", "name": "set_brightness",
 "control": {"skill": "pwm_control", "params": {"channel": "0"},
             "parameter": "duty_cycle",
             "min": 0, "max": 1000000, "rest": 0, "whole_numbers": true},
 "observe": {"skill": "adc_read", "params": {"channel": "1"},
             "key": "raw_value"},
 "settle_seconds": 1}
```

1. Five settings, in random order, cover the range.
2. Each following setting is predicted first and then measured. Nora chooses
   the place where the response is known least.
3. After three correct predictions in a row, an earlier setting is repeated.
4. If it gives the same value, the skill `set_brightness` is saved.

The skill then takes the result you want, `{"target": 1200}`, and finds the
setting. It works inside the range it learned.

Nora stays inside your range and returns the control to `rest` at the end. If
the setting has no clear effect, or the response changes from one time to the
next, Nora reports that and saves no skill.

## A device Nora does not know

It appears under `needs_a_reader`, with its address.

1. PicoClaw or you write a reader from the manual of the device.
2. Nora runs the same series of readings on it and lists what is wrong.
3. The corrected reader is tested again, up to eight times.
4. When it passes, it is installed like the others.

## Learn, measure and study on schedule

Mode `round` learns what is new, reads every learned instrument and runs one
cycle of research. The experiment file
[`030_learn_equipment_and_research.yaml`](https://github.com/vbaulin/nora/blob/main/tasks/030_learn_equipment_and_research.yaml)
repeats it every five minutes.

## What a skill contains

A folder with a description, the program, the facts learned about the device
and every experiment behind them.

```yaml
---
name: my-sensor-snapshot
exec_type: shell
command: ./run.sh
input_format: env
output_format: json
timeout: 30
returns:
  - status
  - temperature_c
  - humidity_percent
---
```

## Tested so far

The learning has been tested with simulated instruments: driver files, serial
instruments, I2C sensors, tables and controls. Watch the first series when you
connect real equipment.

Next: [keep records with their sources](04-evidence-release.md).
