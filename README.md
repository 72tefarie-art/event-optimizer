# Event Optimizer (v6.3)

<p align="center"><img src="assets/clipboard-frame.jpg" alt="Event Optimizer in a leopard clipboard frame" width="260"></p>

**Links:** [Repo](https://github.com/72tefarie-art/event-optimizer) · [Live app](https://72tefarie-art.github.io/event-optimizer/)

A tool that scores, ranks, and schedules event invites. It ships in two parts that follow the same rules:

- `event_optimizer_v6_3.py`: the Python engine and a demo.
- `legacy/event_optimizer_v6_1.py`: the original v6.1 engine, kept for reference only. It is not in sync with the current rules.
- `index.html`: a single-file browser app. It runs entirely in the browser and stores data in localStorage.

## Python engine

- **Weekly scheduling** (`optimize_schedule`): groups events by ISO week (Mon–Sun), gives each week its own 2-event cap, resolves same-slot collisions, and avoids back-to-back evenings (except Tier 1 private invites).
- **Org saturation**: penalizes an org you've attended 3+ times in the last 90 days (-20 pts), except Tier 1 private invites and End-of-Year Finales. The event being scored is excluded from its own count.
- **Topic fatigue**: penalizes a topic tag you've attended 2+ times in the last 30 days (-10 pts).
- **Learned org ROI** (`learned_org_adjustment`): uses only rated events from the 365 days before the event date. Averages of 4.5+ add 10 pts, 3.8+ add 5 pts, 2.7 or below subtracts 5 pts, and 2.2 or below subtracts 10 pts.
- **Head-to-head** (`compare_two`): picks a winner between two events and gives a written verdict.
- **Likelihood**: each score maps to a probability with a logistic curve centred on 70 (70 → 50%, 85 → ~87%, 55 → ~13%).
- **Review flags** (`uncertain_reasons`, `confirm_event`): each event records how sure the parser was about its tier, macro window, happy-hour wording, date, time, and host. A field with confidence below 0.7 gets a "Review" flag. So does any event that ends up within 5 points of another top-three contender. `confirm_event` marks an event as checked and can correct its tier.
- **Building from text** (`candidate_from_text`): reads tier, macro window, and happy-hour wording from pasted invite text, and fills in the field confidence. Date, time, and host are passed in by you. Set `tier_override` to correct the tier yourself, which counts as certain.
- **Attendance log** (`AttendanceHistory`): `load()` and `save()` read and write `attendance_log.json`. Logged events are unrated until you rate them. Org names match regardless of spaces or punctuation, so "National IQ" and "NationalIQ" are the same org.

## Browser app (`index.html`)

Open the file in a browser, or host it with GitHub Pages.

**Note on review flags:** the parser reads phrases from the event text. When the host line or a phrase is missing, it falls back to a default and flags the event for review. Many normal events will be flagged for that reason. This is deliberate: it's better to check than to trust a guess.

![Planner inside the clipboard frame](assets/screenshot.png)

1. **Plan**: paste Luma event page text, add a topic tag, and click Optimize Schedule. Use Generate Luma RSVP Blurb on a locked event to copy a registration blurb. Each card shows a likelihood percentage. Events that need a look appear in a "Review before deciding" panel at the top: correct the tier if it's wrong, then click Confirm.
2. **Compare**: pick two queued events to see both score breakdowns side by side.
3. **Track**: click + Mark Attended on a locked event, then tap 1★–5★ to rate it. Ratings feed the learned org ROI.

Use Export JSON and Import JSON to back up or move your data. localStorage is per browser and per site, so data doesn't sync between devices.

## Data flow

How an invite moves through the browser app:

```mermaid
flowchart LR
    A[Paste Luma text] --> B[parseLumaText]
    B --> C[(Queue<br/>localStorage)]
    C --> D[optimizeSingleWeek]
    D --> E{Locked?}
    E -- yes --> F[Likelihood + review flags]
    E -- no --> G[Evicted or filtered, review flags still shown]
    F --> H[Mark Attended]
    H --> I[(Attendance log<br/>localStorage)]
    I --> J[Rate 1-5 stars]
    J --> K[Learned org ROI]
    K --> D
```

Record shapes, as stored in the browser and in backup files:

```mermaid
erDiagram
    QUEUE_EVENT ||--o| ATTENDANCE_RECORD : "logged as (by eventId)"
    BACKUP ||--o{ QUEUE_EVENT : contains
    BACKUP ||--o{ ATTENDANCE_RECORD : contains

    QUEUE_EVENT {
        string id
        string name
        string orgName
        string topicTag
        string isoDate
        int exclusivity "0, 10, 20, 30 or 40"
        string macro
        bool isHappyHour
        object conf "confidence per field"
        bool confirmed
    }
    ATTENDANCE_RECORD {
        string id
        string eventId "queue event ID; older records have none"
        string eventName
        string orgName
        string isoDate
        string topicTag
        int rating "null or 1-5"
    }
    BACKUP {
        string version
        int schemaVersion "2"
    }
```

The Python engine reads and writes the same record keys as the browser app (`eventId`, `eventName`, `orgName`, `isoDate`, `topicTag`, `rating`) in `attendance_log.json`. In Python these are snake_case fields on `PastAttendanceRecord`, and `EventCandidate.stable_id` supplies the ID. `attendance_log.json` and browser backups carry `schemaVersion: 2`; the browser's localStorage does not. Older files (a bare list, or the earlier Python key names) still load. Python IDs are derived from name and date, so they won't equal browser queue IDs. The browser falls back to name and date for those records, so they still match.

## Run the Python demo

```bash
python3 event_optimizer_v6_3.py
```

The demo writes to `attendance_log.demo.json`, so it never touches your real `attendance_log.json`. That file is git-ignored.

Requires Python 3.10+ (uses `X | Y` type unions and `list[...]` generics).
