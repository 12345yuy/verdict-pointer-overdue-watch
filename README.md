# verdict-pointer-overdue-watch

A small, dependency-free shell that decides what to do while waiting for an external reviewer's verdict. You hand the reviewer a minimal pointer — a commit SHA plus a path — and the verdict is meant to land back in the repository. Given each pointer's age in patrol cycles and the last observed page signal, the pure functions in `src/verdict_watch.py` classify every pointer and return one quiet / check / act_now verdict for the patrol.

## Where the idea comes from

Long review reports kept getting truncated when pasted into a chat window. So the workflow changed: send a minimal pointer — a commit SHA and a path — and read the verdict back from the repo. That fixed truncation and created a new failure mode: silence. A sent pointer with no verdict could mean the reviewer was still thinking, a banner error nobody saw, or a full context window that would never answer. Waiting quietly burned hours; resending blindly duplicated work. The fix was a patrol rule: after one cycle without a verdict, go look at the page; escalate only on evidence. This shell is that rule as pure functions.

## Design notes

- Shell only. It decides; it never sends. No network calls, no messages, no writes.
- Age is measured in patrol cycles, not wall-clock absolutes, so a pointer behaves the same whether patrols run every 10 minutes or every hour.
- Signal beats age. An explicit `verdict_arrived` or `context_full` wins over how old the pointer looks.
- `still_thinking` never escalates blindly. While the reviewer is visibly working, the state stays `check_page` at any age.
- Invalid pointers are excluded from the counts but reported in the `invalid` list, so a malformed row is never silently ignored.

States: `awaiting`, `check_page`, `overdue_escalate`, `resend_fresh_session`, `collected`.

Classification: `verdict_arrived` -> `collected`; `context_full` -> `resend_fresh_session`; `banner_error` -> `check_page`; age < 1 cycle -> `awaiting`; 1–2 cycles -> `check_page`; >= 2 cycles -> `overdue_escalate`, except `still_thinking` stays `check_page` at any age.

## Usage

Create `pointers.json` (invented data):

```json
{
  "pointers": [
    {
      "pointer_id": "ptr-001",
      "sent_at": "2026-06-01T09:00:00",
      "patrol_minutes": 30,
      "signal": "none"
    },
    {
      "pointer_id": "ptr-002",
      "sent_at": "2026-06-01T10:00:00",
      "patrol_minutes": 30,
      "signal": "still_thinking",
      "resends": 1
    },
    {
      "pointer_id": "ptr-003",
      "sent_at": "2026-06-01T08:30:00",
      "patrol_minutes": 30,
      "signal": "verdict_arrived"
    }
  ]
}
```

Run the patrol:

```bash
PYTHONPATH=. python3 -m src.verdict_watch --file pointers.json --now 2026-06-01T11:30:00
```

It prints JSON with `by_state` counts, per-pointer `actions`, the `invalid` list, and an overall `verdict`.

Exit codes:

- `0` — quiet
- `1` — check
- `2` — act_now

## Tests

```bash
python3 -m unittest discover -s test -v
```

20 tests, standard library only.

## License

MIT. See `LICENSE`.
