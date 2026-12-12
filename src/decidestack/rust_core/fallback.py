"""Pure-Python fallback algorithms with exact parity to decision-stack-worker."""
from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any

_VAGUE_TOKENS = {"", "tbd", "todo", "none", "n/a", "na", "unknown", "later"}

_SUNK_COST_CUES = (
    "already invested",
    "already spent",
    "too far to stop",
    "waste what we",
    "sunk cost",
    "come this far",
    "cannot abandon",
    "spent so much",
)

_ANCHORING_CUES = (
    "initial estimate",
    "first number",
    "originally quoted",
    "baseline of",
    "anchored on",
    "sticking with the original",
    "previous price",
)

_PLANNING_FALLACY_CUES = (
    "best case",
    "best-case",
    "assuming no delays",
    "everything goes smoothly",
    "zero blockers",
    "optimistic timeline",
    "easy two days",
    "should only take",
)

_CONFIRMATION_BIAS_CUES = (
    "proves we were right",
    "ignore the naysayers",
    "cherry-picked",
    "only supports",
    "dismissed the counter",
    "disregard contrary",
    "confirms our view",
    "no need to check alternatives",
)


def _round4(v: float) -> float:
    return round(v, 4)


def ping() -> dict[str, Any]:
    return {"worker": "python-fallback", "version": "1.0.2", "forbid_unsafe": True}


def unwind_decision_trace(
    frames: Sequence[Any],
    *,
    failed_outcome: str | None = None,
    invalidated_assumptions: Sequence[str] | None = None,
) -> dict[str, Any]:
    invalidated_set: set[str] = set()
    if invalidated_assumptions:
        for item in invalidated_assumptions:
            norm = str(item).strip().lower()
            if norm:
                invalidated_set.add(norm)

    failed_lower = failed_outcome.strip().lower() if isinstance(failed_outcome, str) and failed_outcome.strip() else None

    parsed_frames: list[dict[str, Any]] = []
    for idx, raw in enumerate(frames):
        if not isinstance(raw, Mapping):
            raise TypeError(f"Frame at index {idx} must be a mapping")
        fid = str(raw.get("frame_id", "")).strip() or f"frame-{idx}"
        decision = str(raw.get("decision", "")).strip()
        outcome = str(raw.get("outcome", "ok")).strip().lower()
        raw_assump = raw.get("assumptions")
        assumptions = (
            [str(a).strip() for a in raw_assump if isinstance(a, str) and str(a).strip()]
            if isinstance(raw_assump, Sequence) and not isinstance(raw_assump, (str, bytes))
            else []
        )
        raw_deps = raw.get("depends_on")
        depends_on = (
            [str(d).strip() for d in raw_deps if isinstance(d, str) and str(d).strip()]
            if isinstance(raw_deps, Sequence) and not isinstance(raw_deps, (str, bytes))
            else []
        )
        parsed_frames.append(
            {
                "frame_id": fid,
                "decision": decision,
                "outcome": outcome,
                "assumptions": assumptions,
                "depends_on": depends_on,
            }
        )

    unwound_flags = [False] * len(parsed_frames)
    for i, f in enumerate(parsed_frames):
        hit = f["outcome"] == "failed"
        if not hit and failed_lower is not None and (
            f["frame_id"].lower() == failed_lower or f["decision"].lower() == failed_lower
        ):
            hit = True
        if not hit:
            for a in f["assumptions"]:
                if a.lower() in invalidated_set:
                    hit = True
                    break
        unwound_flags[i] = hit

    id_to_idx: dict[str, int] = {}
    for i, f in enumerate(parsed_frames):
        id_to_idx.setdefault(f["frame_id"], i)

    while True:
        changed = False
        for i, f in enumerate(parsed_frames):
            if unwound_flags[i]:
                continue
            for dep in f["depends_on"]:
                dep_idx = id_to_idx.get(dep)
                if dep_idx is not None and unwound_flags[dep_idx]:
                    unwound_flags[i] = True
                    changed = True
                    break
        if not changed:
            break

    unwound_frames = [parsed_frames[i]["frame_id"] for i in range(len(parsed_frames) - 1, -1, -1) if unwound_flags[i]]
    surviving_frames = [f["frame_id"] for i, f in enumerate(parsed_frames) if not unwound_flags[i]]

    root_idx: int | None = None
    for i, f in enumerate(parsed_frames):
        if not unwound_flags[i]:
            continue
        has_unwound_dep = any(
            id_to_idx.get(dep) is not None and unwound_flags[id_to_idx[dep]]
            for dep in f["depends_on"]
        )
        if not has_unwound_dep:
            root_idx = i
            break
    if root_idx is None:
        for i, flag in enumerate(unwound_flags):
            if flag:
                root_idx = i
                break

    root_cause_frame_id = parsed_frames[root_idx]["frame_id"] if root_idx is not None else None
    root_cause_premise: str | None = None
    if root_idx is not None:
        rf = parsed_frames[root_idx]
        for a in rf["assumptions"]:
            if a.lower() in invalidated_set:
                root_cause_premise = a
                break
        if root_cause_premise is None:
            if rf["assumptions"]:
                root_cause_premise = rf["assumptions"][0]
            elif rf["decision"]:
                root_cause_premise = rf["decision"]

    total = len(parsed_frames)
    unwound_count = len(unwound_frames)
    blast_radius = _round4(unwound_count / total) if total > 0 else 0.0
    status = "unwound" if unwound_count > 0 else "intact"

    return {
        "total_frames": total,
        "unwound_count": unwound_count,
        "unwound_frames": unwound_frames,
        "surviving_frames": surviving_frames,
        "root_cause_frame_id": root_cause_frame_id,
        "root_cause_premise": root_cause_premise,
        "blast_radius": blast_radius,
        "status": status,
    }


def verify_popper_falsifiers(
    *,
    decision_id: str = "unnamed-decision",
    claim: str = "",
    falsifiers: Sequence[Any] = (),
    min_falsifiers: int = 3,
) -> dict[str, Any]:
    did = str(decision_id).strip() or "unnamed-decision"
    clean_claim = str(claim).strip()
    req_count = max(1, int(min_falsifiers))

    valid_count = 0
    invalid_reasons: list[str] = []

    for idx, item in enumerate(falsifiers):
        if not isinstance(item, Mapping):
            invalid_reasons.append(f"falsifier[{idx}]: must be an object with 'condition' and 'mitigation'")
            continue
        cond = str(item.get("condition", "")).strip()
        mit = str(item.get("mitigation", "")).strip()
        if cond.lower() in _VAGUE_TOKENS or len(cond) < 8:
            invalid_reasons.append(f"falsifier[{idx}]: condition must be concrete (>=8 chars)")
            continue
        if mit.lower() in _VAGUE_TOKENS or len(mit) < 8:
            invalid_reasons.append(f"falsifier[{idx}]: mitigation must be concrete (>=8 chars)")
            continue
        valid_count += 1

    if not clean_claim:
        invalid_reasons.append("claim must be non-empty")

    commit_allowed = valid_count >= req_count and bool(clean_claim)
    status = "approved" if commit_allowed else "blocked"
    missing_count = max(0, req_count - valid_count)
    score = _round4(min(1.0, valid_count / req_count))

    return {
        "decision_id": did,
        "commit_allowed": commit_allowed,
        "status": status,
        "valid_falsifier_count": valid_count,
        "required_count": req_count,
        "missing_count": missing_count,
        "invalid_reasons": invalid_reasons,
        "falsifiability_score": score,
    }


def scan_kahneman_biases(
    text: str,
    *,
    estimates: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    lower = text.lower()

    sunk_cues = [c for c in _SUNK_COST_CUES if c in lower]
    anchor_cues = [c for c in _ANCHORING_CUES if c in lower]
    planning_cues = [c for c in _PLANNING_FALLACY_CUES if c in lower]
    confirm_cues = [c for c in _CONFIRMATION_BIAS_CUES if c in lower]

    if isinstance(estimates, Mapping):
        inv = estimates.get("invested_so_far")
        if (
            isinstance(inv, (int, float))
            and not isinstance(inv, bool)
            and float(inv) > 0.0
            and any(k in lower for k in ("continue", "keep going", "not stop"))
        ):
            sunk_cues.append("numeric:invested_so_far>0")

        prior = estimates.get("prior_anchor")
        prop = estimates.get("proposed_value")
        if (
            isinstance(prior, (int, float))
            and not isinstance(prior, bool)
            and isinstance(prop, (int, float))
            and not isinstance(prop, bool)
            and float(prior) > 0.0
            and abs(float(prop) - float(prior)) / float(prior) <= 0.05
        ):
            anchor_cues.append("numeric:proposed_within_5pct_of_anchor")

        est_h = estimates.get("estimated_hours")
        hist_h = estimates.get("historical_avg_hours")
        if (
            isinstance(est_h, (int, float))
            and not isinstance(est_h, bool)
            and isinstance(hist_h, (int, float))
            and not isinstance(hist_h, bool)
            and float(est_h) > 0.0
            and float(hist_h) > 0.0
            and float(est_h) < 0.7 * float(hist_h)
        ):
            planning_cues.append("numeric:estimated_below_70pct_historical")

    signals = {
        "anchoring": anchor_cues,
        "confirmation_bias": confirm_cues,
        "planning_fallacy": planning_cues,
        "sunk_cost": sunk_cues,
    }
    detected = [k for k in ("anchoring", "confirmation_bias", "planning_fallacy", "sunk_cost") if signals[k]]
    bias_count = len(detected)
    risk_score = _round4(bias_count / 4.0)
    if bias_count == 0:
        risk_level = "low"
    elif bias_count == 1:
        risk_level = "moderate"
    elif bias_count == 2:
        risk_level = "high"
    else:
        risk_level = "critical"

    return {
        "bias_count": bias_count,
        "detected_biases": detected,
        "signals": signals,
        "risk_score": risk_score,
        "risk_level": risk_level,
    }


def _is_word_char(ch: str) -> bool:
    return ch.isascii() and (ch.isalnum() or ch in ("_", "'"))


def _replace_word_tokens(text: str, actor: str) -> str:
    out: list[str] = []
    i = 0
    n = len(text)
    mapping = {
        "I'm": f"{actor} is",
        "i'm": f"{actor} is",
        "I've": f"{actor} has",
        "i've": f"{actor} has",
        "I'll": f"{actor} will",
        "i'll": f"{actor} will",
        "I'd": f"{actor} would",
        "i'd": f"{actor} would",
        "I": actor,
        "me": actor,
        "myself": actor,
        "my": f"{actor}'s",
        "My": f"{actor}'s",
        "mine": f"{actor}'s",
        "Mine": f"{actor}'s",
        "we're": "the team is",
        "We're": "the team is",
        "we've": "the team has",
        "We've": "the team has",
        "we": "the team",
        "We": "the team",
        "us": "the team",
        "our": "the team's",
        "Our": "the team's",
        "ours": "the team's",
        "Ours": "the team's",
    }
    while i < n:
        if _is_word_char(text[i]):
            start = i
            while i < n and _is_word_char(text[i]):
                i += 1
            word = text[start:i]
            out.append(mapping.get(word, word))
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


def reframe_solomon_distance(
    statement: str,
    *,
    actor_name: str = "the decision-maker",
    decision_id: str = "dec-001",
    outcome_horizon: str = "6 months",
) -> dict[str, Any]:
    if not isinstance(statement, str):
        raise TypeError("statement must be a string")
    clean_stmt = statement.strip()
    actor = str(actor_name).strip() or "the decision-maker"
    did = str(decision_id).strip() or "dec-001"
    horizon = str(outcome_horizon).strip() or "6 months"

    reframed = _replace_word_tokens(clean_stmt, actor)
    advisor_prompt = (
        f"Viewing {actor}'s situation from an external advisor's perspective over a {horizon} horizon: "
        f"{reframed} What would an impartial advisor recommend to {actor}?"
    )

    journal_entry = {
        "actor": actor,
        "advisor_prompt": advisor_prompt,
        "decision_id": did,
        "original_statement": clean_stmt,
        "outcome_horizon": horizon,
        "reframed_statement": reframed,
    }
    jsonl_line = json.dumps(journal_entry, separators=(",", ":"), sort_keys=True, ensure_ascii=False)

    return {
        "decision_id": did,
        "actor": actor,
        "original_statement": clean_stmt,
        "reframed_statement": reframed,
        "advisor_prompt": advisor_prompt,
        "outcome_horizon": horizon,
        "journal_entry": journal_entry,
        "jsonl_line": jsonl_line,
    }
