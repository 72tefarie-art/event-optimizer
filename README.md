# Event Optimizer

**Live app:** https://72tefarie-art.github.io/event-optimizer/

Event Optimizer helps you decide which event invitations to accept. You paste in an invite, and the tool scores it using rules you choose, builds a week-by-week plan, and records how each event went so future scores improve.

## Who it's for

Anyone who receives more invitations than they can attend and wants a consistent way to choose between them.

## How to use the app

1. **Plan.** Paste the event page text, add a topic tag, and click **Optimize Schedule**. Each event gets a score and a likelihood percentage.
2. **Review.** Events the parser was unsure about appear in **Review before deciding**. Correct the tier if it's wrong, then click **Confirm**.
3. **Compare.** Pick two events to see their score breakdowns side by side.
4. **Track.** After you attend, click **+ Mark Attended** and rate the event from 1 to 5 stars. Ratings adjust future scores for that organization.
5. **Back up.** Use **Export JSON** and **Import JSON** to save your data or move it to another browser.

Your data is stored in the browser you use (localStorage). It stays on that browser and does not sync across devices.

## How the scoring works

- **Priority tier:** each event starts with points based on how important it is to you. Bonuses apply for qualities you choose to reward, such as format and timing.
- **Organization limit:** an organization you've attended 3 or more times in the last 90 days loses 20 points. Tier 1 private invites and End-of-Year Finales are exempt, and an event is never counted against itself.
- **Topic limit:** a topic you've attended 2 or more times in the last 30 days loses 10 points.
- **Learned from your ratings:** for each organization, the average of your ratings over the past 365 days adjusts the score. An average of 4.5 or higher adds 10 points, 3.8 or higher adds 5, 2.7 or lower subtracts 5, and 2.2 or lower subtracts 10.
- **Cut-off:** events scoring below 55 are rejected.
- **Weekly plan:** each ISO week (Monday to Sunday) gets at most two locked events. The planner avoids two events in the same time slot and avoids back-to-back evenings, except for Tier 1 private invites.
- **Likelihood:** each score maps to a percentage using a fixed curve centred on 70 (70 is about 50%, 85 is about 87%, and 55 is about 13%).

## Checking its own guesses

The parser reads phrases from the invite text and makes an estimate for each field. Exact matches count as fully certain, loose matches are less certain, and missing fields fall back to a default. Any field below 0.7 confidence is flagged. So is any event that scores within 5 points of another top-three choice. Flagged events appear in the review panel, so you can check them before deciding.

![Planner inside the clipboard frame](assets/screenshot.png)

## Files

- `index.html`: the browser app. It runs entirely in your browser.
- `event_optimizer_v6_3.py`: the Python version of the same rules, with a demo.
- `legacy/event_optimizer_v6_1.py`: the earlier version, kept for reference only. It does not match the current rules.
- `assets/`: images used by the app and this page.

## Running it

**In the browser:** open `index.html`, or visit the live app above.

**In Python (3.10 or newer):**

```bash
python3 event_optimizer_v6_3.py
```

The demo writes to `attendance_log.demo.json`, so it never touches your real `attendance_log.json`. The real file is git-ignored.

## Data format

The browser app and the Python version use the same record fields: `eventId`, `eventName`, `orgName`, `isoDate`, `topicTag`, and `rating`. Backup files and `attendance_log.json` include `schemaVersion: 2`. The browser's localStorage does not. Older files still load. Python event IDs come from the name and date, so they won't match the browser's IDs. The browser matches those records by name and date instead.

## Limitations

- The scores reflect the rules you set. They do not measure how good an event actually is.
- The percentages come from a fixed formula. They have not yet been checked against real outcomes.
- The parser works on pasted text, so it may miss details on event pages with unusual layouts.
- Data lives in one browser. Use Export JSON to keep a copy.
