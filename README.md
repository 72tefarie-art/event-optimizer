# Event Optimizer (v6.1)

A Python tool that scores, ranks, and schedules networking and event invites.

## What it does

- **Past Attendance Memory** (`AttendanceHistory`): logs attended events to `attendance_log.json`, with an optional 1–5 post-event value rating.
- **Org Saturation Guardrail**: penalizes orgs you've attended 3+ times in 90 days (-20 pts), except Tier 1 private invites and End-of-Year Finales.
- **Adaptive Outcome Learning** (`learned_org_adjustment`): adds or subtracts 5–10 pts for future invites based on past ratings from the same org.
- **Head-to-Head Duel** (`compare_two`): picks a winner between two events with a written verdict.
- **Weekly optimizer** (`optimize_week`): resolves same-slot collisions, enforces a weekly cap, and avoids back-to-back evenings.

## Run

```bash
python3 event_optimizer_v6_1.py
```

Requires Python 3.10+ (uses `X | Y` type unions and `list[...]` generics).
