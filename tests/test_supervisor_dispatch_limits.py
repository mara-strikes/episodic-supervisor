import json
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from pacing.audit import AuditLog
from supervisor.config import SupervisorConfig
from supervisor.idempotency import IdempotencyStore, dispatch_key
from supervisor.run import run_once

NOW = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)


class DispatchLimitsTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.state = Path(directory.name) / "state.json"
        self.audit = AuditLog(self.state.with_suffix(".audit.jsonl"))

    def config(self, limits=None):
        data = {"providers": [{"name": "groq", "model": "g"}]}
        if limits is not None:
            data["dispatch_limits"] = limits
        return SupervisorConfig.from_dict(data)

    def test_budget_defers_without_claim_and_retries_next_tick(self):
        cfg = self.config({"max_prepared_per_run": 1})
        queue = [{"job_id": "first"}, {"job_id": "later"}]
        first = run_once(cfg, queue, self.state, audit=self.audit, now=NOW)
        self.assertEqual([x["job_id"] for x in first["dispatched"]], ["first"])
        self.assertEqual(first["deferred_dispatch"], [{"job_id": "later", "reason": "run_budget"}])
        key = dispatch_key("later", "dispatch", {"title": ""})
        self.assertFalse(IdempotencyStore(self.state.with_suffix(".keys.json")).seen(key))
        retry = run_once(cfg, queue, self.state, now=NOW + timedelta(seconds=1))
        self.assertEqual(retry["skipped_duplicate"], ["first"])
        self.assertEqual([x["job_id"] for x in retry["dispatched"]], ["later"])
        self.assertIn("dispatch_deferred", [event["event"] for event in self.audit.read_events()])

    def test_cooldown_uses_last_dispatch_not_last_wake(self):
        cfg = self.config({"min_seconds_between_runs": 60})
        run_once(cfg, [{"job_id": "first"}], self.state, now=NOW)
        for seconds in (15, 59):
            summary = run_once(cfg, [{"job_id": "later"}], self.state,
                               now=NOW + timedelta(seconds=seconds))
            self.assertEqual(summary["deferred_dispatch"], [{"job_id": "later", "reason": "cooldown"}])
        summary = run_once(cfg, [{"job_id": "later"}], self.state,
                           now=NOW + timedelta(seconds=60))
        self.assertEqual([x["job_id"] for x in summary["dispatched"]], ["later"])

    def test_checkin_keeps_escalation_and_quota_unchanged(self):
        cfg = self.config({"max_prepared_per_run": 0})
        summary = run_once(cfg, [{"job_id": "routine"}, {"job_id": "urgent", "kind": "exception"}],
                           self.state, now=NOW)
        self.assertEqual(summary["dispatched"], [])
        self.assertEqual(summary["escalated"], [{"job_id": "urgent", "reason": "exception"}])
        self.assertEqual(summary["deferred_dispatch"], [{"job_id": "routine", "reason": "run_budget"}])
        self.assertEqual(json.loads(self.state.read_text())["quota"].get("requests_groq", 0), 0)
        self.assertFalse(self.state.with_suffix(".keys.json").exists())

    def test_legacy_default_is_unrestricted(self):
        cfg = self.config()
        summary = run_once(cfg, [{"job_id": "a"}, {"job_id": "b"}], self.state, now=NOW)
        self.assertEqual(len(summary["dispatched"]), 2)
        self.assertNotIn("deferred_dispatch", summary)

    def test_bad_values_rejected(self):
        for value in ({"max_prepared_per_run": True}, {"max_prepared_per_run": -1},
                      {"min_seconds_between_runs": 1.5}, {"unknown": 1}, []):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    self.config(value)


if __name__ == "__main__":
    unittest.main()
