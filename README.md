# Event Optimizer

**Live app:** https://72tefarie-art.github.io/event-optimizer/

Event Optimizer helps you decide which event invitations to accept. You paste in one or more invites, and the tool scores each one using rules you choose, builds a week-by-week plan, and records how each event went so future scores improve.

## Meet the team

The tool works like a small team, where each member has one job:

- **Scout** reads a pasted invite and pulls out the title, host, date, time, and format.
- **Scorekeeper** scores the event's value and its practical side.
- **Judge** turns those scores into GO, MAYBE, SKIP, or CANNOT REGISTER.
- **Gatekeeper** stops and asks you when the Scout was unsure, the score is borderline, or the event is paid.
- **Planner** fits the best events into each week, with at most two per week.
- **Diary** remembers what you attended and how you rated it, so future scores improve.
- **Storyteller** explains each decision in plain English.

## Why

Invitations arrive faster than anyone can attend them, and they aren't equally worth your time. Choosing by gut feeling is hard to repeat, so it's easy to drift into going to the same group's events every week, or to overbook one busy week and skip a better event later. This tool makes the choice explicit: the same rules apply every time, the reasons are visible, and your past experiences feed back into future choices.

It's for anyone who receives more invitations than they can attend and wants a consistent, explainable way to choose.

## Features

- **Scoring:** every invite gets a score from your priority tier, bonuses for qualities you reward, and penalties for overexposure.
- **Organization and topic limits:** the score drops when you've been to the same organization or topic recently, so your calendar stays varied.
- **Learning from ratings:** rate an event after attending, and the tool adjusts future scores for that organization.
- **Weekly planning:** it picks up to two locked events per week, ranks them on the same decision the agent shows, sets aside events that can't be registered for, avoids clashes in the same time slot, and avoids back-to-back evenings.
- **Likelihood percentages:** each score maps to a percentage, so you can see how confident a "yes" is.
- **Review step:** uncertain parses are flagged for you to check before you commit.
- **Side-by-side comparison:** when two events are queued, the comparison appears on its own, with the same decision score the agent uses.
- **Copy-ready RSVP blurb:** generate a registration blurb for any locked event.
- **Backup and move:** export your data to a file and import it into another browser.
- **Two engines, one set of rules:** a browser app for everyday use and a Python engine for scripting and batch work. The scoring and decision rules match; the planner and approval step are noted under Agent mode.

## How it works

- **Priority tier:** each event starts with points based on how important it is to you. Bonuses apply for qualities you choose to reward, such as format and timing.
- **Organization limit:** an organization you've attended 3 or more times in the last 90 days loses 20 points. Tier 1 private invites and End-of-Year Finales are exempt, and an event is never counted against itself.
- **Topic limit:** a topic you've attended 2 or more times in the last 30 days loses 10 points.
- **Learned from your ratings:** for each organization, the average of your ratings over the past 365 days adjusts the score. An average of 4.5 or higher adds 10 points, 3.8 or higher adds 5, 2.7 or lower subtracts 5, and 2.2 or lower subtracts 10.
- **Cut-off:** events scoring below 55 on value are rejected.
- **Weekly plan:** each ISO week (Monday to Sunday) gets at most two locked events. The browser planner ranks events on the blended decision (value 60%, logistics 40%, see below), so an event that cannot be registered for is never locked. It sets aside any event that is full or skipped, avoids two events in the same time slot, and avoids back-to-back evenings, except for Tier 1 private invites.
- **Likelihood:** each score maps to a percentage using a fixed curve centred on 70 (70 is about 50%, 85 is about 87%, and 55 is about 13%).

### Logistics rubric (Python engine and browser app)

A separate 0–100 check for the practical side of an invite. It is combined with the value score in the decision below. Each criterion is scored 0–10 and weighted:

| Criterion | Weight | How it's scored |
|---|---|---|
| Seats | 20 | Open 10, unknown 5, full or waitlist 0 (gated: shown as "Waitlist only") |
| Time and travel | 15 | Online 9, in person 6, minus 2 if over 2 hours |
| Prep needed | 10 | Nothing 10, account only 8, software and an API key 4 |
| Concrete output | 20 | Working build 9, plan 6, none 2 |
| Cost | 10 | Free 10, paid 4 (no price shown counts as free) |
| Host credibility | 10 | Your judgment, 0–10 |
| Group size | 5 | 100+ attendees 8, 20–99 6, under 20 4, not shown 5 |
| Goal fit | 10 | Your judgment against your current goal, 0–10 |

`rubric_score(EventLogistics(...))` in Python returns the total, a band, and the points from each criterion. The browser app uses the same rubric.

### Go / no-go decision (Python engine and browser app)

`decide(evaluation, logistics)` combines the value score (60%) and the logistics score (40%) into one 0–100 number, then gives a verdict:

| Score | Verdict | Meaning |
|---|---|---|
| 75–100 | GO | Worth going |
| 50–74 | MAYBE | Worth considering if your calendar allows |
| 0–49 | SKIP | Not worth your time |

Two gates override the number. A full event is **CANNOT REGISTER**, because only the waitlist is open. An event the value rules reject (for example, a hard conflict or the energy check) is **SKIP**.

### Agent mode (browser app)

Paste every invite you want to compare into the **team box** (the one under the crew cards), one after another, or separated by `---`. Press **Send the team to work**. The app splits the text into invites, reads each one, scores it, decides, and plans the week. It shows a ranked recommendation at the top and replaces the current queue.

Tag each invite with hashtags to set its judgment calls, since the shared checkboxes don't apply in agent mode:

- `#founders`: high-leverage people or hosts (+20)
- `#output`: a concrete build or deal (+20)
- `#familiar`: an organization you already know
- `#topic:your-tag`: the topic tag for fatigue checks

The agent is rules-based. It follows the same fixed rules as the Python engine and doesn't call a language model, so it needs no API key and uses no tokens.

### You make the call when it matters (browser app)

The agent decides on its own only when it's confident and the stakes are low. It stops for you in three cases:

- **Unsure parse:** a field it had to guess (see *Checking its own guesses* below).
- **Borderline score:** the verdict is MAYBE, a score between 50 and 74.
- **Paid event:** spending money is high stakes.

When it stops, you choose **Approve: go**, **Hold**, or **Skip**, and you can add a short reason. Each choice goes into a **decision log**, and the summary shows how often you agreed with the agent. The log is saved with your backup file. Full events (CANNOT REGISTER) don't need a decision, because there's nothing to register for.

The Python engine doesn't have this approval step yet, and its weekly planner still ranks on the value score alone. The browser planner uses the blended decision, so the two can differ until that is ported.

### Watch the team work (browser app)

On a desktop-width screen (1100px and wider), a **Team on the floor** dock sits to the right of the clipboard with all seven agents. When you run the team, each agent lights up and moves in turn, and its card shows its live status. On smaller screens the same crew appears inside the level bar instead.

### It keeps itself up to date (browser app)

You only need the team box. The single-event form is tucked under "Add one event by hand" for the rare case you want it.

- **Paste as many as you like:** invites can be separated by `---`, or just pasted one after another. Each invite starts at its own date header. Even in the by-hand box, several invites go to the team, so nothing is merged.
- **Compare runs itself:** once two events are queued, the head-to-head result appears on the Compare tab without a click. Its cards show the same decision score and verdict as the agent, with the value and logistics breakdown.
- **Attendance tab:** shows what is coming up with each event's verdict. Once an event's date has passed, it shows a one-tap **"Did you go?"** check-in: yes opens a 1–5★ rating, no removes the event from the queue.
- **Ratings:** past attended events with no rating get a quick star row, so the learned ROI keeps training.
- **Always current:** the Compare view, the level bar, the attendance tab and the weekly schedule refresh on every change. Nothing needs a tab click.

### Game layer (browser app)

The app is laid out as a simple simulator: a heads-up display (HUD) at the top, retro raised buttons, and an XP bar made of segments. It keeps score like a game, without changing any rule. You earn **10 points** for each decision, **20 points** for each attended event you log, and **5 points** for each rating. Every 100 points is a new level, and the bar shows your progress to the next one. The bar also counts the weeks you've reviewed.

### How the team decided (browser app)

Under **Show how the team decided**, each queued event has three steps: **Read the invite** (what it found in the text and where it had to guess), **Score it** (every point and why), and **Decide** (the verdict, with a plain-English explanation).

The parser reads the title from the line above the date, and the organization from "Presented by" (or "Hosted by"). If neither line is in the paste, it uses "You are invited by [name]" and flags it for review. If there is no name at all, it says "Unknown host" and flags it too. It also reads seats, format, cost, prep, deliverable, and attendee count from the wording. The text can't tell the app whether the hosts are high-leverage people or how well the event fits your goal. Those default to your checkbox choice or a neutral 5, so check them before deciding.

## Checking its own guesses

The parser reads phrases from the invite text and makes an estimate for each field. Exact matches count as fully certain, loose matches are less certain, and missing fields fall back to a default. Any field below 0.7 confidence is flagged. So is any event that scores within 5 points of another top-three choice, compared on the blended decision score. Flagged events appear in the review panel, so you can check them before deciding.

![The Event Optimizer page](assets/screenshot.png)

## Usage

**Browser app:** open `index.html`, or visit the live app above.

1. **Plan.** Paste one or more invites into the team box and press **Send the team to work**. Each event gets a decision score, a verdict, and a likelihood percentage.
2. **Review.** Check anything in **Review before deciding**. Correct the tier if it's wrong, then click **Confirm**.
3. **Compare.** With two events queued, the comparison appears on the Compare tab. You can also pick any two events in the dropdowns.
4. **Track.** After an event's date passes, the app asks "Did you go?" in one tap. Rate it from 1 to 5 stars to train the learned ROI, or use **+ Mark Attended** on a locked event.
5. **Back up.** Use **Export JSON** and **Import JSON** to save your data or move it to another browser.

Your data is stored in the browser you use (localStorage). It stays on that browser and does not sync across devices.

**Python (3.10 or newer):**

```bash
python3 event_optimizer_v6_3.py
```

The demo writes to `attendance_log.demo.json`, so it never touches your real `attendance_log.json`. The real file is git-ignored.

## Development philosophy

- **Plain and inspectable:** the Python engine uses only the standard library, and the browser app is a single HTML file with no build step. You can read every rule in one place.
- **Same rules everywhere:** the browser and Python versions share field names, scoring rules, and data formats. When a rule changes, both should change together. The planner gap noted under Agent mode is the one known difference.
- **Show uncertainty instead of hiding it:** when the parser isn't sure, it says so and asks you to check, rather than quietly guessing.
- **Your ratings are the source of truth:** the tool learns from what you actually experienced, not from a fixed opinion about any organization.
- **Keep old data working:** older backups and files still load, so a schema change never strands your history.
- **Be honest about limits:** the scores reflect your rules, not an objective measure of quality.

## Files

- `index.html`: the browser app. It runs entirely in your browser.
- `event_optimizer_v6_3.py`: the Python version of the same rules, with a demo.
- `legacy/event_optimizer_v6_1.py`: the earlier version, kept for reference only. It does not match the current rules.
- `assets/`: images used by the app and this page.

## Data format

The browser app and the Python version use the same record fields: `eventId`, `eventName`, `orgName`, `isoDate`, `topicTag`, and `rating`. Backup files and `attendance_log.json` include `schemaVersion: 2`. The browser's localStorage does not. Older files still load. Python event IDs come from the name and date, so they won't match the browser's IDs. The browser matches those records by name and date instead.

## Limitations

- The scores reflect the rules you set. They do not measure how good an event actually is.
- The percentages come from a fixed formula. They have not yet been checked against real outcomes.
- The parser works on pasted text, so it may miss details on event pages with unusual layouts.
- The Python weekly planner ranks on the value score alone, while the browser planner uses the blended decision.
- Data lives in one browser. Use Export JSON to keep a copy.
