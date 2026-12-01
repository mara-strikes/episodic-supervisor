# Windows packaging spec

- Form: native Windows process (system Python), registered with
  Task Scheduler by `Register-EpisodicSupervisor.ps1`.
- Explicitly not used: Podman Machine, WSL, Docker Desktop. On
  Windows those add a Linux VM layer before any work happens; this
  supervisor is API calls and file state only, so it pays no VM rent.
- Scheduling: repetition trigger (default 30 min), `StartWhenAvailable`
  for missed-tick catch-up (one coalesced run, stale queue items are
  skipped by `expires_at` inside the run), `IgnoreNew` for multiple
  instances, 10 minute execution time limit.
- Scope: a Windows install is local-only, for jobs that must happen on
  that machine. The primary supervisor belongs on an always-on Linux
  host; a sleeping Windows box must not be the only copy.
- Secrets: keys arrive via environment / secure storage at run time.
  Nothing secret is written into the script, the task, or this repo.
