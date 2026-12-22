"""Questions first: the starter set, ranking, and the question each requirement answers.

Mirrors the skill's `questions.md`. A journey is instrumented so someone can answer
questions about it, and every requirement in a spec traces to one of them. The CLI
reads the ranked list from `journeys.yaml` (`questions:`), which `sentry-cex review`
writes from the person's answers. Nothing here invents a question the person did not
choose: when none were recorded the spec uses the starter set and says so.
"""
from __future__ import annotations

# id -> (question, what it needs, needs tags used by the signals policy)
STARTERS: dict[str, dict] = {
    "Q1": {"text": "How many runs completed, failed or were rejected, per day?",
           "needs": "Outcome on the terminal span; a runs counter if metrics are on",
           "tags": ["count"]},
    "Q2": {"text": "Why did they fail?",
           "needs": "Coded failure reason; errors for failed runs",
           "tags": []},
    "Q3": {"text": "Where do runs stop?",
           "needs": "A span per step, and the run ID across requests or pages",
           "tags": []},
    "Q4": {"text": "Which step is slow?",
           "needs": "Step spans (timing comes with them)",
           "tags": ["duration"]},
    "Q5": {"text": "Is it worse for some users? (plan, platform, region, method)",
           "needs": "A segment attribute with the dimension they name",
           "tags": []},
    "Q6": {"text": "What did failures cost?",
           "needs": "A numeric value attribute; a value distribution if metrics are on",
           "tags": ["value"]},
    "Q7": {"text": "How many never finish?",
           "needs": "The run ID on first and terminal steps; runs sampled together across traces",
           "tags": ["count"]},
    "Q8": {"text": "Did a release make it worse?",
           "needs": "The release set on every event",
           "tags": []},
}

# Which questions a failed rule's requirement answers. Rules not listed are the
# exceptions the skill names: the start and terminal spans, the outcome, and the
# safety rules need no question.
RULE_QUESTIONS: dict[str, list[str]] = {
    "CE-003": ["Q3", "Q4"],
    "CE-004": ["Q3", "Q7"],
    "CE-008": ["Q2"],
    "CE-009": ["Q6"],
    "CE-010": ["Q6"],
    "CE-011": ["Q5"],
    "CE-013": ["Q3", "Q4"],
}

# Rules that stay in the spec whatever was asked: J1, J2, J6 and its type check.
EXEMPT_RULES = {"CE-001", "CE-002", "CE-005", "CE-006", "CE-007", "CE-012", "CE-014", "-"}


def normalise(raw) -> list[dict]:
    """Turn `questions:` from journeys.yaml into [{id, text, needs, tags, dimension?}].

    Accepts starter ids ("Q1"), `{id: Q5, dimension: plan}`, and the person's own
    questions as plain strings or `{text: ...}` (numbered Q9 onward). Order is the
    ranking the person gave. Unknown ids are kept as custom questions, never dropped.
    """
    out: list[dict] = []
    custom = 9
    for item in raw or []:
        if isinstance(item, str):
            key = item.strip()
            if key.upper() in STARTERS:
                item = {"id": key.upper()}
            else:
                item = {"text": key}
        if not isinstance(item, dict):
            continue
        qid = str(item.get("id") or "").strip().upper()
        if qid in STARTERS:
            base = dict(STARTERS[qid])
            base["id"] = qid
            if item.get("text"):
                base["text"] = str(item["text"]).strip()
            if item.get("dimension"):
                base["dimension"] = str(item["dimension"]).strip()
            out.append(base)
            continue
        text = str(item.get("text") or "").strip()
        if not text:
            continue
        needs = item.get("needs")
        tags = item.get("tags") or []
        if isinstance(tags, str):
            tags = [t.strip() for t in tags.split(",") if t.strip()]
        out.append({"id": qid or f"Q{custom}", "text": text,
                    "needs": needs if isinstance(needs, str) else "",
                    "tags": [str(t) for t in tags]})
        if not qid:
            custom += 1
    # a custom id may collide with one already used; renumber the later one
    seen: set[str] = set()
    for q in out:
        while q["id"] in seen:
            q["id"] = f"Q{custom}"
            custom += 1
        seen.add(q["id"])
    return out


def for_journey(rj: dict) -> tuple[list[dict], bool]:
    """(questions, recorded). `recorded` is False when the starter set is assumed."""
    qs = normalise(rj.get("questions"))
    if qs:
        return qs, True
    roles = rj.get("roles") or {}
    ids = ["Q1", "Q2", "Q3", "Q4"]
    if roles.get("magnitude"):
        ids.append("Q6")
    if roles.get("actor_segment"):
        ids.append("Q5")
    return normalise(ids), False


def ids(questions: list[dict]) -> set[str]:
    return {q["id"] for q in questions}


def tags(questions: list[dict]) -> set[str]:
    return {t for q in questions for t in q.get("tags", [])}


def answered_by(rule: str, asked: set[str]) -> list[str]:
    """The asked questions a rule's requirement answers.

    A custom question (the person's own words) has no tags, so this cannot tell which rules
    serve it. It is credited with every rule that has a mapping rather than dropping a
    requirement the question may need: a wrong keep costs one extra line, a wrong drop
    costs the answer.
    """
    if rule not in RULE_QUESTIONS:
        return []
    base = [q for q in RULE_QUESTIONS[rule] if q in asked]
    custom = sorted(q for q in asked if q not in STARTERS)
    return base + custom


def label(qids: list[str]) -> str:
    return f"answers {', '.join(qids)}" if qids else ""
