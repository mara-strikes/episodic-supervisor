# episodic-supervisor

Version: see `VERSION.txt` (CalVer).

Two pieces, one repo:

1. **pacing** (`src/pacing/`) - a job pacing library for mbbt-style work:
   resumable partial progress via checkpoints, claim heartbeat with
   staleness detection, per-provider quota pacing, and append-only
   audit logging.
2. **supervisor** (`src/supervisor/`) - an episodic supervisor that uses
   cheap models for a first-pass triage. It runs one-shot: a timer
   wakes it, it triages the queue, prepares dispatches, writes
   state, and exits, so it costs zero RAM between runs.

## Layout

```
src/pacing/       checkpoint, heartbeat, quota, audit
src/supervisor/   config, triage, idempotency, catch-up, one-shot run
tests/            pytest suite for both packages
examples/         sample config and sample queue
packaging/linux/  Quadlet unit + systemd service/timer
packaging/windows/ native Task Scheduler registration (no VM layer)
```

## Model routing

Cheap first pass, in order:

1. Groq (primary)
2. OpenRouter (secondary)

API provider keys are referenced by environment variable name only
and are read at runtime from the environment or the platform's
secure storage.

### Subscription providers (opt-in)

ChatGPT, Claude, and Muse subscriptions are available as providers
with `kind: "subscription"`. They ship disabled
(`"enabled": false, "requires_opt_in": true` in
`examples/config.sample.json`) and join the routing order, after
the API providers, only when the user enables them in their own
config; that edit is the opt-in. Subscription providers carry no
API key: they authenticate with the user's own subscription
session at runtime, and each keeps its own per-provider request
cap and `requests_<name>` ledger counter like any other provider.

Escalation to a frontier model happens only for exceptions, verdicts,
and hard blockers. Every escalation is written to the audit log with
its reason, so the escalation rate is measurable.

Provider request caps are per provider, mirroring a ledger shape with
separate counters (for example `requests_groq` and
`requests_openrouter`) plus a per-run cap counted across providers.

## Running

```sh
python -m venv .venv
.venv/bin/pip install -e '.[test]'
.venv/bin/python -m pytest
.venv/bin/python -m supervisor.run --config examples/config.sample.json \
    --queue examples/queue.sample.json --state ./state.json
```

The run command performs exactly one pass and exits.

Optional internal queue limits (under `dispatch_limits` in your config):

- `max_prepared_per_run`: cap routine dispatch preparations in one pass.
  Omit it for no additional cap, or set it to `0` for a check-in pass.
- `min_seconds_between_runs`: minimum time between passes that prepare
  dispatches. Defaults to `0`. A deferred or empty pass does not reset it.

The limits do not change provider ordering, expiry, or escalation. Deferred
items are reported in `deferred_dispatch` and in the audit log; they do not
claim a deduplication key or consume quota, and can be retried if still
in the queue. These limits govern dispatch preparation, not worker execution
or timer cadence.

## Development

Open ended by design. Providers are config entries, not code:
adding a provider is a new entry with a name, a model, a cap, and
a `kind` (`api` today, `subscription` for the opt-in providers, and
new kinds as adapters land), with no changes to the pacing core.
The pacing library (checkpoint, heartbeat, quota, audit) is
provider and payload agnostic, so new job types plug in through
the queue format without touching it. Dispatch is an extension
point: `run_once` prepares and records dispatches behind the
idempotency store, and worker handoff adapters attach there.
Packaging follows the same shape, a new target is a new unit under
`packaging/` next to the Linux and Windows ones.

## Packaging

- Linux: `packaging/linux/` - a Quadlet container unit driven by a
  systemd timer. The timer is the scheduler; missed ticks coalesce
  into a single catch-up pass.
- Windows: `packaging/windows/` - a native process registered with
  Task Scheduler. No Podman Machine and no WSL: on Windows the
  supervisor is plain orchestration (queue reads, API calls, state
  writes), so it runs as a plain native process.
