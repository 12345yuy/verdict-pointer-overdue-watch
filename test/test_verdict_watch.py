import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.verdict_watch import (
    SIGNALS,
    age_cycles,
    classify,
    evaluate,
    main,
    next_action,
    validate_pointer,
)


def ptr(**kw):
    p = {
        "pointer_id": "review-001",
        "sent_at": "2026-01-01T10:00:00",
        "patrol_minutes": 30,
    }
    p.update(kw)
    return p


class VerdictWatchTests(unittest.TestCase):
    def test_validate_ok_defaults(self):
        self.assertEqual(validate_pointer(ptr()), [])

    def test_validate_ok_all_signals_and_resends(self):
        for i, signal in enumerate(SIGNALS):
            p = ptr(pointer_id=f"review-{i:03d}", signal=signal, resends=i)
            self.assertEqual(validate_pointer(p), [])

    def test_validate_missing_required(self):
        problems = validate_pointer({})
        self.assertIn("missing pointer_id", problems)
        self.assertIn("missing sent_at", problems)
        self.assertIn("missing patrol_minutes", problems)

    def test_validate_bad_signal(self):
        problems = validate_pointer(ptr(signal="page_exploded"))
        self.assertTrue(any("signal" in x for x in problems))

    def test_validate_bad_patrol(self):
        for value in (0, -1, "30", True):
            problems = validate_pointer(ptr(patrol_minutes=value))
            self.assertTrue(any("patrol_minutes" in x for x in problems))

    def test_validate_bad_sent_at_and_resends(self):
        problems = validate_pointer(ptr(sent_at="not-a-date", resends=-1))
        self.assertTrue(any("sent_at" in x for x in problems))
        self.assertTrue(any("resends" in x for x in problems))

    def test_age_cycles_exact_values(self):
        self.assertEqual(age_cycles(ptr(), "2026-01-01T10:15:00"), 0.5)
        self.assertEqual(age_cycles(ptr(), "2026-01-01T10:30:00"), 1.0)
        self.assertEqual(age_cycles(ptr(), "2026-01-01T11:01:00"), 2.03)

    def test_age_cycles_negative_clamp(self):
        self.assertEqual(age_cycles(ptr(), "2026-01-01T09:59:00"), 0.0)

    def test_classify_collected(self):
        self.assertEqual(
            classify(ptr(signal="verdict_arrived"), "2026-01-01T12:00:00"),
            "collected",
        )

    def test_classify_context_full_overrides_age(self):
        self.assertEqual(
            classify(ptr(signal="context_full"), "2026-01-01T10:01:00"),
            "resend_fresh_session",
        )

    def test_classify_banner_error(self):
        self.assertEqual(
            classify(ptr(signal="banner_error"), "2026-01-01T10:01:00"),
            "check_page",
        )

    def test_classify_age_awaiting_check_overdue(self):
        self.assertEqual(classify(ptr(), "2026-01-01T10:29:00"), "awaiting")
        self.assertEqual(classify(ptr(), "2026-01-01T10:30:00"), "check_page")
        self.assertEqual(classify(ptr(), "2026-01-01T11:00:00"), "overdue_escalate")

    def test_classify_still_thinking_age_two_stays_check_page(self):
        self.assertEqual(
            classify(ptr(signal="still_thinking"), "2026-01-01T11:30:00"),
            "check_page",
        )

    def test_next_action_all_five(self):
        expected = {
            "awaiting": "wait_next_patrol",
            "check_page": "inspect_banner_error_or_thinking",
            "overdue_escalate": "resend_pointer_with_summary",
            "resend_fresh_session": "open_new_session_and_resend",
            "collected": "read_verdict_and_close",
        }
        for state, action in expected.items():
            self.assertEqual(next_action(state), action)

    def test_next_action_unknown_raises(self):
        with self.assertRaises(ValueError):
            next_action("lost")

    def test_evaluate_quiet_and_invalid_exclusion(self):
        data = [
            ptr(pointer_id="review-001"),
            ptr(pointer_id="review-002", signal="verdict_arrived"),
            ptr(pointer_id="review-003", signal="bad_signal"),
        ]
        got = evaluate(data, "2026-01-01T10:10:00")
        self.assertEqual(got["total"], 3)
        self.assertEqual(got["verdict"], "quiet")
        self.assertEqual(len(got["actions"]), 2)
        self.assertEqual(len(got["invalid"]), 1)
        self.assertEqual(got["by_state"]["awaiting"], 1)
        self.assertEqual(got["by_state"]["collected"], 1)

    def test_evaluate_check(self):
        got = evaluate([ptr(signal="banner_error")], "2026-01-01T10:01:00")
        self.assertEqual(got["verdict"], "check")
        self.assertEqual(got["by_state"]["check_page"], 1)

    def test_evaluate_act_now_for_overdue_and_context_full(self):
        got = evaluate([ptr()], "2026-01-01T11:00:00")
        self.assertEqual(got["verdict"], "act_now")
        self.assertEqual(got["actions"][0]["state"], "overdue_escalate")

        got = evaluate([ptr(signal="context_full")], "2026-01-01T10:01:00")
        self.assertEqual(got["verdict"], "act_now")
        self.assertEqual(got["actions"][0]["state"], "resend_fresh_session")

    def test_cli_exit_0(self):
        with tempfile.NamedTemporaryFile("w", delete=False, encoding="utf-8") as fh:
            json.dump([ptr()], fh)
            name = fh.name
        try:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = main(["--file", name, "--now", "2026-01-01T10:10:00"])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out.getvalue())["verdict"], "quiet")
        finally:
            os.unlink(name)

    def test_cli_exit_2(self):
        with tempfile.NamedTemporaryFile("w", delete=False, encoding="utf-8") as fh:
            json.dump([ptr()], fh)
            name = fh.name
        try:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = main(["--file", name, "--now", "2026-01-01T11:00:00"])
            self.assertEqual(code, 2)
            self.assertEqual(json.loads(out.getvalue())["verdict"], "act_now")
        finally:
            os.unlink(name)


if __name__ == "__main__":
    unittest.main()
