"""
Multilingual NLP Preprocessing & Documented Priority Rubric for CivicPulse (Phase 4 - Step 1).

Supports English ('en'), Hindi ('hi'), and Marathi ('mr') without damaging Devanagari
characters, vowel signs (matras), half-letters (virama), anusvara, or punctuation (e.g., ।).
Does NOT perform destructive stemming on Hindi or Marathi.
"""

import re
import unicodedata

SUPPORTED_LANGUAGES = ("en", "hi", "mr")
CORE_CATEGORIES = (
    "Garbage and Sanitation",
    "Roads and Potholes",
    "Water Supply and Leakage",
    "Streetlights",
    "Drainage",
)
ALLOWED_PRIORITIES = ("Low", "Medium", "High")

# Documented, transparent municipal priority labeling rubric (never random)
# Exact precedence: 1. High (safety/health/major disruption) -> 2. Low (minor_only & duration_days <= 2) -> 3. Medium (all remaining)
PRIORITY_RUBRIC_PRECEDENCE = (
    "1. High: immediate_safety_risk OR public_health_hazard OR major_disruption (overrides minor_only and duration_days)",
    "2. Low: minor_only is True AND 0 <= duration_days <= 2 (without High risk flags)",
    "3. Medium: not minor_only OR duration_days >= 3 (without High risk flags)",
)

PRIORITY_RUBRIC = {
    "High": {
        "rule": "immediate_safety_risk or public_health_hazard or major_disruption",
        "summary": "Immediate safety risk, dangerous road conditions, major water leakage, or serious public health hazards.",
        "examples": [
            "Open or collapsed manhole/drainage cover on road or footpath",
            "Live/sparking streetlight pole or complete darkness across a busy main junction/highway",
            "Deep/large pothole or road cave-in causing vehicle skids or accidents near school/hospital",
            "Major drinking-water pipeline burst flooding streets or contaminating supply",
            "Severe overflowing sewage/rotting garbage near hospital, school, or drinking-water source",
        ],
    },
    "Low": {
        "rule": "minor_only and 0 <= duration_days <= 2 (when no High condition is True)",
        "summary": "Minor localized maintenance issue (0–2 days old) without immediate safety or public health risk.",
        "examples": [
            "Small litter pile or routine sweeping request on a quiet side lane",
            "Minor surface pavement crack or uneven kerb stone",
            "Minor dripping valve or low water pressure request",
            "Single dim or flickering lamp on a low-traffic inner lane",
            "Preventive desilting or loose drain grate rattle without overflow",
        ],
    },
    "Medium": {
        "rule": "(not minor_only) or duration_days >= 3 (when no High condition is True)",
        "summary": "Significant civic problem, or minor issue persisting 3+ days, requiring timely municipal attention.",
        "examples": [
            "Overflowing public garbage bin uncollected for multiple days",
            "Moderate road potholes causing congestion or slow traffic",
            "Continuous medium pipeline leak or recurring irregular water supply",
            "Streetlights not working on a residential street or lane",
            "Partially blocked stormwater drain causing localized waterlogging",
        ],
    },
}

FALLBACK_EN_STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "been", "being", "by", "for", "from",
        "had", "has", "have", "he", "her", "here", "his", "i", "in", "is", "it", "its",
        "of", "on", "or", "our", "she", "that", "the", "their", "them", "there", "these",
        "they", "this", "to", "was", "were", "what", "when", "where", "which", "who",
        "will", "with", "you", "your",
    }
)


def _load_english_stopwords() -> frozenset[str]:
    """Load NLTK English stopwords if downloaded, falling back cleanly if unavailable."""
    try:
        from nltk.corpus import stopwords

        return frozenset(stopwords.words("english"))
    except LookupError:
        return FALLBACK_EN_STOPWORDS


ENGLISH_STOPWORDS = _load_english_stopwords()

# Lightweight Hindi and Marathi stopwords (function words only; domain nouns/verbs preserved)
HINDI_STOPWORDS = frozenset(
    {
        "और", "का", "की", "के", "को", "में", "से", "है", "हैं", "था", "थे", "थी",
        "यह", "वह", "इस", "उस", "एक", "पर", "भी", "ही", "तो", "ने", "या", "कि",
        "लिए", "साथ", "बहुत", "हो", "रहा", "रही", "रहे", "गया", "गई", "कर",
    }
)

MARATHI_STOPWORDS = frozenset(
    {
        "आणि", "व", "चा", "ची", "चे", "च्या", "ला", "मध्ये", "पासून", "आहे", "आहेत",
        "होता", "होते", "होती", "हा", "ही", "हे", "तो", "ती", "ते", "या", "त्या",
        "एक", "वर", "पण", "सुद्धा", "किंवा", "साठी", "येथे", "तेथे", "खूप", "झाला",
        "झाली", "झाले", "करून", "असून",
    }
)

# Regexes preserving Devanagari (U+0900-U+097F including matras) and ASCII text
URL_PATTERN = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
EMAIL_PATTERN = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b", re.IGNORECASE)
PHONE_PATTERN = re.compile(r"(?<!\d)(?:\+91[\s-]?)?[6-9]\d{9}(?!\d)")
ALLOWED_CHAR_PATTERN = re.compile(
    r"[^A-Za-z0-9\u0900-\u097F\s.,!?;:\"'()\-/।॥]"
)
# Matches complete English words or full Devanagari words with matras, virama, and anusvara
MULTILINGUAL_WORD_PATTERN = re.compile(
    r"[A-Za-z0-9]+(?:[-'][A-Za-z0-9]+)*|[\u0900-\u0963\u0966-\u097F]+"
)


def detect_script_language(text: str, declared_language: str | None = None) -> str:
    """Return validated language code ('en', 'hi', 'mr') or infer Devanagari vs English."""
    if declared_language in SUPPORTED_LANGUAGES:
        return declared_language
    if re.search(r"[\u0900-\u097F]", text or ""):
        return "hi"
    return "en"


def clean_text(
    text: str | None,
    language: str | None = None,
    preserve_punctuation: bool = True,
) -> str:
    """
    Safely normalize Unicode (NFC), strip PII/control noise, and preserve
    English, Hindi, and Marathi script (including Devanagari matras and danda).
    """
    if not isinstance(text, str):
        return ""

    normalized = unicodedata.normalize("NFC", text)
    if not normalized.strip():
        return ""

    cleaned = URL_PATTERN.sub(" ", normalized)
    cleaned = EMAIL_PATTERN.sub(" ", cleaned)
    cleaned = PHONE_PATTERN.sub(" ", cleaned)
    cleaned = ALLOWED_CHAR_PATTERN.sub(" ", cleaned)

    if not preserve_punctuation:
        # Remove punctuation while leaving Devanagari matras/virama intact
        cleaned = re.sub(r"[.,!?;:\"'()\-/।॥]+", " ", cleaned)

    lang = detect_script_language(cleaned, language)
    if lang == "en":
        # Lowercase ASCII text cleanly; do not alter Devanagari characters in mixed text
        cleaned = re.sub(r"[A-Z]+", lambda m: m.group(0).lower(), cleaned)

    return re.sub(r"\s+", " ", cleaned).strip()


def tokenize_text(
    text: str | None,
    language: str | None = None,
    remove_stopwords: bool = True,
) -> list[str]:
    """
    Tokenize cleaned English/Hindi/Marathi text while preserving complete Devanagari
    words (matras, half-letters, anusvara). Applies language-appropriate stopwords only,
    and performs NO destructive stemming on Hindi or Marathi.
    """
    cleaned = clean_text(text, language=language, preserve_punctuation=True)
    if not cleaned:
        return []

    lang = detect_script_language(cleaned, language)
    tokens = MULTILINGUAL_WORD_PATTERN.findall(cleaned)

    if not remove_stopwords:
        return tokens

    if lang == "en":
        stopset = ENGLISH_STOPWORDS
        return [tok.lower() for tok in tokens if tok.lower() not in stopset and len(tok) > 1]
    if lang == "hi":
        stopset = HINDI_STOPWORDS | ENGLISH_STOPWORDS
        return [tok for tok in tokens if tok.lower() not in stopset]
    if lang == "mr":
        stopset = MARATHI_STOPWORDS | ENGLISH_STOPWORDS
        return [tok for tok in tokens if tok.lower() not in stopset]
    return tokens


def preprocess_complaint(
    text: str | None,
    language: str | None = None,
    remove_stopwords: bool = True,
) -> dict:
    """Run full preprocessing pipeline and return normalized text, language, and tokens."""
    cleaned = clean_text(text, language=language, preserve_punctuation=True)
    resolved_lang = detect_script_language(cleaned, language)
    tokens = tokenize_text(cleaned, language=resolved_lang, remove_stopwords=remove_stopwords)
    return {
        "language": resolved_lang,
        "cleaned_text": cleaned,
        "tokens": tokens,
        "normalized_text": " ".join(tokens),
        "is_valid": len(cleaned) >= 15 and len(tokens) > 0,
    }


def assign_priority_from_rubric(
    category: str,
    immediate_safety_risk: bool = False,
    public_health_hazard: bool = False,
    major_disruption: bool = False,
    duration_days: int = 1,
    minor_only: bool = False,
) -> tuple[str, str]:
    """
    Assign 'High', 'Medium', or 'Low' deterministically from documented civic criteria.

    Strict Precedence (High -> Low -> Medium):
    1. High: immediate_safety_risk OR public_health_hazard OR major_disruption.
    2. Low: minor_only is True AND 0 <= duration_days <= 2.
    3. Medium: not minor_only OR duration_days >= 3.

    Raises ValueError if category is invalid or duration_days is not a non-negative integer.
    """
    if category not in CORE_CATEGORIES:
        raise ValueError(f"Unsupported category for priority rubric: {category!r}")
    if isinstance(duration_days, bool) or not isinstance(duration_days, int) or duration_days < 0:
        raise ValueError("duration_days must be a non-negative integer (0 or greater).")

    # 1. High priority
    if immediate_safety_risk or public_health_hazard:
        reasons = []
        if immediate_safety_risk:
            reasons.append("immediate safety risk")
        if public_health_hazard:
            reasons.append("serious public health hazard")
        return "High", f"High priority ({category}): " + " and ".join(reasons) + "."

    if major_disruption:
        return (
            "High",
            f"High priority ({category}): major service outage or dangerous civic condition.",
        )

    # 2. Low priority (strictly minor issues persisting 0..2 days)
    if minor_only and duration_days <= 2:
        return (
            "Low",
            f"Low priority ({category}): minor localized issue ({duration_days} day(s)) without immediate safety risk.",
        )

    # 3. Medium priority (non-minor civic issue OR minor issue persisting 3+ days)
    if minor_only and duration_days >= 3:
        return (
            "Medium",
            f"Medium priority ({category}): minor issue persisting {duration_days} days requires timely attention.",
        )
    return (
        "Medium",
        f"Medium priority ({category}): significant civic problem persisting {duration_days} day(s) requiring timely attention.",
    )
