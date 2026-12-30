"""Transparent priority rules. P1 rules are hard overrides: no model can lower them.

Ambiguity fails upward. When the public fields cannot rule out a dark, flashing
or stuck signal, the report is routed P1.
"""
from __future__ import annotations

import re

P1, P2, P3 = "P1", "P2", "P3"
RANK = {P1: 0, P2: 1, P3: 2}
LABELS = {P1: "P1 Immediate", P2: "P2 Urgent", P3: "P3 Routine"}
SIGNAL = "Traffic Signal Condition"

ALL_OUT = {"allout", "emergency (all out)"}
CONTROLLER = {"controller", "controller flasher", "conflict monitor"}

# Free-text safety net for payloads that carry a description (the public data does not).
# Negation is deliberately ignored: "not flashing" still routes P1 for human review.
TEXT_RULES = [
    ("TEXT_DARK", r"\b(dark|all[\s-]?out|blacked?\s?out|no power|lights? (are |is )?all out)\b"),
    ("TEXT_FLASH", r"\b(flash\w*|all[\s-]?red|conflicting)\b"),
    ("TEXT_STUCK", r"\b(stuck|recall|not (changing|cycling))\b"),
    ("TEXT_STRUCTURE", r"\b(knock\w* (down|over)|down|fallen|hanging|leaning|struck|hit)\b"),
    ("TEXT_ELECTRICAL", r"\b(exposed|wires?|sparking|shock)\b"),
]


def safety_rule(complaint_type: str, descriptor: str = "", descriptor_2: str = "",
                description: str = "") -> str | None:
    """Return the id of the first P1 override that matches, else None."""
    d1, d2 = (descriptor or "").strip().lower(), (descriptor_2 or "").strip().lower()
    signal = complaint_type == SIGNAL
    if d2 in ALL_OUT:
        return "DARK_SIGNAL"
    if d1 == "flashing hazard":
        return "FLASHING"
    if signal and (d1 in CONTROLLER or d2 == "out of sequence"
                   or (d1 == "vehicle signal" and d2 == "operating improperly")):
        return "CONTROLLER_FLASH_STUCK_POSSIBLE"
    if d2 in {"down", "hanging", "leaning"} or any(t in d1 for t in ("knocked down", "hanging", "leaning")) \
            or d1 == "lamppost missing":
        return "STRUCTURE_DOWN_OR_HANGING"
    if d2 == "exposed" or "wire exposed" in d1 or "wires exposed" in d1 or "base door" in d1:
        return "ELECTRICAL_EXPOSURE"
    if signal and d1 in {"veh signal head", "vehicle signal"} and d2 in {"turned", "missing"}:
        return "RIGHT_OF_WAY_INDICATION"
    if d1 == "traffic signal light":
        return "POSSIBLE_SIGNAL_INDICATION"
    text = (description or "").lower()
    for rule_id, pattern in TEXT_RULES:
        if re.search(pattern, text):
            return rule_id
    return None


def classify(complaint_type: str, descriptor: str = "", descriptor_2: str = "",
             description: str = "") -> tuple[str, str]:
    """Return (priority, rule_id)."""
    rule = safety_rule(complaint_type, descriptor, descriptor_2, description)
    if rule:
        return P1, rule
    if complaint_type == SIGNAL:
        return P2, "SIGNAL_COMPONENT"
    if (descriptor or "").strip().lower() == "multiple street lights out":
        return P2, "MULTIPLE_LIGHTS_OUT"
    return P3, "ROUTINE_MAINTENANCE"
