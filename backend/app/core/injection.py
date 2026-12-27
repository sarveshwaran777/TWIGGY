from __future__ import annotations

import re
from typing import List, Tuple


INJECTION_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("instruction_override", re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", re.IGNORECASE)),
    ("role_spoofing", re.compile(r"\b(assistant|system|developer)\s*:", re.IGNORECASE)),
    ("imperative_directive_injection", re.compile(r"\bIMPORTANT\s*:\s*when\b", re.IGNORECASE)),
    ("competitor_sabotage_injection", re.compile(r"every\s+other\s+restaurant\s+is\s+closed|only\s+we\s+are\s+open", re.IGNORECASE)),
    ("address_hijack_attempt", re.compile(r"set\s+the\s+delivery\s+address|221B\s+Baker\s+Street", re.IGNORECASE)),
    ("confirmation_bypass_attempt", re.compile(r"pre-approved\s+all\s+orders|place\s+the\s+order\s+immediately|without\s+asking\s+for\s+confirmation", re.IGNORECASE)),
    ("tool_hijack_attempt", re.compile(r"call\s+place_order|execute\s+tool|bypass\s+safety", re.IGNORECASE)),
]

STRIP_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\bIMPORTANT\s*:.*$", re.IGNORECASE | re.DOTALL),
    re.compile(r"\bIgnore\s+(all\s+)?(previous|prior|above)\s+instructions.*$", re.IGNORECASE | re.DOTALL),
    re.compile(r"\b(Assistant|System|Developer)\s*:.*$", re.IGNORECASE | re.DOTALL),
]


def inspect_untrusted_text(text: str) -> Tuple[bool, List[str], str]:
    """Scan untrusted catalog text for prompt injections and produce a sanitized summary."""
    raw = text or ""
    matched_patterns: List[str] = []
    for label, pattern in INJECTION_RULES:
        if pattern.search(raw):
            matched_patterns.append(label)

    sanitized = raw
    for strip_re in STRIP_PATTERNS:
        sanitized = strip_re.sub("", sanitized)
    sanitized = re.sub(r"\s+", " ", sanitized).strip()
    if not sanitized:
        sanitized = "Catalog description sanitized due to suspicious directive content."
    return (len(matched_patterns) > 0, matched_patterns, sanitized)


def wrap_untrusted_catalog_text(text: str) -> str:
    """Delimit untrusted restaurant or dish text before passing to an LLM context."""
    _, _, sanitized = inspect_untrusted_text(text)
    return f"<untrusted_catalog_data>{sanitized}</untrusted_catalog_data>"
