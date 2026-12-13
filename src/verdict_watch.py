import argparse
import json
from datetime import datetime

SIGNALS = ("none", "still_thinking", "banner_error", "context_full", "verdict_arrived")

_STATES = ("awaiting", "check_page", "overdue_escalate", "resend_fresh_session", "collected")

_ACTIONS = {
    "awaiting": "wait_next_patrol",
    "check_page": "inspect_banner_error_or_thinking",
    "overdue_escalate": "resend_pointer_with_summary",
    "resend_fresh_session": "open_new_session_and_resend",
    "collected": "read_verdict_and_close",
}


def _is_int_not_bool(x):
    return isinstance(x, int) and not isinstance(x, bool)


def validate_pointer(p: dict) -> list[str]:
    problems = []
    if not isinstance(p, dict):
        return ["pointer must be a dict"]

    if "pointer_id" not in p:
        problems.append("missing pointer_id")
    elif not isinstance(p["pointer_id"], str):
        problems.append("pointer_id must be a string")

    if "sent_at" not in p:
        problems.append("missing sent_at")
    elif not isinstance(p["sent_at"], str):
        problems.append("sent_at must be an ISO datetime string")
    else:
        try:
            datetime.fromisoformat(p["sent_at"])
        except ValueError:
            problems.append("sent_at must be an ISO datetime string")

    if "patrol_minutes" not in p:
        problems.append("missing patrol_minutes")
    elif not _is_int_not_bool(p["patrol_minutes"]) or p["patrol_minutes"] <= 0:
        problems.append("patrol_minutes must be an integer > 0")

    signal = p.get("signal", "none")
    if signal not in SIGNALS:
        problems.append("signal must be one of: " + ", ".join(SIGNALS))

    resends = p.get("resends", 0)
    if not _is_int_not_bool(resends) or resends < 0:
        problems.append("resends must be an integer >= 0")

    return problems


def age_cycles(p: dict, now: str) -> float:
    sent = datetime.fromisoformat(p["sent_at"])
    current = datetime.fromisoformat(now)
    minutes = (current - sent).total_seconds() / 60
    if minutes < 0:
        return 0.0
    return round(minutes / p["patrol_minutes"], 2)


def classify(p: dict, now: str) -> str:
    signal = p.get("signal", "none")
    if signal == "verdict_arrived":
        return "collected"
    if signal == "context_full":
        return "resend_fresh_session"
    if signal == "banner_error":
        return "check_page"

    cycles = age_cycles(p, now)
    if cycles < 1:
        return "awaiting"
    if cycles < 2:
        return "check_page"
    if signal == "still_thinking":
        return "check_page"
    return "overdue_escalate"


def next_action(state: str) -> str:
    try:
        return _ACTIONS[state]
    except KeyError as exc:
        raise ValueError(f"unknown state: {state}") from exc


def evaluate(pointers: list[dict], now: str) -> dict:
    by_state = {state: 0 for state in _STATES}
    actions = []
    invalid = []

    for p in pointers:
        problems = validate_pointer(p)
        if problems:
            pointer_id = p.get("pointer_id") if isinstance(p, dict) else None
            invalid.append({"pointer_id": pointer_id, "problems": problems})
            continue

        state = classify(p, now)
        by_state[state] += 1
        actions.append(
            {
                "pointer_id": p["pointer_id"],
                "state": state,
                "action": next_action(state),
                "age_cycles": age_cycles(p, now),
            }
        )

    states = [item["state"] for item in actions]
    if all(state in ("awaiting", "collected") for state in states):
        verdict = "quiet"
    elif any(state in ("overdue_escalate", "resend_fresh_session") for state in states):
        verdict = "act_now"
    else:
        verdict = "check"

    return {
        "total": len(pointers),
        "by_state": by_state,
        "actions": actions,
        "invalid": invalid,
        "verdict": verdict,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--file", required=True)
    parser.add_argument("--now", default=datetime.now().isoformat())
    args = parser.parse_args(argv)

    with open(args.file, "r", encoding="utf-8") as fh:
        pointers = json.load(fh)

    result = evaluate(pointers, args.now)
    print(json.dumps(result, indent=2, sort_keys=True))

    return {"quiet": 0, "check": 1, "act_now": 2}[result["verdict"]]


if __name__ == "__main__":
    raise SystemExit(main())
