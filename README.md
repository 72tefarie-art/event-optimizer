# Event Optimizer (v6.3)

**Links:** [Repo](https://github.com/72tefarie-art/event-optimizer) · [Live app](https://72tefarie-art.github.io/event-optimizer/)

A tool that scores, ranks, and schedules event invites. It ships in two parts that follow the same rules:

- `event_optimizer_v6_3.py`: the Python engine and a demo.
- `index.html`: a single-file browser app. It runs entirely in the browser and stores data in localStorage.

## Python engine

- **Weekly scheduling** (`optimize_schedule`): groups events by ISO week (Mon–Sun), gives each week its own 2-event cap, resolves same-slot collisions, and avoids back-to-back evenings (except Tier 1 private invites).
- **Org saturation**: penalizes an org you've attended 3+ times in the last 90 days (-20 pts), except Tier 1 private invites and End-of-Year Finales. The event being scored is excluded from its own count.
- **Topic fatigue**: penalizes a topic tag you've attended 2+ times in the last 30 days (-10 pts).
- **Learned org ROI** (`learned_org_adjustment`): uses only rated events from the 365 days before the event date. Averages of 4.5+ add 10 pts, 3.8+ add 5 pts, 2.7 or below subtracts 5 pts, and 2.2 or below subtracts 10 pts.
- **Head-to-head** (`compare_two`): picks a winner between two events and gives a written verdict.
- **Attendance log** (`AttendanceHistory`): `load()` and `save()` read and write `attendance_log.json`. Logged events are unrated until you rate them. Org names match regardless of spaces or punctuation, so "National IQ" and "NationalIQ" are the same org.

## Browser app (`index.html`)

Open the file in a browser, or host it with GitHub Pages.

1. **Plan**: paste Luma event page text, add a topic tag, and click Optimize Schedule. Use Generate Luma RSVP Blurb on a locked event to copy a registration blurb.
2. **Compare**: pick two queued events to see both score breakdowns side by side.
3. **Track**: click + Mark Attended on a locked event, then tap 1★–5★ to rate it. Ratings feed the learned org ROI.

Use Export JSON and Import JSON to back up or move your data. localStorage is per browser and per site, so data doesn't sync between devices.

## Run the Python demo

```bash
python3 event_optimizer_v6_3.py
```

The demo writes to `attendance_log.demo.json`, so it never touches your real `attendance_log.json`. That file is git-ignored.

Requires Python 3.10+ (uses `X | Y` type unions and `list[...]` generics).
