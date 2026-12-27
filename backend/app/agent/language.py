from __future__ import annotations

import re
from typing import Any, Dict


TAMIL_DISH_ALIASES: Dict[str, str] = {
    "பனீர்": "paneer",
    "பன்னீர்": "paneer",
    "பிரியாணி": "biryani",
    "தோசை": "dosa",
    "இட்லி": "idli",
    "சாதம்": "rice",
    "பொங்கல்": "pongal",
    "வடை": "vada",
    "சிக்கன்": "chicken",
    "கோழி": "chicken",
    "மீன்": "fish",
    "முட்டை": "egg",
    "பருப்பு": "dal",
    "சப்பாத்தி": "roti",
    "ரொட்டி": "roti",
    "இனிப்பு": "jamun",
    "குலாப்": "gulab",
    "நூடுல்ஸ்": "noodles",
    "சாலட்": "salad",
    "தயிர்": "curd",
    "காரம்": "spicy",
    "மசாலா": "masala",
}

TANGLISH_MARKERS = re.compile(
    r"\b(saapadu|venum|pannu|pannunga|kudunga|evlo|romba|kaaram|kammi|illa|illai|kedaikkuma|"
    r"kaattu|thanni|verkadalai|paal|saivam|asaivam|nimisham|rupai|cart\s*la|order\s*pannu|"
    r"onnu|rendu|moonu|naalu|anju|sollunga|eppadi|nanri|vanakkam|irukka)\b"
)


def to_locale_code(lang: str) -> str:
    low = (lang or "en").lower()
    if low.startswith("ta"):
        return "ta-IN"
    if low.startswith("hi"):
        return "hi-IN"
    return "en-IN"


def extract_tamil_language_signal(text: str) -> bool:
    return bool(re.search(r"[\u0B80-\u0BFF]", text) or TANGLISH_MARKERS.search(text.lower()))


def clean_spoken_text(text: str, locale: str = "en-IN") -> str:
    cleaned = re.sub(r"[`*#_>\[\]]+", "", text)
    if locale == "ta-IN":
        cleaned = re.sub(r"₹\s*(\d+)", r"\1 ரூபாய்", cleaned)
    elif locale == "hi-IN":
        cleaned = re.sub(r"₹\s*(\d+)", r"\1 रुपये", cleaned)
    else:
        cleaned = re.sub(r"₹\s*(\d+)", r"\1 rupees", cleaned)
    cleaned = re.sub(r"\bw/", "with", cleaned)
    lines = [ln.strip(" -•\t") for ln in cleaned.splitlines() if ln.strip()]
    joined = ". ".join(lines)
    joined = re.sub(r"\.\s*\.", ".", joined)
    return re.sub(r"\s{2,}", " ", joined).strip()[:450]
