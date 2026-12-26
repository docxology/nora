# Install Nora on a LicheeRV Nano

You need the board, a microSD card with the system of the board and Python 3,
and a computer on the same network with [Go](https://go.dev/dl) 1.21 or later.
To write the system to a card, follow the
[guide of the manufacturer](https://wiki.sipeed.com/hardware/en/lichee/RV_Nano/1_intro.html).

## 1. Find the board

Write the address of the board in place of `BOARD_IP`:

```bash
ssh root@BOARD_IP "uname -m; python3 --version"
```

The answer is `riscv64` and a version of Python 3.

## 2. Build and copy

On your computer:

```bash
git clone https://github.com/vbaulin/nora.git
```

```bash
cd nora && GOOS=linux GOARCH=riscv64 CGO_ENABLED=0 go build -o nano-os-agent main.go
```

```bash
ssh root@BOARD_IP "mkdir -p /root/nano-os-agent"
```

```bash
scp -r nano-os-agent program.yaml skills tasks root@BOARD_IP:/root/nano-os-agent/
```

The program finds `skills` and `tasks` beside itself.

## 3. Look for equipment

```bash
ssh root@BOARD_IP "echo '{\"mode\":\"find\"}' | /root/nano-os-agent/skills/learn_equipment/run.sh"
```

The answer lists every connected instrument. The temperature of the board
itself is usually there, so the next step works before anything is connected.

## 4. Start the first study

Experiment files with `status: template` wait. Set the study to `pending`:

```bash
ssh root@BOARD_IP "sed -i 's/status: template/status: pending/' /root/nano-os-agent/tasks/030_learn_equipment_and_research.yaml"
```

```bash
ssh root@BOARD_IP "cd /root/nano-os-agent && nohup ./nano-os-agent > /tmp/nora.log 2>&1 &"
```

It learns what is connected and takes a reading every five minutes for a day.

## 5. Read the results

```bash
ssh root@BOARD_IP "tail -n 3 /tmp/monitors/*.jsonl"
```

```bash
ssh root@BOARD_IP "echo '{\"mode\":\"notebook\"}' | /root/nano-os-agent/skills/research_agent/run.sh"
```

The first relationships need forty readings, a little over three hours.

`/tmp` is emptied when the board restarts. For a long study, set `journal_dir`
in the experiment file to a folder on the card, for example
`/root/nano-os-agent/journals`.

## Camera and neural processor

These need the libraries of the chip manufacturer and reserved memory. Do this
only if the study uses images.

1. Check the reserved memory with `grep Cma /proc/meminfo`. If `CmaTotal` is 0,
   add `cma=64M` to the kernel arguments (`/boot/extlinux/extlinux.conf` on most
   systems) and restart.
2. Copy the [library package](https://drive.google.com/file/d/1nhWBeKPAJ9O-7zXrXu0uMwNdArOiBBLm/view)
   to `/root` and unpack it there. [Background, in Russian](https://habr.com/ru/articles/880230/)
3. Copy the [OpenCV build for this board](https://drive.google.com/file/d/1dW5j6Z-oTjgFVn3bI_piCI6ORJamrKq9/view)
   to `/root`.

The skills find the libraries under `/root/libs_patch`.

## If something does not work

| What you see | What to do |
|---|---|
| `Exec format error` | The program was built for another computer. Repeat step 2 with `GOARCH=riscv64`. |
| `python3: not found` | The system on the card has no Python. Use a system image of the manufacturer that has it. |
| An instrument is not listed | Check the cable and `ls /dev/i2c-* /dev/ttyUSB* /dev/ttyACM*`. |
| It is under `needs_a_reader` | Nora has no reader for this part. See [learning equipment](skills/learn_equipment/SKILL.md). |
| The date is 1970 | The board has no internet time. Set it with `date -s`. |

An application such as Vineyard Guard brings its own installation, in its own
repository.
