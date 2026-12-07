"""
Event Optimizer v6.3 - Python engine, kept in parity with the browser app (index.html).

Rules:
- Org saturation and topic fatigue exclude the event being scored (same name and date),
  so marking an event attended never penalizes it on a re-run.
- Attendance is unrated (None) until explicitly rated 1-5. Unrated visits count toward
  saturation but never toward learned ROI.
- Learned ROI uses only rated events from the 365 days before the event date.
- Org names are matched with norm_key(): "National IQ" == "NationalIQ".
"""
# Team (the browser app uses the same names in its UI):
#   Scout          reads pasted invites and pulls out the title, host, date and time  (parse_* / candidate_from_text)
#   Scorekeeper    scores value and logistics                                       (score_single_event / rubric_score)
#   Judge          turns the scores into GO / MAYBE / SKIP / CANNOT REGISTER          (decide)
#   Gatekeeper     stops for a person on unsure, borderline or paid events            (review flags, confirm_event)
#   Planner        fits the best events into each week, max two                       (optimize_schedule)
#   Diary          remembers what you attended and rated                             (AttendanceHistory)
#   Storyteller    explains each decision in plain English                           (explain in the browser app)


from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from enum import Enum
from pathlib import Path
from typing import Literal, Optional

Season = Literal["spring", "summer", "fall", "winter"]
TimeSlot = Literal["morning", "afternoon", "evening"]

LOG_PATH = Path("attendance_log.json")
DEMO_LOG_PATH = Path("attendance_log.demo.json")

SATURATION_WINDOW_DAYS = 90
TOPIC_WINDOW_DAYS = 30
RATING_WINDOW_DAYS = 365
MAX_ORG_VISITS_90D = 2
MAX_TOPIC_VISITS_30D = 2

# Review layer
REVIEW_CONFIDENCE = 0.7      # fields below this need a look
CLOSE_CALL_POINTS = 5        # top-3 scores this close are flagged
P_MIDPOINT = 70              # score that means ~50% likely good
P_SLOPE = 8                  # smaller = sharper probability curve


class ExclusivityTier(Enum):
    TIER_1_HAND_PICKED_PRIVATE = 40     # Direct host invite, unlisted, <40 seats
    TIER_2_UNLISTED_MEMBER_DROP = 30    # Unlisted calendar/member link, <100 seats
    TIER_3_APPROVAL_REQUIRED_CAP = 20   # Public listing, manual vetting, <150 seats
    TIER_4_LARGE_CURATED_SUMMIT = 10    # Gated flagship summit, 150-600 seats
    TIER_5_OPEN_PUBLIC = 0              # Instant RSVP, unvetted


class MacroWindow(Enum):
    REGULAR_WEEK = "Regular Cadence"
    DC_DEEP_TECH_WEEK = "DC / DMV Deep Tech Week"
    DC_STARTUP_TECH_WEEK = "DC Startup & Tech Week / DC Tech Week"
    TECHSGIVING = "Techsgiving Week"
    END_OF_YEAR_FINALE = "End-of-Year / Holiday Finale"


def norm_key(value: str) -> str:
    """Canonical key: lowercase, letters and digits only. 'National IQ' == 'NationalIQ'."""
    return "".join(ch for ch in str(value or "").lower() if ch.isalnum())


def parse_flexible_date(date_str: str) -> date:
    """Parses YYYY-MM-DD, MM/DD/YYYY, MM-DD-YYYY, or 'Dec 9, 2026' style strings."""
    cleaned = str(date_str).strip()
    formats = (
        "%Y-%m-%d",
        "%m/%d/%Y",
        "%m-%d-%Y",
        "%b %d, %Y",
        "%B %d, %Y",
        "%b %d %Y",
        "%B %d %Y",
    )
    for fmt in formats:
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    raise ValueError(
        f"Unsupported date format '{date_str}'. Use YYYY-MM-DD (e.g., 2026-12-09) or 'Dec 9, 2026'."
    )


def _clean_rating(value) -> Optional[int]:
    """None or '' means unrated. Anything else is clamped to 1-5."""
    if value is None or value == "":
        return None
    return max(1, min(5, int(value)))


TIER_RULES = [
    (40, ["private event", "by invitation only", "hand-picked", "hand picked"], ["invite only", "invite-only", "invitation", "invited by"]),
    (30, ["unlisted"], ["member drop", "calendar link"]),
    (20, ["approval required", "request to join"], ["manual approval", "apply to join"]),
    (10, ["summit"], ["conference"]),
]

MACRO_RULES = [
    ("DC / DMV Deep Tech Week", ["deep tech week"], []),
    ("DC Startup & Tech Week", ["startup & tech week", "startup and tech week", "dc tech week"], []),
    ("Techsgiving Week", ["techsgiving"], []),
    ("End-of-Year Finale", ["wrapped", "year-end", "end of year", "holiday party", "holiday salon"], []),
]

HAPPY_HOUR_STRONG = ["happy hour"]
HAPPY_HOUR_LOOSE = ["mixer", "networking drinks", "cocktails"]

# A negation word just before a phrase cancels it: "not a private event".
NEGATION_RE = re.compile(r"\b(?:not|no|isn'?t|aren'?t|without|non)[\s-]+(?:an?\s+|the\s+)?$", re.IGNORECASE)


def detect_phrase(text_lower: str, strong: list[str], loose: list[str], not_found_conf: float = 0.5) -> tuple[bool, float]:
    """Returns (hit, confidence). Strong phrase = 1.0, loose phrase = 0.7, nothing found = not_found_conf."""
    def has(phrase: str) -> bool:
        idx = text_lower.find(phrase)
        while idx != -1:
            if not NEGATION_RE.search(text_lower[max(0, idx - 24):idx]):
                return True
            idx = text_lower.find(phrase, idx + 1)
        return False

    if any(has(p) for p in strong):
        return True, 1.0
    if any(has(p) for p in loose):
        return True, 0.7
    return False, not_found_conf


def extract_event_fields(text: str) -> dict[str, tuple]:
    """Reads tier, macro window and happy-hour wording from event text, with a confidence for each."""
    lower = text.lower()

    tier_value, tier_conf = 0, 0.5
    for value, strong, loose in TIER_RULES:
        hit, conf = detect_phrase(lower, strong, loose)
        if hit:
            tier_value, tier_conf = value, conf
            break

    # Absence of a special macro window is informative, so it gets 0.8 rather than 0.5.
    macro_value, macro_conf = "Regular Cadence", 0.8
    for value, strong, loose in MACRO_RULES:
        hit, conf = detect_phrase(lower, strong, loose)
        if hit:
            macro_value, macro_conf = value, conf
            break

    hh_hit, hh_conf = detect_phrase(lower, HAPPY_HOUR_STRONG, HAPPY_HOUR_LOOSE, not_found_conf=0.8)

    return {
        "tier": (tier_value, tier_conf),
        "macro": (macro_value, macro_conf),
        "happy_hour": (hh_hit, hh_conf),
    }


def p_good(score: float) -> float:
    """Logistic probability that an event with this score is worth attending."""
    return 1 / (1 + math.exp(-(score - P_MIDPOINT) / P_SLOPE))


FIELD_LABELS = {
    "tier": "access tier",
    "macro": "macro window",
    "happy_hour": "happy-hour wording",
    "time": "start time",
    "date": "date",
    "org": "host name",
}


@dataclass(frozen=True)
class EventCandidate:
    name: str
    org_name: str                                 # Canonical host/org name e.g. "AI Build Club"
    date_str: str                                 # Flexible date e.g. "2026-12-09" or "Dec 9, 2026"
    day_index: int                                # 0=Mon ... 6=Sun
    time_slot: TimeSlot                           # "morning", "afternoon", or "evening"
    month: int                                    # 1-12
    season: Season
    start_hour_24: int
    duration_hours: float
    exclusivity: ExclusivityTier
    macro_window: MacroWindow = MacroWindow.REGULAR_WEEK
    topic_tag: str = ""                           # e.g. "ai-agents", "defense-tech"
    # Format & Redundancy Flags
    is_happy_hour: bool = False
    org_has_year_end_event: bool = True
    is_familiar_org: bool = False
    is_different_from_usual: bool = True
    # Stage 1: Hard Gates
    has_hard_conflict: bool = False
    over_budget: bool = False
    # Stage 2: Independent Value Drivers
    new_or_high_leverage_nodes: bool = False      # +20 pts
    concrete_output_leverage: bool = False        # +20 pts
    format_and_timing_fit: bool = False           # +20 pts
    # Friction & Energy
    commute_manageable: bool = True
    excited_to_go: bool = True
    # Review layer: confidence per extracted field (1.0 = certain, 0.5 = default), and user confirmation
    field_confidence: dict = field(default_factory=dict)
    confirmed: bool = False
    event_id: str = ""                            # Stable ID; blank = derived from name + date

    @property
    def parsed_date(self) -> date:
        return parse_flexible_date(self.date_str)

    @property
    def iso_date(self) -> str:
        return self.parsed_date.isoformat()

    @property
    def iso_week_key(self) -> tuple[int, int]:
        iso = self.parsed_date.isocalendar()
        return (iso.year, iso.week)

    @property
    def stable_id(self) -> str:
        return self.event_id or f"{norm_key(self.name)}-{self.iso_date}"


SCHEMA_VERSION = 2

@dataclass
class PastAttendanceRecord:
    """One attended event. Saved with the same keys the browser app uses (see README)."""
    event_name: str
    org_name: str
    date_str: str                                 # Normalized ISO date "YYYY-MM-DD"
    event_id: str = ""                            # Stable ID of the event it was logged from
    topic_tag: str = ""
    rating: Optional[int] = None                  # None = unrated; 1 (low signal) to 5 (elite)


# Disk key -> record field. Reads the browser keys and the older Python keys.
_KEY_MAP = {
    "eventId": "event_id", "eventName": "event_name", "orgName": "org_name",
    "isoDate": "date_str", "topicTag": "topic_tag", "rating": "rating",
    "event_id": "event_id", "event_name": "event_name", "org_name": "org_name",
    "date_str": "date_str", "topic_tag": "topic_tag", "actual_value_rating": "rating",
}


@dataclass
class EventEvaluation:
    event: EventCandidate
    status: Literal[
        "LOCKED",
        "EVICTED_COLLISION",
        "EVICTED_BACK_TO_BACK",
        "EVICTED_WEEKLY_CAP",
        "REJECTED",
        "CANNOT_REGISTER",
        "SKIP",
    ]
    score: int
    band: str
    reasons: list[str] = field(default_factory=list)
    review: list[str] = field(default_factory=list)
    blended: Optional[float] = None               # value (60%) + logistics (40%), set by the planner
    verdict: Optional[str] = None                 # GO / MAYBE / SKIP / CANNOT REGISTER, set by the planner


@dataclass
class WeeklyPlan:
    week_label: str
    locked: list[EventEvaluation]
    evicted: list[EventEvaluation]
    rejected: list[EventEvaluation]


@dataclass
class AttendanceHistory:
    records: list[PastAttendanceRecord] = field(default_factory=list)

    # ---- persistence -------------------------------------------------------
    @classmethod
    def load(cls, path: str | Path = LOG_PATH) -> AttendanceHistory:
        p = Path(path)
        if not p.exists():
            return cls()
        raw = json.loads(p.read_text(encoding="utf-8"))
        items = raw["records"] if isinstance(raw, dict) else raw  # v1 was a bare list
        records = []
        for item in items:
            kwargs = {_KEY_MAP[k]: v for k, v in item.items() if k in _KEY_MAP}
            rec = PastAttendanceRecord(**kwargs)
            rec.date_str = parse_flexible_date(rec.date_str).isoformat()
            rec.rating = _clean_rating(rec.rating)
            records.append(rec)
        return cls(records=records)

    def save(self, path: str | Path = LOG_PATH) -> None:
        out = {
            "schemaVersion": SCHEMA_VERSION,
            "records": [
                {
                    "eventId": r.event_id,
                    "eventName": r.event_name,
                    "orgName": r.org_name,
                    "isoDate": r.date_str,
                    "topicTag": r.topic_tag,
                    "rating": r.rating,
                }
                for r in self.records
            ],
        }
        Path(path).write_text(json.dumps(out, indent=2), encoding="utf-8")

    # ---- logging -----------------------------------------------------------
    def _has_record(self, event_name: str, iso_date: str, event_id: str = "") -> bool:
        key = norm_key(event_name)
        return any(
            (event_id and r.event_id == event_id)
            or (norm_key(r.event_name) == key and r.date_str == iso_date)
            for r in self.records
        )

    def log_attended(self, event: EventCandidate, rating: Optional[int] = None) -> bool:
        """Logs one attended event. Returns False (and logs nothing) if it is already in the log."""
        if self._has_record(event.name, event.iso_date, event.stable_id):
            return False
        self.records.append(
            PastAttendanceRecord(
                event_name=event.name,
                org_name=event.org_name,
                date_str=event.iso_date,
                event_id=event.stable_id,
                topic_tag=event.topic_tag.strip().lower(),
                rating=_clean_rating(rating),
            )
        )
        return True

    def log_from_plan(self, plan: WeeklyPlan, rating: Optional[int] = None) -> int:
        """Logs every LOCKED event in a plan as attended. Returns how many were newly added."""
        return sum(1 for item in plan.locked if self.log_attended(item.event, rating=rating))

    def update_rating(self, event_name: str, new_rating: Optional[int], iso_date: Optional[str] = None) -> bool:
        """Sets the 1-5 rating (or None to clear it). Matches on normalized name, optionally date."""
        key = norm_key(event_name)
        for rec in reversed(self.records):
            if norm_key(rec.event_name) == key and (iso_date is None or rec.date_str == iso_date):
                rec.rating = _clean_rating(new_rating)
                return True
        return False

    # ---- queries used by the scorer ----------------------------------------
    def recent_org_count(self, org_name: str, event_name: str, ref_date_str: str,
                         window_days: int = SATURATION_WINDOW_DAYS) -> int:
        """Visits to this org in the trailing window, excluding the event being scored."""
        target = norm_key(org_name)
        ref = parse_flexible_date(ref_date_str)
        count = 0
        for r in self.records:
            if norm_key(r.org_name) != target:
                continue
            if norm_key(r.event_name) == norm_key(event_name) and r.date_str == ref.isoformat():
                continue
            delta = (ref - parse_flexible_date(r.date_str)).days
            if 0 <= delta <= window_days:
                count += 1
        return count

    def recent_topic_count(self, topic_tag: str, event_name: str, ref_date_str: str,
                           window_days: int = TOPIC_WINDOW_DAYS) -> int:
        """Visits with this topic tag in the trailing window, excluding the event being scored."""
        target = norm_key(topic_tag)
        if not target:
            return 0
        ref = parse_flexible_date(ref_date_str)
        count = 0
        for r in self.records:
            if norm_key(r.topic_tag) != target:
                continue
            if norm_key(r.event_name) == norm_key(event_name) and r.date_str == ref.isoformat():
                continue
            delta = (ref - parse_flexible_date(r.date_str)).days
            if 0 <= delta <= window_days:
                count += 1
        return count

    def learned_org_adjustment(self, org_name: str, ref_date_str: str) -> tuple[int, Optional[str]]:
        """
        Learns from rated events only, within RATING_WINDOW_DAYS before the event date:
        - Avg >= 4.5 -> +10 pts     - Avg >= 3.8 -> +5 pts
        - Avg <= 2.2 -> -10 pts     - Avg <= 2.7 -> -5 pts
        """
        target = norm_key(org_name)
        ref = parse_flexible_date(ref_date_str)
        ratings = []
        for r in self.records:
            if norm_key(r.org_name) != target or r.rating is None:
                continue
            age = (ref - parse_flexible_date(r.date_str)).days
            if 0 <= age <= RATING_WINDOW_DAYS:
                ratings.append(r.rating)
        if not ratings:
            return 0, None
        avg = sum(ratings) / len(ratings)
        label = f"Learned Org ROI ({avg:.1f}/5 across {len(ratings)} rated in 12mo)"
        if avg >= 4.5:
            return 10, f"{label}: +10 pts"
        if avg >= 3.8:
            return 5, f"{label}: +5 pts"
        if avg <= 2.2:
            return -10, f"{label}: -10 pts"
        if avg <= 2.7:
            return -5, f"{label}: -5 pts"
        return 0, None

    def summary_by_org(self) -> dict[str, dict]:
        """Visits per org (rated and unrated) plus the average of rated events only."""
        groups: dict[str, dict] = {}
        for r in self.records:
            key = norm_key(r.org_name)
            g = groups.setdefault(key, {"display_name": r.org_name, "visits": 0, "ratings": []})
            g["visits"] += 1
            if r.rating is not None:
                g["ratings"].append(r.rating)
        out = {}
        for g in sorted(groups.values(), key=lambda g: g["visits"], reverse=True):
            ratings = g["ratings"]
            out[g["display_name"]] = {
                "events_attended": g["visits"],
                "rated_count": len(ratings),
                "avg_roi_rating": round(sum(ratings) / len(ratings), 2) if ratings else None,
            }
        return out

def score_single_event(
    event: EventCandidate,
    history: AttendanceHistory | None = None,
    max_org_visits_90d: int = MAX_ORG_VISITS_90D,
    max_topic_visits_30d: int = MAX_TOPIC_VISITS_30D,
) -> EventEvaluation:
    """Scores one event with the v6.3 rules and past attendance memory."""
    reasons: list[str] = []
    iso = event.iso_date

    # --- STAGE 1: Hard dealbreakers and anti-redundancy ---
    if event.has_hard_conflict:
        return EventEvaluation(event, "REJECTED", 0, "BLOCKED — Hard Conflict",
                               ["Collides with non-negotiable commitment."])
    if event.over_budget:
        return EventEvaluation(event, "REJECTED", 0, "BLOCKED — Over Budget",
                               ["Ticket/travel cost exceeds budget."])

    is_q4 = event.month in (10, 11, 12)
    is_not_finale = event.macro_window != MacroWindow.END_OF_YEAR_FINALE
    is_not_tier1 = event.exclusivity != ExclusivityTier.TIER_1_HAND_PICKED_PRIVATE

    if is_q4 and event.is_happy_hour and is_not_finale and is_not_tier1:
        defer_msg = (
            "Q4 (Oct–Dec) routine happy hour: defer to the org's End-of-Year Finale."
            if event.org_has_year_end_event
            else "Q4 (Oct–Dec) unstructured happy hour lacks Tier 1 private density."
        )
        return EventEvaluation(event, "REJECTED", 0, "DEFERRED — Q4 Happy Hour Rule", [defer_msg])

    recent_visits = (
        history.recent_org_count(event.org_name, event.name, iso, SATURATION_WINDOW_DAYS)
        if history else 0
    )
    effectively_familiar = event.is_familiar_org or recent_visits > 0

    if effectively_familiar and not event.is_different_from_usual:
        return EventEvaluation(
            event, "REJECTED", 0, "SKIPPED — Redundant Wrapper Event",
            [f"Already attended {event.org_name} ({recent_visits}x in 90d) and this format is nothing new."],
        )

    # --- STAGE 2: 0-100 exclusivity-first score ---
    score = event.exclusivity.value
    reasons.append(f"Exclusivity ({event.exclusivity.name}): +{event.exclusivity.value} pts")

    if event.new_or_high_leverage_nodes:
        score += 20
        reasons.append("New/high-leverage founders, VCs, or hosts: +20 pts")
    if event.concrete_output_leverage:
        score += 20
        reasons.append("Concrete output (Substack thesis, deal flow, or co-host lead): +20 pts")
    if event.format_and_timing_fit:
        score += 20
        reasons.append(f"Tight format & timing ({event.duration_hours}h in {event.season}): +20 pts")
    if event.macro_window != MacroWindow.REGULAR_WEEK and event.is_different_from_usual:
        score += 10
        reasons.append(f"Differentiated {event.macro_window.value} catalyst: +10 pts")

    # --- STAGE 2B: saturation, topic fatigue, learned org ROI ---
    if recent_visits > max_org_visits_90d and is_not_tier1 and is_not_finale:
        score -= 20
        reasons.append(
            f"Org Saturation Warning: attended {event.org_name} {recent_visits}x in last 90d "
            f"(max {max_org_visits_90d}): -20 pts"
        )
    elif recent_visits == 0:
        score += 5
        reasons.append(f"Fresh Org Discovery (0 prior visits to {event.org_name} in 90d): +5 pts")

    if history and event.topic_tag:
        topic_hits = history.recent_topic_count(event.topic_tag, event.name, iso, TOPIC_WINDOW_DAYS)
        if topic_hits >= max_topic_visits_30d and is_not_tier1:
            score -= 10
            reasons.append(
                f"Topic Fatigue ('{event.topic_tag}' attended {topic_hits}x in last 30d): -10 pts"
            )

    if history:
        learned_delta, learned_note = history.learned_org_adjustment(event.org_name, iso)
        if learned_delta != 0 and learned_note:
            score += learned_delta
            reasons.append(learned_note)

    if not event.commute_manageable and is_not_tier1:
        score -= 15
        reasons.append(f"High {event.season} commute friction: -15 pts")
    if event.duration_hours > 4.0 and event.exclusivity.value < 20:
        score -= 15
        reasons.append("4h+ duration without strict curation: -15 pts")

    score = max(0, min(100, score))

    # --- STAGE 3: energy check and minimum threshold ---
    if not event.excited_to_go and is_not_tier1:
        return EventEvaluation(event, "REJECTED", score, "REJECTED — Fails Energy Check",
                               reasons + ["Fails 'happening tomorrow' test."])
    if score >= 85:
        band = "P1 — Inner-Circle Lock (85-100)"
    elif score >= 70:
        band = "P2 — High-Signal Yes (70-84)"
    elif score >= 55:
        band = "P3 — Conditional Backup (55-69)"
    else:
        return EventEvaluation(event, "REJECTED", score, "P4 — Automatic No (<55)", reasons)

    return EventEvaluation(event, "LOCKED", score, band, reasons)


def compare_two(
    option_a: EventCandidate,
    option_b: EventCandidate,
    history: AttendanceHistory | None = None,
    logistics: dict[str, EventLogistics] | None = None,
) -> dict:
    """Head-to-head comparison of two events, with a winner and a written verdict.
    Ranks on the same blended decision as the planner and the browser app."""
    eval_a = score_single_event(option_a, history=history)
    eval_b = score_single_event(option_b, history=history)
    for ev_eval in (eval_a, eval_b):
        ev_eval.decision = decide(ev_eval, (logistics or {}).get(ev_eval.event.name) or EventLogistics(name=ev_eval.event.name))
        ev_eval.blended = ev_eval.decision.score
        ev_eval.verdict = ev_eval.decision.verdict

    if eval_a.status == "REJECTED" and eval_b.status != "REJECTED":
        winner, runner_up = eval_b, eval_a
        verdict = f"PICK '{eval_b.event.name}' — '{eval_a.event.name}' failed the gates ({eval_a.band})."
    elif eval_b.status == "REJECTED" and eval_a.status != "REJECTED":
        winner, runner_up = eval_a, eval_b
        verdict = f"PICK '{eval_a.event.name}' — '{eval_b.event.name}' failed the gates ({eval_b.band})."
    elif eval_a.status == "REJECTED" and eval_b.status == "REJECTED":
        winner, runner_up = eval_a, eval_b
        verdict = f"SKIP BOTH — Neither cleared the 55-pt bar ({eval_a.band} vs. {eval_b.band})."
    else:
        # A bookable event ranks ahead of a full one, then the blended decision decides.
        ranked = sorted(
            [eval_a, eval_b],
            key=lambda x: (x.verdict != "CANNOT REGISTER", x.blended, x.event.exclusivity.value),
            reverse=True,
        )
        winner, runner_up = ranked[0], ranked[1]
        margin = round(winner.blended - runner_up.blended, 1)
        verdict = (
            f"PICK '{winner.event.name}' ({winner.blended}/100, {winner.verdict}) over "
            f"'{runner_up.event.name}' ({runner_up.blended}/100, {runner_up.verdict}) [+{margin} pt edge]."
        )

    return {"verdict": verdict, "winner": winner, "runner_up": runner_up}


def _optimize_single_iso_week(
    week_label: str,
    events: list[EventCandidate],
    max_events: int = 2,
    allow_back_to_back_evenings: bool = False,
    history: AttendanceHistory | None = None,
    logistics: dict[str, EventLogistics] | None = None,
) -> WeeklyPlan:
    qualifying: list[EventEvaluation] = []
    evicted: list[EventEvaluation] = []
    rejected: list[EventEvaluation] = []

    # Same decision as the browser app: value and logistics blended, full events set aside.
    # An event with no logistics given uses the defaults, as the browser does for missing fields.
    for ev in events:
        res = score_single_event(ev, history=history)
        log = (logistics or {}).get(ev.name) or EventLogistics(name=ev.name)
        decision = decide(res, log)
        res.blended = decision.score
        res.verdict = decision.verdict
        if res.status == "REJECTED":
            rejected.append(res)
            continue
        if decision.verdict in ("CANNOT REGISTER", "SKIP"):
            res.status = "CANNOT_REGISTER" if decision.verdict == "CANNOT REGISTER" else "SKIP"
            res.reasons.append(
                "Full: waitlist only, so it cannot be locked." if decision.verdict == "CANNOT REGISTER"
                else f"Blended {decision.score}/100 is below the go/maybe line."
            )
            evicted.append(res)
            continue
        qualifying.append(res)

    qualifying.sort(key=lambda r: (r.blended, r.event.exclusivity.value), reverse=True)

    # Review flags: uncertain fields, plus close calls among the top three contenders
    for item in qualifying:
        item.review = uncertain_reasons(item.event)
    contenders = qualifying[:3]
    for i, a in enumerate(contenders):
        for b in contenders[i + 1:]:
            if abs(a.blended - b.blended) >= CLOSE_CALL_POINTS:
                continue
            if not a.event.confirmed:
                a.review.append(f"Close call: within {CLOSE_CALL_POINTS} pts of '{b.event.name}' ({b.blended} vs {a.blended}).")
            if not b.event.confirmed:
                b.review.append(f"Close call: within {CLOSE_CALL_POINTS} pts of '{a.event.name}' ({a.blended} vs {b.blended}).")

    # Step 1: same date and time slot collisions
    slot_winners: dict[tuple[str, TimeSlot], EventEvaluation] = {}
    collision_free: list[EventEvaluation] = []
    for item in qualifying:
        slot_key = (item.event.iso_date, item.event.time_slot)
        if slot_key in slot_winners:
            winner = slot_winners[slot_key]
            item.status = "EVICTED_COLLISION"
            item.reasons.append(
                f"Lost {item.event.iso_date} ({item.event.time_slot}) collision to "
                f"'{winner.event.name}' ({winner.blended}/100)."
            )
            evicted.append(item)
        else:
            slot_winners[slot_key] = item
            collision_free.append(item)

    # Step 2: weekly cap and back-to-back evening recovery
    locked: list[EventEvaluation] = []
    booked_evening_days: set[int] = set()
    for item in collision_free:
        if len(locked) >= max_events:
            item.status = "EVICTED_WEEKLY_CAP"
            item.reasons.append(
                f"Weekly cap ({max_events} events) reached; scored {item.blended}/100 "
                f"vs. cutoff {locked[-1].blended}/100."
            )
            evicted.append(item)
            continue

        is_adjacent_evening = (
            item.event.time_slot == "evening"
            and not allow_back_to_back_evenings
            and item.event.exclusivity != ExclusivityTier.TIER_1_HAND_PICKED_PRIVATE
            and (
                (item.event.day_index - 1) in booked_evening_days
                or (item.event.day_index + 1) in booked_evening_days
            )
        )
        if is_adjacent_evening:
            item.status = "EVICTED_BACK_TO_BACK"
            item.reasons.append("Skipped to avoid back-to-back evening burnout (not Tier 1 private).")
            evicted.append(item)
            continue

        locked.append(item)
        if item.event.time_slot == "evening":
            booked_evening_days.add(item.event.day_index)

    locked.sort(key=lambda r: (r.event.parsed_date, r.event.start_hour_24))
    return WeeklyPlan(week_label=week_label, locked=locked, evicted=evicted, rejected=rejected)


def optimize_schedule(
    events: list[EventCandidate],
    max_events_per_week: int = 2,
    allow_back_to_back_evenings: bool = False,
    history: AttendanceHistory | None = None,
    logistics: dict[str, EventLogistics] | None = None,
) -> list[WeeklyPlan]:
    """Groups candidates by ISO week (Mon-Sun) and applies a separate cap to each week.
    logistics maps an event name to its EventLogistics; events without one use the defaults."""
    by_week: dict[tuple[int, int], list[EventCandidate]] = {}
    for ev in events:
        by_week.setdefault(ev.iso_week_key, []).append(ev)

    plans = []
    for (iso_year, iso_week), week_events in sorted(by_week.items()):
        plans.append(
            _optimize_single_iso_week(
                week_label=f"{iso_year}-W{iso_week:02d}",
                events=week_events,
                max_events=max_events_per_week,
                allow_back_to_back_evenings=allow_back_to_back_evenings,
                history=history,
                logistics=logistics,
            )
        )
    return plans


def uncertain_reasons(event: EventCandidate) -> list[str]:
    """Plain-language reasons for uncertain fields (empty once the event is confirmed)."""
    if event.confirmed:
        return []
    reasons = []
    for key, conf in event.field_confidence.items():
        if conf < REVIEW_CONFIDENCE:
            why = "not found in the text, using a default" if conf == 0.5 else "only a loose match"
            reasons.append(f"Unsure about {FIELD_LABELS.get(key, key)}: {why}.")
    return reasons


def confirm_event(event: EventCandidate, tier: ExclusivityTier | None = None) -> EventCandidate:
    """Marks the event as checked by you, optionally correcting its tier."""
    return replace(
        event,
        exclusivity=tier or event.exclusivity,
        field_confidence={k: 1.0 for k in event.field_confidence},
        confirmed=True,
    )


def field_confidence_from_text(text: str, tier_overridden: bool = False) -> dict[str, float]:
    """Confidence per field for the review layer. A tier you set yourself counts as certain."""
    fields = extract_event_fields(text)
    return {
        "tier": 1.0 if tier_overridden else fields["tier"][1],
        "macro": fields["macro"][1],
        "happy_hour": fields["happy_hour"][1],
    }


# Macro names as the text reader returns them, mapped to the enum.
_MACRO_BY_TEXT = {
    "Regular Cadence": MacroWindow.REGULAR_WEEK,
    "DC / DMV Deep Tech Week": MacroWindow.DC_DEEP_TECH_WEEK,
    "DC Startup & Tech Week": MacroWindow.DC_STARTUP_TECH_WEEK,
    "Techsgiving Week": MacroWindow.TECHSGIVING,
    "End-of-Year Finale": MacroWindow.END_OF_YEAR_FINALE,
}


def candidate_from_text(
    text: str,
    *,
    name: str,
    org_name: str,
    date_str: str,
    start_hour_24: int,
    duration_hours: float,
    topic_tag: str = "",
    tier_override: ExclusivityTier | None = None,
    **flags,
) -> EventCandidate:
    """
    Builds an EventCandidate from pasted invite text. Tier, macro window and happy-hour
    wording are read from the text, with a confidence for each. Date, time and host are
    given by the caller. Pass tier_override to set the tier yourself (counts as certain).
    Extra keyword flags (new_or_high_leverage_nodes, commute_manageable, ...) go straight through.
    """
    fields = extract_event_fields(text)
    if tier_override is not None:
        exclusivity = tier_override
    else:
        exclusivity = next(t for t in ExclusivityTier if t.value == fields["tier"][0])
    macro = _MACRO_BY_TEXT[fields["macro"][0]]

    d = parse_flexible_date(date_str)
    season = "winter" if d.month in (12, 1, 2) else "spring" if d.month in (3, 4, 5) \
        else "summer" if d.month in (6, 7, 8) else "fall"
    time_slot = "morning" if start_hour_24 < 12 else "afternoon" if start_hour_24 < 17 else "evening"

    return EventCandidate(
        name=name,
        org_name=org_name,
        date_str=date_str,
        day_index=d.weekday(),
        time_slot=time_slot,
        month=d.month,
        season=season,
        start_hour_24=start_hour_24,
        duration_hours=duration_hours,
        exclusivity=exclusivity,
        macro_window=macro,
        topic_tag=topic_tag.strip().lower(),
        is_happy_hour=fields["happy_hour"][0],
        field_confidence=field_confidence_from_text(text, tier_overridden=tier_override is not None),
        **flags,
    )


# --- Demo ----------------------------------------------------------------------
# The demo reads and writes its own log file (attendance_log.demo.json), so running it
# never touches your real attendance_log.json.

# ---------------------------------------------------------------------------
# Logistics rubric: scores the practical side of an invite (can you get in,
# what it costs in time and prep, what you walk away with). It runs alongside
# the 0-100 value score above and does not change it. Each criterion is scored
# 0-10; weight * score / 10 gives points out of 100.
# ---------------------------------------------------------------------------

RUBRIC_WEIGHTS: dict[str, int] = {
    "seats": 20,        # can you actually register?
    "time_travel": 15,  # hours, format and travel
    "prep": 10,         # what you must set up or bring first
    "output": 20,       # what you walk away with
    "cost": 10,         # ticket price (no price shown counts as free)
    "host": 10,         # host and instructor credibility (your judgment)
    "group": 5,         # room size, for networking
    "goal_fit": 10,     # fit with your current goal (your judgment)
}
assert sum(RUBRIC_WEIGHTS.values()) == 100


class Seats(Enum):
    OPEN = "open"
    FULL_WAITLIST = "full_waitlist"
    UNKNOWN = "unknown"


class Format(Enum):
    ONLINE = "online"
    IN_PERSON = "in_person"


class Prep(Enum):
    NONE = "none"
    ACCOUNT_ONLY = "account_only"
    SOFTWARE_AND_KEY = "software_and_key"


class Output(Enum):
    WORKING_BUILD = "working_build"
    PLAN = "plan"
    NONE = "none"


class Cost(Enum):
    FREE = "free"
    PAID = "paid"


@dataclass(frozen=True)
class EventLogistics:
    name: str
    seats: Seats = Seats.UNKNOWN
    format: Format = Format.IN_PERSON
    duration_hours: float = 2.0
    prep: Prep = Prep.NONE
    output: Output = Output.NONE
    cost: Cost = Cost.FREE                 # no price shown = free
    host_credibility: int = 5              # 0-10, from the host's bio
    attendee_count: Optional[int] = None   # None = not shown on the page
    goal_fit: int = 5                      # 0-10, against your current goal


@dataclass
class RubricResult:
    name: str
    total: float
    band: str
    parts: dict[str, float] = field(default_factory=dict)  # points out of each weight


def _clamp10(value: int) -> int:
    return max(0, min(10, int(value)))


def rubric_score(e: EventLogistics) -> RubricResult:
    """Scores logistics 0-100. A full or waitlist-only event is gated, not just scored low."""
    scores: dict[str, int] = {}
    scores["seats"] = {Seats.OPEN: 10, Seats.FULL_WAITLIST: 0, Seats.UNKNOWN: 5}[e.seats]

    time_score = 9 if e.format == Format.ONLINE else 6
    if e.duration_hours > 2.0:
        time_score -= 2
    scores["time_travel"] = max(0, time_score)

    scores["prep"] = {Prep.NONE: 10, Prep.ACCOUNT_ONLY: 8, Prep.SOFTWARE_AND_KEY: 4}[e.prep]
    scores["output"] = {Output.WORKING_BUILD: 9, Output.PLAN: 6, Output.NONE: 2}[e.output]
    scores["cost"] = 10 if e.cost == Cost.FREE else 4
    scores["host"] = _clamp10(e.host_credibility)

    n = e.attendee_count
    if n is None:
        scores["group"] = 5
    elif n >= 100:
        scores["group"] = 8
    elif n >= 20:
        scores["group"] = 6
    else:
        scores["group"] = 4
    scores["goal_fit"] = _clamp10(e.goal_fit)

    parts = {k: RUBRIC_WEIGHTS[k] * v / 10 for k, v in scores.items()}
    total = round(sum(parts.values()), 1)

    if e.seats == Seats.FULL_WAITLIST:
        band = "Waitlist only (cannot register now)"
    elif total >= 85:
        band = "Strong yes (85-100)"
    elif total >= 70:
        band = "Yes (70-84)"
    elif total >= 55:
        band = "Backup (55-69)"
    else:
        band = "No (<55)"
    return RubricResult(e.name, total, band, parts)


def _demo_logistics() -> list[EventLogistics]:
    return [
        EventLogistics(
            name="AI Agents from Scratch (Dec 9)", seats=Seats.FULL_WAITLIST,
            format=Format.IN_PERSON, duration_hours=2.5, prep=Prep.SOFTWARE_AND_KEY,
            output=Output.WORKING_BUILD, cost=Cost.FREE, host_credibility=7,
            attendee_count=122, goal_fit=5,
        ),
        EventLogistics(
            name="Plan Your Next Move with AI (Dec 10)", seats=Seats.OPEN,
            format=Format.ONLINE, duration_hours=1.5, prep=Prep.ACCOUNT_ONLY,
            output=Output.PLAN, cost=Cost.FREE, host_credibility=8,
            attendee_count=None, goal_fit=5,
        ),
    ]


# ---------------------------------------------------------------------------
# Go / no-go decision (0-100). Blends the value score and the logistics rubric:
#   75-100  GO      worth going
#   50-74   MAYBE   worth considering; go if your calendar allows
#   0-49    SKIP    not worth your time
# Gates override the blend: an event rejected by the value rules is SKIP, and a
# full event is CANNOT REGISTER (you can only join the waitlist).
# ---------------------------------------------------------------------------

DECISION_WEIGHT_VALUE = 0.6
DECISION_WEIGHT_LOGISTICS = 0.4
GO_AT = 75
MAYBE_AT = 50
assert abs(DECISION_WEIGHT_VALUE + DECISION_WEIGHT_LOGISTICS - 1.0) < 1e-9


@dataclass
class Decision:
    name: str
    score: float
    verdict: str                       # GO, MAYBE, SKIP, or CANNOT REGISTER
    value_score: int
    logistics_score: float
    reasons: list[str] = field(default_factory=list)


def decide(evaluation: EventEvaluation, logistics: EventLogistics) -> Decision:
    """Combines the value evaluation and the logistics rubric into one go / no-go decision."""
    rubric = rubric_score(logistics)
    blended = round(
        DECISION_WEIGHT_VALUE * evaluation.score + DECISION_WEIGHT_LOGISTICS * rubric.total, 1
    )
    reasons = [
        f"Value score {evaluation.score}/100 (weight {DECISION_WEIGHT_VALUE:.0%})",
        f"Logistics score {rubric.total}/100 (weight {DECISION_WEIGHT_LOGISTICS:.0%})",
    ]

    if logistics.seats == Seats.FULL_WAITLIST:
        verdict = "CANNOT REGISTER"
        reasons.append("Event is full. Only the waitlist is open.")
    elif evaluation.status == "REJECTED":
        verdict = "SKIP"
        reasons.append(f"Rejected by the value rules: {evaluation.band}.")
    elif blended >= GO_AT:
        verdict = "GO"
    elif blended >= MAYBE_AT:
        verdict = "MAYBE"
    else:
        verdict = "SKIP"

    return Decision(
        name=evaluation.event.name, score=blended, verdict=verdict,
        value_score=evaluation.score, logistics_score=rubric.total, reasons=reasons,
    )


DEMO_LOGISTICS: dict[str, EventLogistics] = {}  # filled in main() from _demo_logistics()


def _demo_decisions() -> list[tuple[EventCandidate, EventLogistics]]:
    candidates = [
        candidate_from_text(
            "Presented by AI Build Club DC. Hands-on workshop. Event full, waitlist only.",
            name="AI Agents from Scratch (Dec 9)", org_name="AI Build Club DC",
            date_str="2026-12-09", start_hour_24=18, duration_hours=2.5, topic_tag="ai-agents",
            tier_override=ExclusivityTier.TIER_3_APPROVAL_REQUIRED_CAP,
            new_or_high_leverage_nodes=False, concrete_output_leverage=False,
            format_and_timing_fit=False,
        ),
        candidate_from_text(
            "You are invited by Amir Feizpour. Online workshop on Google Meet.",
            name="Plan Your Next Move with AI (Dec 10)", org_name="Agentic Buildcamp",
            date_str="2026-12-10", start_hour_24=12, duration_hours=1.5, topic_tag="career-planning",
            tier_override=ExclusivityTier.TIER_1_HAND_PICKED_PRIVATE,
            new_or_high_leverage_nodes=True, concrete_output_leverage=False,
            format_and_timing_fit=True,
        ),
    ]
    return list(zip(candidates, _demo_logistics()))


def _demo_seed_records() -> list[PastAttendanceRecord]:
    return [
        PastAttendanceRecord(event_name="AI Build Club Oct Salon", org_name="AI Build Club",
                             date_str="2026-10-14", topic_tag="ai-agents", rating=5),
        PastAttendanceRecord(event_name="AI Build Club Nov Demo", org_name="AI Build Club",
                             date_str="2026-11-04", topic_tag="ai-agents", rating=5),
        PastAttendanceRecord(event_name="AI Build Club Nov Workshop", org_name="AI Build Club",
                             date_str="2026-11-18", topic_tag="ai-agents", rating=4),
    ]


def _demo_candidates() -> list[EventCandidate]:
    return [
        EventCandidate(
            name="AI Build Club: December Agents Night",
            org_name="AI Build Club",
            date_str="Dec 9, 2026",
            day_index=2, time_slot="evening", month=12, season="winter",
            start_hour_24=18, duration_hours=2.5,
            exclusivity=ExclusivityTier.TIER_2_UNLISTED_MEMBER_DROP,
            topic_tag="ai-agents", is_familiar_org=True, is_different_from_usual=True,
            new_or_high_leverage_nodes=True, concrete_output_leverage=True, format_and_timing_fit=True,
        ),
        EventCandidate(
            name="US-Sweden Dual-Use & Deep Tech Forum",
            org_name="National IQ",
            date_str="2026-12-09",
            day_index=2, time_slot="evening", month=12, season="winter",
            start_hour_24=17, duration_hours=2.5,
            exclusivity=ExclusivityTier.TIER_3_APPROVAL_REQUIRED_CAP,
            topic_tag="defense-tech",
            new_or_high_leverage_nodes=True, concrete_output_leverage=True, format_and_timing_fit=True,
        ),
        EventCandidate(
            name="SAIR Holiday Founder Salon",
            org_name="SAIR",
            date_str="2026-12-16",
            day_index=2, time_slot="evening", month=12, season="winter",
            start_hour_24=19, duration_hours=2.5,
            exclusivity=ExclusivityTier.TIER_1_HAND_PICKED_PRIVATE,
            macro_window=MacroWindow.END_OF_YEAR_FINALE,
            topic_tag="founder-salon",
            new_or_high_leverage_nodes=True, concrete_output_leverage=True, format_and_timing_fit=True,
        ),
    ]


def _print_plans(plans: list[WeeklyPlan]) -> None:
    for p in plans:
        print(f"=== {p.week_label} LOCKED ({len(p.locked)}) ===")
        for item in p.locked:
            print(f"  [LOCKED] {item.blended}/100 {item.verdict} ({p_good(item.blended):.0%} likely good) | {item.event.iso_date} | {item.event.name}")
            for r in item.review:
                print(f"       ! REVIEW: {r}")
        for item in p.evicted:
            print(f"  [EVICTED] {item.blended}/100 {item.verdict} | {item.event.name} -> {item.reasons[-1]}")


def main() -> None:
    # Build a candidate from pasted text: "Not a private event" must NOT read as Tier 1.
    sample = "Not a private event. Happy hour with founders, 6 PM - 8 PM"
    typed = candidate_from_text(
        sample, name="Founders Happy Hour", org_name="Beta Labs", date_str="2026-12-11",
        start_hour_24=18, duration_hours=2.0, topic_tag="founders",
        new_or_high_leverage_nodes=True,
    )
    print("Text check:", typed.exclusivity.name, typed.field_confidence)
    print("  review:", uncertain_reasons(typed))

    history = AttendanceHistory.load(DEMO_LOG_PATH)
    if not history.records:
        history.records = _demo_seed_records()

    candidates = _demo_candidates()
    DEMO_LOGISTICS.update({l.name: l for l in _demo_logistics()})

    print("=== PLAN (before logging) ===")
    plans = optimize_schedule(candidates, max_events_per_week=2, history=history, logistics=DEMO_LOGISTICS)
    _print_plans(plans)

    # Log the week-50 locks as attended (unrated), then re-run.
    # Self-exclusion means the logged events should not penalize themselves.
    added = history.log_from_plan(plans[0])
    print(f"\nLogged {added} event(s) as unrated.")
    print("=== PLAN (after logging, self-exclusion check) ===")
    _print_plans(optimize_schedule(candidates, max_events_per_week=2, history=history, logistics=DEMO_LOGISTICS))

    # Rate the event that was actually logged after going, then the org's learned ROI shifts.
    rated = history.update_rating("US-Sweden Dual-Use & Deep Tech Forum", 5, iso_date="2026-12-09")
    print(f"\nRated US-Sweden event: {rated}")

    duel = compare_two(candidates[0], candidates[1], history=history, logistics=DEMO_LOGISTICS)
    print("\n=== HEAD-TO-HEAD ===")
    print(" ", duel["verdict"])
    for r in duel["winner"].reasons:
        print("   +", r)
    for r in duel["runner_up"].reasons:
        print("   -", r)

    history.save(DEMO_LOG_PATH)
    print("\nOrg summary:", history.summary_by_org())

    print("\n=== LOGISTICS RUBRIC (0-100, separate from the value score) ===")
    for item in _demo_logistics():
        r = rubric_score(item)
        print(f"  {r.total:>5}  {r.band:<36} {r.name}")

    print("\n=== GO / NO-GO DECISION ===")
    for event, logistics in _demo_decisions():
        d = decide(score_single_event(event), logistics)
        print(f"  {d.score:>5}  {d.verdict:<17} {d.name}")
        for reason in d.reasons:
            print(f"          - {reason}")


if __name__ == "__main__":
    main()
