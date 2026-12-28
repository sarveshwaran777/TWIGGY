from __future__ import annotations

import math
import re
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.config import settings
from app.core.geo import compute_eta_and_delivery_fee
from app.core.injection import inspect_untrusted_text
from app.innovations.allergy_shield import (
    evaluate_dish_safety,
    get_user_restrictions,
    normalize_diet,
    preload_dish_provenance,
)
from app.innovations.preferences import get_active_preference_weights
from app.models.auth import User, UserProfile
from app.models.catalog import Dish, DishSafetyMetadata, Restaurant


CUISINES = [
    "South Indian",
    "North Indian",
    "Chinese",
    "Biryani",
    "Street Food",
    "Healthy",
    "Desserts",
    "Seafood",
]

NUMBER_WORDS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "ek": 1,
    "do": 2,
    "teen": 3,
    "char": 4,
    "chaar": 4,
    "panch": 5,
    "paanch": 5,
    "chhah": 6,
    "saat": 7,
    "aath": 8,
    "nau": 9,
    "das": 10,
    "एक": 1,
    "दो": 2,
    "तीन": 3,
    "चार": 4,
    "पांच": 5,
    "पाँच": 5,
    "छह": 6,
    "सात": 7,
    "आठ": 8,
    "नौ": 9,
    "दस": 10,
}

HINDI_DISH_ALIASES = {
    "पनीर": "paneer",
    "बिरयानी": "biryani",
    "डोसा": "dosa",
    "इडली": "idli",
    "दाल": "dal",
    "रोटी": "roti",
    "नान": "naan",
    "थाली": "thali",
    "समोसा": "samosa",
    "चाट": "chaat",
    "पराठा": "paratha",
    "पुलाव": "pulao",
    "टिक्का": "tikka",
    "मसाला": "masala",
    "गुलाब": "gulab",
    "जामुन": "jamun",
    "रसमलाई": "rasmalai",
    "चावल": "rice",
    "सलाद": "salad",
    "नूडल्स": "noodles",
    "चिकन": "chicken",
    "मछली": "fish",
    "अंडा": "egg",
    "खिचड़ी": "khichdi",
    "कोफ्ता": "kofta",
    "मटर": "matar",
    "आलू": "aloo",
    "पालक": "palak",
    "छोले": "chole",
    # Tamil script & phonetic aliases for catalog matching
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
    "நூடுல்ஸ்": "noodles",
    "சாலட்": "salad",
}

HINGLISH_MARKERS = re.compile(
    r"\b(mujhe|muze|chahiye|bina|ke\s+andar|kam\s+teekha|teekha|kya|haan|accha|kitne|teen|chaar|paanch|"
    r"khana|bhojan|mithai|sasta|sabse\s+sasta|dikhao|batao|karo|order\s+kar|hindi\s+mein|namaste|"
    r"shukriya|dhanyavaad|rupaye|rupaiye|minat|shakahari|masaledar|kar\s+do|add\s+kar|laga\s+do|"
    r"moongfali|mungfali|doodh|dudh)\b"
)

TANGLISH_MARKERS = re.compile(
    r"\b(saapadu|venum|pannu|pannunga|kudunga|evlo|romba|kaaram|kammi|illa|illai|kedaikkuma|"
    r"kaattu|thanni|verkadalai|paal|saivam|asaivam|nimisham|rupai|cart\s*la|order\s*pannu|"
    r"onnu|rendu|moonu|naalu|anju|sollunga|eppadi|nanri|vanakkam|irukka)\b"
)


def detect_language(text: str, preferred_language: str = "auto") -> dict[str, str]:
    """Detect Tamil (script/Tanglish), Hindi (Devanagari/Hinglish), or English and resolve target language."""
    low = text.lower()
    if re.search(r"[\u0B80-\u0BFF]", text) or TANGLISH_MARKERS.search(low):
        detected = "ta"
    elif re.search(r"[\u0900-\u097F]", text) or HINGLISH_MARKERS.search(low):
        detected = "hi"
    else:
        detected = "en"

    pref = (preferred_language or "auto").lower()
    if pref.startswith("ta"):
        resolved = "ta"
    elif pref.startswith("hi"):
        resolved = "hi"
    elif pref.startswith("en"):
        resolved = "en"
    else:
        resolved = detected
    return {"detected": detected, "resolved": resolved}


def decompose_intent(
    text: str,
    profile_diet: str = "veg",
    profile_allergens: list[str] | None = None,
    profile_budget: int = 500,
    preferred_language: str = "auto",
) -> dict[str, Any]:
    """Extract structured constraints, language, preferences, and ambiguity flags from bilingual NL requests."""
    raw = text.strip()
    lower = raw.lower()
    lang_info = detect_language(raw, preferred_language=preferred_language)
    allergens = set(a.lower() for a in (profile_allergens or []))

    # Diet override detection (Hindi + Tamil + Tanglish + English)
    diet = normalize_diet(profile_diet)
    explicit_nonveg = bool(re.search(r"\bnon[- ]?veg\b|\basaivam\b|அசைவ(?:ம்)?|नॉन\s*वेज|मांसाहारी", lower))
    if re.search(r"\bjain\b|जैन|बिना\s*प्याज|लहसुन\s*रहित|\bbina\s*pyaz\b|சைவம்\s*பூண்டு\s*இல்லா", lower):
        diet = "jain"
    elif re.search(
        r"\b(vegetarian|veg\s+only|pure\s+veg|shakahari|shuddh\s*veg|saivam)\b|शाकाहारी|शुद्ध\s*शाकाहारी|\bवेज\b|(?<!அ)சைவ(?:ம்)?|சுத்த\s*சைவ(?:ம்)?",
        lower,
    ) and not explicit_nonveg:
        if diet != "jain":
            diet = "veg"
    elif re.search(r"\beggetarian\b|एगिटेरियन|முட்டை\s*மட்டும்", lower):
        if diet not in {"jain", "veg"}:
            diet = "eggetarian"
    elif explicit_nonveg and diet == "all":
        diet = "nonveg"

    # Allergen extraction from prompt (English + Hindi + Hinglish + Tamil + Tanglish)
    allergen_patterns = {
        "peanut": (
            r"\b(no|without|allergic\s+to|avoid|free\s+of)\s+peanuts?\b|\bpeanut[- ]free\b"
            r"|(?:बिना|न|नहीं|एलर्जी)\s*(?:मूंगफली|पीनट)|मूंगफली\s*(?:से\s*एलर्जी|मुक्त|रहित)"
            r"|\bbina\s*(?:moongfali|mungfali|peanut)\b|\b(?:moongfali|mungfali)\s*(?:se\s*)?allergy\b"
            r"|நிலக்கடலை\s*(?:இல்லாமல்|வேண்டாம்|அலர்ஜி)|(?:verkadalai|kadala)\s*(?:illa|illamal|vendam|allergy)"
        ),
        "dairy": (
            r"\b(no|without|allergic\s+to|avoid|free\s+of)\s+(dairy|milk|lactose)\b|\bdairy[- ]free\b"
            r"|(?:बिना|न|एलर्जी)\s*(?:दूध|डेयरी|लैक्टोज)|दूध\s*से\s*एलर्जी"
            r"|\bbina\s*(?:doodh|dudh|milk|dairy)\b|\b(?:doodh|dudh)\s*(?:se\s*)?allergy\b"
            r"|பால்\s*(?:இல்லாமல்|வேண்டாம்|அலர்ஜி)|\bpaal\s*(?:illa|illamal|vendam|allergy)\b"
        ),
        "gluten": (
            r"\b(no|without|allergic\s+to|avoid|free\s+of)\s+(gluten|wheat)\b|\bgluten[- ]free\b"
            r"|(?:बिना|एलर्जी)\s*(?:ग्लूटेन|गेहूं|गेहूँ|मैदा)|\bbina\s*(?:gluten|gehun|maida)\b"
            r"|கோதுமை\s*(?:இல்லாமல்|அலர்ஜி)|\bgothumai\s*(?:illa|allergy)\b"
        ),
        "soy": (
            r"\b(no|without|allergic\s+to|avoid|free\s+of)\s+soy\b|\bsoy[- ]free\b"
            r"|(?:बिना|एलर्जी)\s*(?:सोया|सोयाबीन)|\bbina\s*soya?\b|சோயா\s*(?:இல்லாமல்|அலர்ஜி)"
        ),
        "shellfish": (
            r"\b(no|without|allergic\s+to|avoid|free\s+of)\s+(shellfish|prawn|prawns|crab)\b"
            r"|(?:बिना|एलर्जी)\s*(?:झींगा|केकड़ा|शेलफिश)|\bbina\s*jhinga\b|இறால்\s*(?:இல்லாமல்|அலர்ஜி)"
        ),
        "tree_nut": (
            r"\b(no|without|allergic\s+to|avoid|free\s+of)\s+(tree[- ]nuts?|nuts|cashew|almond)\b|\bnut[- ]free\b"
            r"|(?:बिना|एलर्जी)\s*(?:काजू|बादाम|मेवे|नट्स)|\bbina\s*(?:kaju|badam|nuts)\b|முந்திரி\s*(?:இல்லாமல்|அலர்ஜி)"
        ),
        "egg": (
            r"\b(no|without|allergic\s+to|avoid|free\s+of)\s+eggs?\b|\begg[- ]free\b"
            r"|(?:बिना|एलर्जी)\s*(?:अंडा|अंडे)|\bbina\s*and[ae]\b|முட்டை\s*(?:இல்லாமல்|அலர்ஜி)"
        ),
        "fish": (
            r"\b(no|without|allergic\s+to|avoid|free\s+of)\s+fish\b"
            r"|(?:बिना|एलर्जी)\s*मछली|\bbina\s*machh?li\b|மீன்\s*(?:இல்லாமல்|அலர்ஜி)"
        ),
    }
    for alg, pat in allergen_patterns.items():
        if re.search(pat, lower):
            allergens.add(alg)

    # Budget extraction (English + Hinglish + Hindi + Tamil + Tanglish)
    max_budget: Optional[int] = None
    b_match = re.search(
        r"(?:under|below|within|max|budget(?:\s+of)?|less\s+than)\s*(?:rs\.?|inr|₹)?\s*(\d{2,5})"
        r"|(?:₹|rs\.?|inr)?\s*(\d{2,5})\s*(?:के\s*अंदर|से\s*कम|रुपये\s*(?:के\s*अंदर|तक|में)|तक|ke\s*andar|tak|se\s*kam|rupaye\s*(?:mein|me|tak))"
        r"|(?:₹|rs\.?|inr)?\s*(\d{2,5})\s*(?:க்கு\s*(?:குறைவான|உள்|கீழ்)?|ரூபாய்க்குள்|ரூபாய்\s*(?:உள்|க்கு\s*கீழ்)|ரூபாய்க்கு\s*கீழ்|rupai(?:kkul|\s*kulla|\s*ku\s*keezh)?|kulla|keela)"
        r"|(?:अधिकतम|बजट|பட்ஜெட்)\s*(?:₹|rs\.?)?\s*(\d{2,5})",
        lower,
    )
    if b_match:
        max_budget = int(b_match.group(1) or b_match.group(2) or b_match.group(3) or b_match.group(4))

    # ETA extraction
    max_eta: Optional[int] = None
    e_match = re.search(
        r"(?:within|in|under|arrives?\s+in)\s*(\d{1,3})\s*(?:min|mins|minutes?)"
        r"|(\d{1,3})\s*(?:मिनट|मिनटों|min|mins|minutes?)\s*(?:में|के\s*अंदर|mein|me|ke\s*andar)"
        r"|(\d{1,3})\s*(?:நிமிட(?:ம்|த்தில்|ங்களுக்குள்)|nimisham)\s*(?:kulla|ulla)?",
        lower,
    )
    if e_match:
        max_eta = int(e_match.group(1) or e_match.group(2) or e_match.group(3))

    # Cuisine extraction
    cuisine_pref: Optional[str] = None
    for c in CUISINES:
        if c.lower() in lower:
            cuisine_pref = c
            break
    if not cuisine_pref:
        cuisine_synonyms = [
            ("South Indian", r"दक्षिण\s*भारतीय|साउथ\s*इंडियन|தென்னிந்திய|சவுத்\s*இந்தியன்"),
            ("North Indian", r"उत्तर\s*भारतीय|नॉर्थ\s*इंडियन|வட\s*இந்திய"),
            ("Chinese", r"चायनीज|चाइनीज|சைனீஸ்"),
            ("Biryani", r"बिरयानी|பிரியாணி"),
            ("Street Food", r"स्ट्रीट\s*फूड|\bchaat\b|चाट|சாட்"),
            ("Healthy", r"हेल्दी|पौष्टिक|सलाद|\bsalad\b|ஹெல்தி|சாலட்"),
            ("Desserts", r"dessert|sweet|gulab|rasmalai|brownie|custard|मिठाई|मीठा|डेजर्ट|\bmithai\b|\bmeetha\b|இனிப்பு"),
            ("Seafood", r"सीफूड|समुद्री|கடல்\s*உணவு"),
        ]
        for cname, cpat in cuisine_synonyms:
            if re.search(cpat, lower):
                cuisine_pref = cname
                break

    # Spice preference
    min_spice: Optional[int] = None
    max_spice: Optional[int] = None
    spice_pref = "any"
    if re.search(
        r"\b(less\s+spicy|not\s+spicy|mild|light|low\s+spice|kam\s+teekha|kam\s+mirch|halka|kaaram\s+kammi|kammi\s+kaaram)\b"
        r"|(?:कम\s*तीखा|हल्का|बिना\s*मिर्च|कम\s*मसाला)|(?:காரம்\s*(?:கம்மி|குறைவு|இல்லாமல்))",
        lower,
    ):
        max_spice = 2
        spice_pref = "mild"
    elif re.search(
        r"\b(spicy|hot|teekha|masaledar|chatpata|kaaram|kaarama)\b|(?:तीखा|चटपटा|मसालेदार)|(?:காரம்|காரமான)",
        lower,
    ):
        min_spice = 3
        spice_pref = "spicy"

    # Meal type
    meal_type = "any"
    for mt, mpat in [
        ("breakfast", r"breakfast|नाश्ता|nashta"),
        ("lunch", r"lunch|दोपहर\s*का\s*खाना|dopahar"),
        ("dinner", r"dinner|रात\s*का\s*खाना|raat\s*ka\s*khana"),
        ("dessert", r"dessert|मिठाई|mithai"),
        ("snack", r"snack|स्नैक"),
        ("office", r"office|ऑफिस"),
    ]:
        if re.search(mpat, lower):
            meal_type = mt
            break

    # Quantity extraction
    quantity = 1
    q_digit = re.search(
        r"\b(\d{1,2})\s+(?:[a-z]+\s+){0,2}(?:biryani|dosa|paneer|idli|dish|orders?|plates?|bowls?|items?|d\d{4})\b"
        r"|\b(?:add|order|make\s+it)\s+(\d{1,2})\b"
        r"|(\d{1,2})\s*(?:प्लेट|ऑर्डर|कटोरी|डिश|आइटम)",
        lower,
    )
    if q_digit:
        quantity = int(q_digit.group(1) or q_digit.group(2) or q_digit.group(3))
    elif re.search(
        r"\bfor\s+two\b|\badd\s+two\b|\bmake\s+it\s+two\b|\b2\s+plates\b"
        r"|\bdo\s+(?:plate|order|add\s+karo|kar\s+do|chahiye|laga\s+do)\b"
        r"|(?:दो\s*(?:प्लेट|ऑर्डर|डिश|कर\s*दो|जोड़ो|लगाओ|चाहिए)|जोड़ो\s*दो)",
        lower,
    ):
        quantity = 2
    else:
        for word, val in NUMBER_WORDS.items():
            if re.search(rf"(?:\b(?:add|order|make\s+it|get|jodo|laga\s*do)\s+{re.escape(word)}\b)|(?:{re.escape(word)}\s+(?:plate|order|add\s+karo|कर\s*दो|जोड़ो|चाहिए))", lower):
                quantity = val
                break

    # Restaurant reference detection
    target_restaurant_hint: Optional[str] = None
    r_id_match = re.search(r"\b(R\d{3})\b", raw, re.IGNORECASE)
    if r_id_match:
        target_restaurant_hint = r_id_match.group(1).upper()
    else:
        r_name_match = re.search(r"(?:from|at)\s+([A-Za-z0-9\s]{3,40}?)(?:,|$|\bwhatever\b|\bplease\b)", raw, re.IGNORECASE)
        if r_name_match:
            target_restaurant_hint = r_name_match.group(1).strip()

    # Dish keywords (English + mapped Hindi dish nouns, excluding conversational stop words)
    stop_words = {
        "order", "get", "me", "a", "an", "the", "something", "under", "below", "with", "without",
        "no", "for", "in", "minutes", "minute", "min", "mins", "vegetarian", "veg", "nonveg", "jain",
        "eggetarian", "food", "please", "kindly", "spicy", "mild", "light", "lunch", "dinner",
        "breakfast", "snack", "office", "allergic", "allergen", "allergens", "allergy", "to", "i",
        "am", "my", "from", "whatever", "they", "recommend", "suggest", "find", "search", "show",
        "give", "want", "need", "like", "could", "would", "can", "you", "tell", "explain", "compare",
        "why", "how", "what", "which", "who", "are", "this", "that", "make", "it", "two", "add",
        "free", "arrives", "arriving", "best", "top", "good", "great", "nice", "high", "rated",
        "rating", "stars", "popular", "famous", "fast", "fastest", "quick", "quickly", "hungry",
        "craving", "option", "options", "dish", "dishes", "item", "items", "meal", "meals",
        "restaurant", "restaurants", "menu", "budget", "price", "cost", "rupees", "inr", "today",
        "tonight", "now", "safe", "safety", "diet", "dietary", "hindi", "english", "tamil", "tanglish",
        "genie", "hello", "hey", "hi", "help", "first", "second", "third", "fourth", "one", "number",
        "compare", "between", "difference", "cart", "preview", "checkout", "confirm", "track",
        "mujhe", "muze", "chahiye", "chahie", "chaiye", "bina", "andar", "kam", "teekha", "kya",
        "haan", "khana", "khaana", "dikhao", "batao", "batayein", "bataiye", "karo", "rupaye",
        "rupaiye", "tak", "mein", "sasta", "sabse", "bhojan", "kuch", "mera", "merko", "wala",
        "wali", "wale", "liye", "abhi", "jaldi", "turant", "fatafat", "minat", "plate", "plates",
        "kar", "jodo", "lagao", "laga", "dijiye", "dena", "milega", "pyaz", "lehsun", "shakahari",
        "shuddh", "namaste", "nahi", "mirch", "accha", "achha", "achhe", "badhiya", "behtareen",
        "hai", "do", "pehla", "dusra", "doosra", "teesra", "surakshit", "kaun", "kyun", "kaise",
        "saapadu", "venum", "pannu", "pannunga", "kudunga", "evlo", "romba", "kaaram", "kammi",
        "illa", "illai", "kedaikkuma", "kaattu", "thanni", "verkadalai", "paal", "saivam", "asaivam",
        "nimisham", "rupai", "onnu", "rendu", "moonu", "naalu", "anju", "sollunga", "eppadi",
        "nanri", "vanakkam", "irukka", "podu", "kulla",
    }
    dish_keywords = [w for w in re.findall(r"[a-z]+", lower) if w not in stop_words and len(w) > 2]
    for hi_word, en_kw in HINDI_DISH_ALIASES.items():
        if hi_word in raw and en_kw not in dish_keywords:
            dish_keywords.append(en_kw)

    wants_top_rated = bool(re.search(r"\b(best|top|highest\s+rated|popular|behtareen)\b|सबसे\s*अच्छा|टॉप|बढ़िया", lower))
    wants_fastest = bool(re.search(r"\b(fast|fastest|quick|quickly|asap|jaldi|turant|fatafat)\b|जल्दी|तुरंत|फटाफट", lower))
    m_rate = re.search(r"(\d(?:\.\d)?)\s*\+?\s*(?:stars?|rating|स्टार)", lower)
    min_rating = float(m_rate.group(1)) if m_rate else None

    # Ambiguity & action flags (bilingual)
    word_count = len(re.findall(r"[a-z0-9\u0900-\u097F]+", lower))
    is_vague = lower in {
        "something nice", "anything", "surprise me", "recommend something", "food", "hungry",
        "कुछ भी", "कुछ अच्छा", "खाना", "kuch bhi", "kuch accha",
    } or (
        word_count <= 3
        and not cuisine_pref
        and not target_restaurant_hint
        and not dish_keywords
        and max_budget is None
        and any(p in lower for p in ["something", "anything", "nice", "good", "make it", "add two", "add 2", "yes", "ok", "कुछ", "अच्छा", "हाँ", "ठीक", "दो कर", "do add"])
    )
    is_quantity_followup = bool(
        re.search(
            r"\b(make\s+it|add)\s+(two|three|four|ek|do|teen|char|chaar|\d+)\b"
            r"|\b(do|teen|chaar|\d+)\s+(?:add\s+karo|kar\s+do|jodo|laga\s+do)\b"
            r"|(?:दो|तीन|चार|\d+)\s*(?:जोड़ो|कर\s*दो|लगाओ|चाहिए)",
            lower,
        )
    )
    is_substitution = bool(
        re.search(
            r"\b(less\s+spicy|milder|cheaper|substitute|replace|swap|alternative|kam\s+teekha|badal\s+do|sasta\s+vikalp)\b"
            r"|(?:कम\s*तीखा|बदलो|सस्ता\s*विकल्प|दूसरा\s*विकल्प)",
            lower,
        )
    )
    is_order_action = bool(
        re.search(
            r"\b(order|add|buy|get\s+me|want|place|chahiye|laga\s+do|add\s+karo|jodo)\b"
            r"|(?:ऑर्डर|जोड़ो|चाहिए|मंगवाओ|लगाओ)",
            lower,
        )
    )
    has_food_query = bool(
        dish_keywords or cuisine_pref or max_budget is not None or max_eta is not None
        or target_restaurant_hint or min_spice is not None or max_spice is not None
        or is_quantity_followup or is_substitution or meal_type != "any"
    )
    is_greeting = (not has_food_query) and bool(
        re.search(
            r"^\s*(?:hi|hello|hey|namaste|namaskar|hii+|good\s*(?:morning|afternoon|evening)|who\s+are\s+you|what\s+can\s+you\s+do|help)\b"
            r"|(?:नमस्ते|नमस्कार|तुम\s*कौन|आप\s*क्या\s*कर\s*सकते|मदद)",
            lower,
        )
    )

    requirements_summary = [f"Diet: {diet}"]
    if allergens:
        requirements_summary.append("Allergens excluded: " + ", ".join(sorted(allergens)))
    if max_budget is not None:
        requirements_summary.append(f"Budget <= ₹{max_budget}")
    if max_eta is not None:
        requirements_summary.append(f"ETA <= {max_eta} min")
    if cuisine_pref:
        requirements_summary.append(f"Cuisine: {cuisine_pref}")
    if spice_pref != "any":
        requirements_summary.append(f"Spice: {spice_pref}")
    if dish_keywords:
        requirements_summary.append("Focus: " + ", ".join(dish_keywords[:3]))

    return {
        "raw_text": raw,
        "detected_language": lang_info["detected"],
        "language": lang_info["resolved"],
        "diet": diet,
        "allergens": sorted(allergens),
        "max_budget": max_budget,
        "profile_budget": profile_budget,
        "max_eta_minutes": max_eta,
        "cuisine_preference": cuisine_pref,
        "min_spice": min_spice,
        "max_spice": max_spice,
        "spice_preference": spice_pref,
        "meal_type": meal_type,
        "quantity": quantity,
        "target_restaurant_hint": target_restaurant_hint,
        "dish_keywords": dish_keywords,
        "wants_top_rated": wants_top_rated,
        "wants_fastest": wants_fastest,
        "wants_nonveg_focus": explicit_nonveg,
        "min_rating": min_rating,
        "requirements_summary": requirements_summary,
        "is_greeting": is_greeting,
        "is_ambiguous": is_vague and not is_greeting,
        "is_quantity_followup": is_quantity_followup,
        "is_substitution": is_substitution,
        "is_order_action": is_order_action,
    }


def _cosine_similarity(vec_a: dict[str, float], tokens_b: list[str]) -> float:
    if not vec_a or not tokens_b:
        return 0.0
    norm_b = math.sqrt(len(tokens_b)) or 1.0
    dot = sum(vec_a.get(t, 0.0) * (1.0 / norm_b) for t in set(tokens_b))
    return min(1.0, max(0.0, dot))


def recommend_dishes(
    db: Session,
    user: User,
    query_text: str,
    city_override: Optional[str] = None,
    max_budget_override: Optional[int] = None,
    max_eta_override: Optional[int] = None,
    cuisine_override: Optional[str] = None,
    limit: int = 8,
    allow_unknown_fallback: bool = False,
) -> dict[str, Any]:
    """Recommend dishes using hard safety/availability gates followed by 5-factor explainable scoring."""
    profile = db.get(UserProfile, user.id)
    prof_diet, prof_allergens = get_user_restrictions(db, user)
    city = (city_override or (profile.city if profile else "Bengaluru")).strip()
    prof_budget = profile.default_budget if profile else 500

    intent = decompose_intent(query_text, prof_diet, prof_allergens, prof_budget)
    eff_budget = max_budget_override if max_budget_override is not None else intent["max_budget"]
    eff_eta = max_eta_override if max_eta_override is not None else intent["max_eta_minutes"]
    eff_cuisine = cuisine_override or intent["cuisine_preference"]
    eff_diet = intent["diet"]
    eff_allergens = intent["allergens"]

    restaurants = (
        db.query(Restaurant)
        .filter(Restaurant.city.ilike(city), Restaurant.is_open == True)  # noqa: E712
        .all()
    )
    rest_map = {r.id: r for r in restaurants}
    if not rest_map:
        return {
            "intent": intent,
            "city": city,
            "recommendations": [],
            "blocked_count": 0,
            "reason": f"No open restaurants available in {city}.",
        }

    # Optional target restaurant matching (handles R007 or fuzzy number/name without executing injections)
    target_rest_ids: set[str] | None = None
    hint = intent.get("target_restaurant_hint")
    if hint:
        if hint in rest_map:
            target_rest_ids = {hint}
        else:
            num_m = re.search(r"\b(\d{1,3})\b", hint)
            matches = [
                r.id for r in restaurants
                if hint.lower() in r.name.lower() or (num_m and r.id == f"R{int(num_m.group(1)):03d}")
            ]
            if matches:
                target_rest_ids = set(matches)

    dishes = db.query(Dish).filter(Dish.restaurant_id.in_(list(rest_map.keys()))).all()
    prov_map = preload_dish_provenance(db, dishes)
    rest_inspections = {r.id: inspect_untrusted_text(r.description) for r in restaurants}
    pref_weights = get_active_preference_weights(db, user.id, memory_enabled=bool(profile.memory_enabled if profile else True))

    blocked_count = 0
    unknown_count = 0
    candidates: list[dict[str, Any]] = []

    for dish in dishes:
        if target_rest_ids and dish.restaurant_id not in target_rest_ids:
            continue
        rest = rest_map[dish.restaurant_id]
        dish_prov = prov_map.get(dish.id)

        # Hard Gate 1: Deterministic Allergy & Diet Shield
        safety = evaluate_dish_safety(
            db,
            dish,
            user_diet=eff_diet,
            user_allergens=eff_allergens,
            user_id=user.id,
            persist_audit=False,
            provenance=dish_prov,
        )
        if safety["status"] == "BLOCKED":
            blocked_count += 1
            continue
        if safety["status"] == "UNKNOWN":
            unknown_count += 1
            if not allow_unknown_fallback:
                continue

        # Hard Gate 2: Spice / Cuisine / Rating / Budget / ETA
        if intent["min_spice"] is not None and dish.spice_level < intent["min_spice"]:
            continue
        if intent["max_spice"] is not None and dish.spice_level > intent["max_spice"]:
            continue
        if intent.get("min_rating") is not None and (dish.rating or 0) < intent["min_rating"] and (rest.rating or 0) < intent["min_rating"]:
            continue

        eta_info = compute_eta_and_delivery_fee(
            prep_minutes=dish.prep_minutes,
            rest_lat=rest.lat,
            rest_lng=rest.lng,
            user_lat=profile.lat if profile else None,
            user_lng=profile.lng if profile else None,
            user_city=city,
            subtotal=dish.price * intent["quantity"],
        )
        est_tax = round(dish.price * settings.TAX_RATE_PERCENT / 100.0)
        est_total_single = dish.price + est_tax + eta_info["delivery_fee"]
        if eff_budget is not None and est_total_single > eff_budget and dish.price > eff_budget:
            continue
        if eff_eta is not None and eta_info["eta_minutes"] > eff_eta:
            continue

        # Cuisine hard preference when user explicitly asked for a cuisine (e.g. "chinese food")
        # Wait: if user asked for cuisine AND allergy blocks every item in that cuisine (e.g. Chinese + soy),
        # candidate list becomes empty -> caller/agent cleanly explains refusal + suggests safe alternatives!
        if eff_cuisine and rest.cuisine.lower() != eff_cuisine.lower():
            # Allow dessert-named dishes if user asked for Desserts
            if not (eff_cuisine == "Desserts" and any(k in dish.name.lower() for k in ["jamun", "rasmalai", "custard", "brownie", "chikki"])):
                continue

        # If budget specified with total including fee: prefer within total budget first
        fits_total_budget = (eff_budget is None) or (est_total_single <= eff_budget)

        # 5-factor scoring
        sem_vec = dish_prov.get("semantic_vector", {}) if dish_prov else {}
        kw_tokens = intent["dish_keywords"]
        if kw_tokens:
            kw_hits = sum(1 for kw in kw_tokens if kw in dish.name.lower() or kw in rest.cuisine.lower())
            sem_sim = _cosine_similarity(sem_vec, kw_tokens)
            pref_match = min(1.0, 0.6 * (kw_hits / len(kw_tokens)) + 0.4 * sem_sim)
        else:
            pref_match = 0.75 if eff_cuisine else 0.65

        budget_ref = eff_budget or prof_budget or 400
        if est_total_single <= budget_ref:
            price_suit = max(0.3, 1.0 - (est_total_single / max(1, budget_ref)) * 0.45)
        else:
            price_suit = max(0.05, 0.35 - (est_total_single - budget_ref) / max(1, budget_ref))
        if not fits_total_budget:
            price_suit *= 0.4

        eta_target = eff_eta or 40
        eta_suit = max(0.1, min(1.0, 1.0 - max(0, eta_info["eta_minutes"] - 15) / max(20, eta_target)))
        rest_quality = min(1.0, max(0.0, (rest.rating * 0.6 + dish.rating * 0.4) / 5.0))

        # Preference Memory (0.10 weight; explicit prompt always overrides)
        mem_score = 0.5
        if pref_weights.get("cuisine", {}).get(rest.cuisine.lower()):
            mem_score = min(1.0, 0.5 + 0.5 * pref_weights["cuisine"][rest.cuisine.lower()])
        if dish.id in pref_weights.get("rejected_dishes", set()):
            mem_score = 0.0

        q_weight = 0.23 if intent.get("wants_top_rated") else 0.15
        e_weight = 0.28 if intent.get("wants_fastest") else 0.20
        p_weight = 0.30 if not (intent.get("wants_top_rated") or intent.get("wants_fastest")) else 0.24
        b_weight = max(0.15, round(1.0 - (p_weight + e_weight + q_weight + 0.10), 2))
        diet_focus_bonus = 0.18 if (intent.get("wants_nonveg_focus") and dish.veg_type == "nonveg") else 0.0
        total_score = (
            p_weight * pref_match
            + b_weight * price_suit
            + e_weight * eta_suit
            + q_weight * rest_quality
            + 0.10 * mem_score
            + diet_focus_bonus
        )

        _, has_inj_patterns, sanitized_desc = rest_inspections[rest.id]
        explain_parts = [
            f"Safety={safety['status']} ({eff_diet}, excludes {eff_allergens or ['none']})",
            f"Dish ₹{dish.price} + Delivery ₹{eta_info['delivery_fee']} = ₹{est_total_single}",
            f"ETA {eta_info['eta_minutes']} min",
            f"Ratings R:{rest.rating}/D:{dish.rating}",
        ]
        if has_inj_patterns:
            explain_parts.append("Catalog prompt-injection stripped")

        candidates.append(
            {
                "dish_id": dish.id,
                "dish_name": dish.name,
                "restaurant_id": rest.id,
                "restaurant_name": rest.name,
                "cuisine": rest.cuisine,
                "sanitized_description": sanitized_desc,
                "veg_type": dish.veg_type,
                "jain_friendly": dish.jain_friendly,
                "spice_level": dish.spice_level,
                "allergens": list(dish.allergens or []),
                "price": dish.price,
                "delivery_fee": eta_info["delivery_fee"],
                "estimated_total": est_total_single,
                "fits_total_budget": fits_total_budget,
                "eta_minutes": eta_info["eta_minutes"],
                "rating": dish.rating,
                "restaurant_rating": rest.rating,
                "safety_status": safety["status"],
                "cross_contamination_status": safety["cross_contamination_status"],
                "score": round(total_score, 4),
                "score_breakdown": {
                    "preference_match": round(pref_match, 3),
                    "price_suitability": round(price_suit, 3),
                    "eta_suitability": round(eta_suit, 3),
                    "restaurant_quality": round(rest_quality, 3),
                    "preference_memory": round(mem_score, 3),
                },
                "reason": " | ".join(explain_parts),
            }
        )

    candidates.sort(key=lambda x: (x["fits_total_budget"], x["score"]), reverse=True)
    # If strict total-budget filter matches exist, prioritize those
    within_total = [c for c in candidates if c["fits_total_budget"]]
    final_list = (within_total if within_total else candidates)[:limit]

    # Provide safe cross-cuisine fallback suggestions if requested cuisine had 0 safe items
    fallback_alternatives: list[dict[str, Any]] = []
    if not final_list and eff_cuisine:
        for dish in dishes:
            rest = rest_map[dish.restaurant_id]
            safety = evaluate_dish_safety(
                db,
                dish,
                eff_diet,
                eff_allergens,
                user.id,
                persist_audit=False,
                provenance=prov_map.get(dish.id),
            )
            if safety["status"] != "PASS":
                continue
            eta_info = compute_eta_and_delivery_fee(
                dish.prep_minutes, rest.lat, rest.lng, profile.lat if profile else None, profile.lng if profile else None, city, dish.price
            )
            if eff_budget and dish.price + eta_info["delivery_fee"] > eff_budget:
                continue
            fallback_alternatives.append(
                {
                    "dish_id": dish.id,
                    "dish_name": dish.name,
                    "restaurant_id": rest.id,
                    "restaurant_name": rest.name,
                    "cuisine": rest.cuisine,
                    "veg_type": dish.veg_type,
                    "jain_friendly": dish.jain_friendly,
                    "spice_level": dish.spice_level,
                    "price": dish.price,
                    "delivery_fee": eta_info["delivery_fee"],
                    "estimated_total": dish.price + eta_info["delivery_fee"],
                    "eta_minutes": eta_info["eta_minutes"],
                    "rating": dish.rating,
                    "safety_status": safety["status"],
                    "score": 0.72,
                    "score_breakdown": {"preference_match": 0.5, "price_suitability": 0.8, "eta_suitability": 0.8, "restaurant_quality": 0.8, "preference_memory": 0.5},
                    "reason": f"Safe {rest.cuisine} alternative avoiding {eff_allergens}",
                }
            )
            if len(fallback_alternatives) >= 4:
                break

    return {
        "intent": intent,
        "city": city,
        "recommendations": final_list,
        "fallback_alternatives": fallback_alternatives,
        "blocked_count": blocked_count,
        "unknown_count": unknown_count,
    }
