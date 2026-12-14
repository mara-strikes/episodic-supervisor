# Episodic Supervisor

[![Python](https://img.shields.io/badge/Python-3.11%2B-blue?style=flat-square)](pyproject.toml)
[![Version](https://img.shields.io/badge/version-26.12.1.2-green?style=flat-square)](VERSION.txt)
[![Platform](https://img.shields.io/badge/platform-Linux%20%7C%20Windows-lightgrey?style=flat-square)](#what-it-owns)
[![License](https://img.shields.io/badge/license-MIT-lightgrey?style=flat-square)](LICENSE)

Resume interrupted jobs from the last completed chunk. Review queues in short,
scheduled passes instead of running a permanent supervisor process.

**The boundary:** this repo stores progress and prepares dispatch records.
Your adapter hands work to a worker. This repo does not provide that worker,
install a scheduler by default, or make model API calls from the one-shot loop.

## Try a checkpoint

With Python 3.11 or later, run this from the repository root. It uses a
temporary directory and only the standard library. No account, network call,
or install is needed.

```sh
python examples/resume-checkpoint.py
```

```text
stopped after chunk 1 of 3
resume at index 1
complete: 3 of 3 chunks recorded
```

The example records one finished chunk, reopens the checkpoint through a new
store, and records the rest. A real worker records each chunk **after** its
work is durable. The checkpoint does not roll back a side effect.

## What it owns

| Need | Start here | Boundary |
| --- | --- | --- |
| Resume a job | [Checkpoint store](src/pacing/checkpoint.py) | Progress is a local file per job; it is not a distributed transaction. |
| Track claims and limits | [Heartbeat](src/pacing/heartbeat.py), [quota ledger](src/pacing/quota.py), [audit log](src/pacing/audit.py) | These are primitives, not a hosted coordination service. |
| Run one queue pass | [Supervisor CLI](src/supervisor/run.py), [sample config and queue](examples/) | Prepares dispatches and records duplicates, deferrals, and escalation decisions; hands off no work by itself. |
| Schedule it | [Linux](packaging/linux/), [Windows](packaging/windows/) | Review the unit or task configuration before installing it. |

## Run the sample queue

```sh
python -m venv .venv
.venv/bin/python -m pip install -e '.[test]'
.venv/bin/python -m pytest
.venv/bin/python -m supervisor.run --config examples/config.sample.json \
  --queue examples/queue.sample.json --state ./state.json
```

The command writes state and exits. Keep its state files for the next pass.
Provider names and limits are configuration, not a claim that a subscription
integration is installed. Subscription providers in the sample are disabled.

`max_prepared_per_run` and `min_seconds_between_runs` bound preparation;
they do not run a worker or change the timer cadence. A deferred item can be
considered again. See [tests](tests/) for the behavior this repo exercises.

[Version](VERSION.txt) · [MIT license](LICENSE)
