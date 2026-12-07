from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from enum import Enum
from pathlib import Path
from typing import Literal

Season = Literal["spring", "summer", "fall", "winter"]
TimeSlot = Literal["morning", "afternoon", "evening"]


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


@dataclass(frozen=True)
class EventCandidate:
    name: str
    org_name: str                                 # Canonical host/org name e.g. "AI Build Club"
    date_str: str                                 # ISO date e.g. "2026-12-09"
    day_index: int                                # 0=Mon ... 6=Sun
    time_slot: TimeSlot                           # "morning", "afternoon", or "evening"
    month: int                                    # 1-12
    season: Season
    start_hour_24: int
    duration_hours: float
    exclusivity: ExclusivityTier
    macro_window: MacroWindow = MacroWindow.REGULAR_WEEK
    # Format & Redundancy Flags
    is_happy_hour: bool = False
    org_has_year_end_event: bool = True
    is_familiar_org: bool = False
    is_different_from_usual: bool = True
    # Stage 1: Hard Gates
    has_hard_conflict: bool = False
    over_budget: bool = False
    # Stage 2: Independent Value Drivers (60 pts base)
    new_or_high_leverage_nodes: bool = False      # +20 pts
    concrete_output_leverage: bool = False        # +20 pts
    format_and_timing_fit: bool = False           # +20 pts
    # Friction & Energy
    commute_manageable: bool = True
    excited_to_go: bool = True


@dataclass
class PastAttendanceRecord:
    event_name: str
    org_name: str
    date_str: str                                 # ISO date "YYYY-MM-DD"
    exclusivity_tier: str
    actual_value_rating: int = 3                  # 1 (waste of time) to 5 (elite ROI/deal flow)
    notes: str = ""


@dataclass
class AttendanceHistory:
    records: list[PastAttendanceRecord] = field(default_factory=list)

    @classmethod
    def load(cls, path: str | Path = "attendance_log.json") -> AttendanceHistory:
        p = Path(path)
        if not p.exists():
            return cls()
        raw = json.loads(p.read_text(encoding="utf-8"))
        return cls(records=[PastAttendanceRecord(**item) for item in raw])

    def save(self, path: str | Path = "attendance_log.json") -> None:
        Path(path).write_text(
            json.dumps([asdict(r) for r in self.records], indent=2),
            encoding="utf-8",
        )

    def log_attended(
        self,
        event: EventCandidate,
        actual_value_rating: int = 3,
        notes: str = "",
    ) -> None:
        self.records.append(
            PastAttendanceRecord(
                event_name=event.name,
                org_name=event.org_name,
                date_str=event.date_str,
                exclusivity_tier=event.exclusivity.name,
                actual_value_rating=max(1, min(5, actual_value_rating)),
                notes=notes,
            )
        )

    def recent_org_count(self, org_name: str, reference_date_str: str, window_days: int = 90) -> int:
        """Counts how many times you attended this org's events in the trailing window_days."""
        ref_dt = datetime.strptime(reference_date_str, "%Y-%m-%d").date()
        target = org_name.strip().lower()
        count = 0
        for r in self.records:
            if r.org_name.strip().lower() == target:
                past_dt = datetime.strptime(r.date_str, "%Y-%m-%d").date()
                delta = (ref_dt - past_dt).days
                if 0 <= delta <= window_days:
                    count += 1
        return count

    def learned_org_adjustment(self, org_name: str) -> tuple[int, str | None]:
        """
        Learns from your post-event 1-5 ROI ratings for this org:
        - Avg >= 4.5 -> +10 pts (proven high-signal host)
        - Avg >= 3.8 -> +5 pts
        - Avg <= 2.2 -> -10 pts (historically low-signal room)
        - Avg <= 2.7 -> -5 pts
        """
        target = org_name.strip().lower()
        ratings = [r.actual_value_rating for r in self.records if r.org_name.strip().lower() == target]
        if not ratings:
            return 0, None
        avg = sum(ratings) / len(ratings)
        if avg >= 4.5:
            return 10, f"Learned Org ROI ({avg:.1f}/5 across {len(ratings)} past events): +10 pts"
        if avg >= 3.8:
            return 5, f"Learned Org ROI ({avg:.1f}/5 across {len(ratings)} past events): +5 pts"
        if avg <= 2.2:
            return -10, f"Learned Org ROI ({avg:.1f}/5 across {len(ratings)} past events): -10 pts"
        if avg <= 2.7:
            return -5, f"Learned Org ROI ({avg:.1f}/5 across {len(ratings)} past events): -5 pts"
        return 0, None

    def summary_by_org(self) -> dict[str, dict[str, float | int]]:
        stats: dict[str, list[int]] = {}
        for r in self.records:
            stats.setdefault(r.org_name, []).append(r.actual_value_rating)
        return {
            org: {
                "events_attended": len(vals),
                "avg_roi_rating": round(sum(vals) / len(vals), 2),
            }
            for org, vals in sorted(stats.items(), key=lambda kv: len(kv[1]), reverse=True)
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
    ]
    score: int
    band: str
    reasons: list[str] = field(default_factory=list)


@dataclass
class WeeklyPlan:
    locked: list[EventEvaluation]
    evicted: list[EventEvaluation]
    rejected: list[EventEvaluation]


def score_single_event(
    event: EventCandidate,
    history: AttendanceHistory | None = None,
    max_org_visits_90d: int = 2,
) -> EventEvaluation:
    """Scores an individual event using static rules + past attendance memory."""
    reasons: list[str] = []

    # --- STAGE 1: Hard Dealbreakers & Anti-Redundancy ---
    if event.has_hard_conflict:
        return EventEvaluation(event, "REJECTED", 0, "BLOCKED — Hard Conflict", ["Collides with non-negotiable commitment."])
    if event.over_budget:
        return EventEvaluation(event, "REJECTED", 0, "BLOCKED — Over Budget", ["Ticket/travel cost exceeds budget."])

    is_q4 = event.month in (10, 11, 12)
    is_not_finale = event.macro_window != MacroWindow.END_OF_YEAR_FINALE
    is_not_tier1_private = event.exclusivity != ExclusivityTier.TIER_1_HAND_PICKED_PRIVATE

    if is_q4 and event.is_happy_hour and is_not_finale and is_not_tier1_private:
        defer_msg = (
            "Q4 (Oct–Dec) routine happy hour: defer to the org's End-of-Year Finale."
            if event.org_has_year_end_event
            else "Q4 (Oct–Dec) unstructured happy hour lacks Tier 1 private density."
        )
        return EventEvaluation(event, "REJECTED", 0, "DEFERRED — Q4 Happy Hour Rule", [defer_msg])

    # Auto-infer familiar org if you've already attended them before
    recent_visits = history.recent_org_count(event.org_name, event.date_str, window_days=90) if history else 0
    effectively_familiar = event.is_familiar_org or recent_visits > 0

    if effectively_familiar and not event.is_different_from_usual:
        return EventEvaluation(
            event,
            "REJECTED",
            0,
            "SKIPPED — Redundant Wrapper Event",
            [f"Already attended {event.org_name} ({recent_visits}x in past 90d) and this format is nothing new."],
        )

    # --- STAGE 2: 0-100 Exclusivity-First Score ---
    score = event.exclusivity.value
    reasons.append(f"Exclusivity ({event.exclusivity.name}): +{event.exclusivity.value} pts")

    if event.new_or_high_leverage_nodes:
        score += 20
        reasons.append("New/high-leverage founders, VCs, or researchers: +20 pts")
    if event.concrete_output_leverage:
        score += 20
        reasons.append("Concrete output (Substack thesis, deal flow, or co-host lead): +20 pts")
    if event.format_and_timing_fit:
        score += 20
        reasons.append(f"Tight format & timing ({event.duration_hours}h in {event.season}): +20 pts")

    if event.macro_window != MacroWindow.REGULAR_WEEK and event.is_different_from_usual:
        score += 10
        reasons.append(f"Differentiated {event.macro_window.value} catalyst: +10 pts")

    # --- STAGE 2B: Past Attendance Saturation & Learned Org ROI ---
    if history:
        if recent_visits > max_org_visits_90d and is_not_tier1_private and is_not_finale:
            penalty = 20
            score -= penalty
            reasons.append(
                f"Org Saturation Warning: attended {event.org_name} {recent_visits}x in last 90 days (max {max_org_visits_90d}): -{penalty} pts"
            )
        elif recent_visits == 0:
            score += 5
            reasons.append(f"Fresh Org Discovery (0 visits to {event.org_name} in 90d): +5 pts")

        learned_delta, learned_note = history.learned_org_adjustment(event.org_name)
        if learned_delta != 0 and learned_note:
            score += learned_delta
            reasons.append(learned_note)

    if not event.commute_manageable and is_not_tier1_private:
        score -= 15
        reasons.append(f"High {event.season} commute friction: -15 pts")
    if event.duration_hours > 4.0 and event.exclusivity.value < 20:
        score -= 15
        reasons.append("4h+ duration without strict curation: -15 pts")

    score = max(0, min(100, score))

    # --- STAGE 3: Energy & Minimum Threshold ---
    if not event.excited_to_go and is_not_tier1_private:
        return EventEvaluation(event, "REJECTED", score, "REJECTED — Fails Energy Check", reasons + ["Fails 'happening tomorrow' test."])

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
) -> dict:
    """
    Head-to-head recommender between 2 specific events or organizations.
    Factors in score, exclusivity tier, past org saturation, and learned ROI.
    """
    eval_a = score_single_event(option_a, history=history)
    eval_b = score_single_event(option_b, history=history)

    # Rejections automatically lose to valid options
    if eval_a.status == "REJECTED" and eval_b.status != "REJECTED":
        winner, runner_up = eval_b, eval_a
        verdict = f"PICK '{eval_b.event.name}' — '{eval_a.event.name}' failed Stage 1–3 gates ({eval_a.band})."
    elif eval_b.status == "REJECTED" and eval_a.status != "REJECTED":
        winner, runner_up = eval_a, eval_b
        verdict = f"PICK '{eval_a.event.name}' — '{eval_b.event.name}' failed Stage 1–3 gates ({eval_b.band})."
    elif eval_a.status == "REJECTED" and eval_b.status == "REJECTED":
        winner, runner_up = eval_a, eval_b
        verdict = f"SKIP BOTH — Neither cleared the 55-pt bar ({eval_a.band} vs. {eval_b.band})."
    else:
        # Rank by score first, tie-break by ExclusivityTier
        ranked = sorted(
            [eval_a, eval_b],
            key=lambda x: (x.score, x.event.exclusivity.value),
            reverse=True,
        )
        winner, runner_up = ranked[0], ranked[1]
        margin = winner.score - runner_up.score
        verdict = (
            f"PICK '{winner.event.name}' ({winner.score}/100) over '{runner_up.event.name}' ({runner_up.score}/100) "
            f"[+{margin} pt edge]."
        )

    return {
        "verdict": verdict,
        "winner": winner,
        "runner_up": runner_up,
    }


def optimize_week(
    events: list[EventCandidate],
    max_events: int = 2,
    allow_back_to_back_evenings: bool = False,
    history: AttendanceHistory | None = None,
) -> WeeklyPlan:
    """Batch-evaluates a week's candidate invites using v6.1 rules + past attendance history."""
    qualifying: list[EventEvaluation] = []
    evicted: list[EventEvaluation] = []
    rejected: list[EventEvaluation] = []

    for ev in events:
        res = score_single_event(ev, history=history)
        if res.status == "REJECTED":
            rejected.append(res)
        else:
            qualifying.append(res)

    qualifying.sort(key=lambda r: (r.score, r.event.exclusivity.value), reverse=True)

    # Step 1: Resolve Same-Date + Time-Slot Collisions
    slot_winners: dict[tuple[str, TimeSlot], EventEvaluation] = {}
    collision_free: list[EventEvaluation] = []

    for item in qualifying:
        slot_key = (item.event.date_str, item.event.time_slot)
        if slot_key in slot_winners:
            winner = slot_winners[slot_key]
            item.status = "EVICTED_COLLISION"
            item.reasons.append(
                f"Lost {item.event.date_str} ({item.event.time_slot}) collision to '{winner.event.name}' ({winner.score}/100)."
            )
            evicted.append(item)
        else:
            slot_winners[slot_key] = item
            collision_free.append(item)

    # Step 2: Enforce Weekly Cap & Consecutive-Night Recovery
    locked: list[EventEvaluation] = []
    booked_evening_days: set[int] = set()

    for item in collision_free:
        if len(locked) >= max_events:
            cutoff_score = locked[-1].score
            item.status = "EVICTED_WEEKLY_CAP"
            item.reasons.append(
                f"Weekly cap ({max_events} events) reached; scored {item.score}/100 vs. cutoff {cutoff_score}/100."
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
            item.reasons.append(
                "Skipped to avoid back-to-back evening burnout (not a Tier 1 private invite)."
            )
            evicted.append(item)
            continue

        locked.append(item)
        if item.event.time_slot == "evening":
            booked_evening_days.add(item.event.day_index)

    locked.sort(key=lambda r: (r.event.day_index, r.event.start_hour_24))
    return WeeklyPlan(locked=locked, evicted=evicted, rejected=rejected)


# --- Sample Run: Past Attendance Memory + Head-to-Head Duel + Weekly Optimization ---
if __name__ == "__main__":
    # 1. Build/Load Past Attendance Log (with 1-5 post-event ROI ratings)
    history = AttendanceHistory(
        records=[
            PastAttendanceRecord("AI Build Club Oct Salon", "AI Build Club", "2026-10-14", "TIER_2_UNLISTED_MEMBER_DROP", actual_value_rating=5),
            PastAttendanceRecord("AI Build Club Nov Demo", "AI Build Club", "2026-11-04", "TIER_2_UNLISTED_MEMBER_DROP", actual_value_rating=5),
            PastAttendanceRecord("AI Build Club Nov Workshop", "AI Build Club", "2026-11-18", "TIER_2_UNLISTED_MEMBER_DROP", actual_value_rating=4),
            PastAttendanceRecord("Generic DC Tech Mixer 1", "DC Tech Social", "2026-10-20", "TIER_5_OPEN_PUBLIC", actual_value_rating=2),
            PastAttendanceRecord("Generic DC Tech Mixer 2", "DC Tech Social", "2026-11-12", "TIER_5_OPEN_PUBLIC", actual_value_rating=2),
        ]
    )

    print("=== PAST ATTENDANCE SUMMARY BY ORG ===")
    for org, stats in history.summary_by_org().items():
        print(f" - {org}: {stats['events_attended']} attended | Avg ROI: {stats['avg_roi_rating']}/5")

    # 2. Head-to-Head Duel: Over-attended familiar org vs. Fresh high-signal deep-tech salon
    option_1 = EventCandidate(
        name="AI Build Club: December Agents Night",
        org_name="AI Build Club",  # Already attended 3x in last 90 days!
        date_str="2026-12-09",
        day_index=2,
        time_slot="evening",
        month=12,
        season="winter",
        start_hour_24=18,
        duration_hours=2.5,
        exclusivity=ExclusivityTier.TIER_2_UNLISTED_MEMBER_DROP,
        is_familiar_org=True,
        is_different_from_usual=True,
        new_or_high_leverage_nodes=True,
        concrete_output_leverage=True,
        format_and_timing_fit=True,
    )

    option_2 = EventCandidate(
        name="US-Sweden Dual-Use & Deep Tech Forum",
        org_name="National IQ",    # Fresh org (0 visits in 90 days)
        date_str="2026-12-09",
        day_index=2,
        time_slot="evening",
        month=12,
        season="winter",
        start_hour_24=17,
        duration_hours=2.5,
        exclusivity=ExclusivityTier.TIER_3_APPROVAL_REQUIRED_CAP,
        new_or_high_leverage_nodes=True,
        concrete_output_leverage=True,
        format_and_timing_fit=True,
    )

    duel = compare_two(option_1, option_2, history=history)
    print("\n=== HEAD-TO-HEAD DUEL ===")
    print(" ", duel["verdict"])
    for r in duel["winner"].reasons:
        print("   +", r)
    for r in duel["runner_up"].reasons:
        print("   -", r)