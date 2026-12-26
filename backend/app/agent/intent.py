"""Hybrid multilingual deterministic NLU & intent/constraint extraction for Genie."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.core.normalization import ALLERGEN_ALIASES

_SPOKEN_NUMBERS: dict[str, int] = {
    # English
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
    "fifteen": 15,
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "hundred": 100,
    "two hundred": 200,
    "three hundred": 300,
    "four hundred": 400,
    "five hundred": 500,
    "six hundred": 600,
    "seven hundred": 700,
    "eight hundred": 800,
    "thousand": 1000,
    # Hinglish / Hindi transliterated
    "ek": 1,
    "do": 2,
    "teen": 3,
    "char": 4,
    "paanch": 5,
    "sau": 100,
    "do sau": 200,
    "teen sau": 300,
    "char sau": 400,
    "paanch sau": 500,
    # Telugu-English transliterated
    "okati": 1,
    "rendu": 2,
    "mudu": 3,
    "naalugu": 4,
    "aidu": 5,
    "vanda": 100,
    "rendu vandalu": 200,
    "rendu vandala": 200,
    "mudu vandalu": 300,
    "mudu vandala": 300,
    "moodu vandalu": 300,
    "moodu vandala": 300,
    "naalugu vandalu": 400,
    "aidu vandalu": 500,
    "aidu vandala": 500,
}

_HALF_HOUR_RE = re.compile(
    r"\b(?:half\s+an\s+hour|aadha\s+ghanta|ara\s+ganta)\b",
    re.IGNORECASE,
)
_QUARTER_HOUR_RE = re.compile(
    r"\b(?:quarter\s+(?:of\s+an\s+)?hour|15\s*min(?:ute)?s?)\b",
    re.IGNORECASE,
)

# Strip time expressions before budget extraction so "within 30 minutes" is never parsed as INR 30.
_TIME_EXPR_RE = re.compile(
    r"\b(?:within|under|in|less\s+than|below)?\s*\d{1,3}\s*(?:min(?:ute)?s?|mins?|nimishallo|hr|hrs|hour|hours)\b",
    re.IGNORECASE,
)
_ETA_RE = re.compile(
    r"(?:within|under|in|less\s+than)\s*(\d{1,3})\s*(?:min(?:ute)?s?|mins?)\b"
    r"|(\d{1,3})\s*(?:minute\s+mein|mins?\s+mein|nimishallo|nimishalalo)\b",
    re.IGNORECASE,
)
# Budget semantics: inclusive upper bound (total_paise <= max_total_rupees * 100).
_BUDGET_RE = re.compile(
    r"(?:(?:under|below|within|max(?:imum)?(?:\s+budget)?|budget(?:\s+of)?)\s*(?:₹|rs\.?|inr|rupees|rupaye|rupayalu|rupayala)?\s*(\d{2,6})"
    r"|(?:₹|rs\.?|inr)\s*(\d{2,6})"
    r"|(\d{2,6})\s*(?:rupaye\s+ke\s+andar|ke\s+andar|rupees\s+ke\s+andar|rupayala\s+lopu|rupayala\s+lopala|lopala|lopu|kante\s+takkuva|rupees\s+lopala))",
    re.IGNORECASE,
)

# Allergen patterns: "no X", "without X", "allergic to X", "X free", "X-free"
_ALLERGEN_CLAUSE_RE = re.compile(
    r"\b(?:no|without|allerg(?:ic|y)\s+to|free\s+of|bina)\s+([a-zA-Z0-9_\- ]{2,45}?)(?=(?:,|\.|;|\bunder\b|\bbelow\b|\bwithin\b|\bin\b|\bfor\b|\bi\s+am\b|\bi'm\b|$))",
    re.IGNORECASE,
)
_SUFFIX_FREE_RE = re.compile(
    r"\b([a-zA-Z_]{3,20})[\s-]+free\b",
    re.IGNORECASE,
)
_ALLERGEN_NON_FOOD_STOPWORDS = {
    "spice",
    "spicy",
    "sugar",
    "oil",
    "garlic",
    "onion",
    "rush",
    "delivery",
    "charge",
    "fee",
    "wait",
    "problem",
    "worries",
    "idea",
    "preference",
    "peanuts_or_anything",
}

_QUOTED_TEXT_RE = re.compile(r"([\"']).*?\1")
_NEGATED_DESTRUCTIVE_RE = re.compile(
    r"\b(?:don't|do\s+not|dont|never|not|stop|avoid|shouldn't|wouldn't|mat|vaddu)\b.{0,28}\b(?:cancel|clear|empty|cheyyaku|karo)\b"
    r"|\b(?:cancel|clear)\s+(?:mat\s+karo|cheyyaku)\b",
    re.IGNORECASE,
)
_NEGATED_ORDER_RE = re.compile(
    r"\b(?:do\s+not|don't|dont|not)\s+(?:place|order|confirm)\b|\babhi\s+order\s+mat\s+karo\b|\border\s+cheyyaku\b|\bippudu\s+order\s+pettaku\b|\border\s+pettaku\b",
    re.IGNORECASE,
)
_QUESTION_CANCEL_RE = re.compile(
    r"\b(?:how\s+(?:do|to|does|can)|what\s+is|when\s+can|can\s+i|policy\s+(?:for|on))\b.{0,30}\b(?:cancel|cancellation)\b",
    re.IGNORECASE,
)
_EXPLICIT_CANCEL_RE = re.compile(
    r"\b(?:please\s+)?cancel(?:\s+my|\s+the|\s+that)?\s+(?:order|ord_[a-z0-9]+)\b|\bcancel\s+ord_[a-z0-9]+\b",
    re.IGNORECASE,
)
_ORDER_ID_RE = re.compile(r"\b(ord_[a-z0-9]+)\b", re.IGNORECASE)
_EXPLICIT_CLEAR_CART_RE = re.compile(
    r"\b(?:please\s+)?(?:clear|empty)(?:\s+my|\s+the)?\s+cart\b",
    re.IGNORECASE,
)
_APPROVAL_YES_RE = re.compile(
    r"^\s*(?:confirm(?:\s+(?:my|the)\s+order)?|yes,?\s*confirm(?:\s+it|\s+my\s+order)?|confirmed|approve|approved|go\s+ahead\s+and\s+(?:confirm|place\s+it)|place\s+(?:the|my)\s+order|haan\s+confirm)\s*[!.]*\s*$",
    re.IGNORECASE,
)
_IDLE_GOODBYE_RE = re.compile(
    r"^\s*(?:(?:hey|hi|ok(?:ay)?)\s+(?:genie|jeanie|geni|gini)[,\s.:;!-]*)?(?:go\s+to\s+(?:idle|ideal)(?:\s+mode)?|go\s+(?:idle|ideal)|bye(?:[,\s]+genie)?|goodbye(?:[,\s]+genie)?|that(?:'s|\s+is)\s+all|thank\s+you,?\s*genie|talk\s+to\s+you\s+later|go\s+to\s+sleep|return\s+to\s+standby)\s*[!.]*\s*$",
    re.IGNORECASE,
)
_ACK_ONLY_RE = re.compile(
    r"^\s*(?:yeah|yes|yep|yup|ok|okay|sure|alright|all\s+right|got\s+it|cool|fine|right|thanks|thank\s+you)\s*[!.]*\s*$",
    re.IGNORECASE,
)
_PAUSE_WAIT_RE = re.compile(
    r"^\s*(?:wait|hold\s+on|one\s+second|one\s+moment|hang\s+on|just\s+a\s+second|ruko)\s*[!.]*\s*$",
    re.IGNORECASE,
)
_AMBIGUOUS_GENERIC_RE = re.compile(
    r"^\s*(?:(?:i\s+want|i'd\s+like|i\s+feel\s+like\s+eating|can\s+you\s+suggest|suggest|get\s+me|order)\s+)?(?:something(?:\s+(?:nice|good|tasty|to\s+eat))?|anything\s+(?:nice|good)|some\s+food|surprise\s+me|food|order\s+food|kuch\s+accha|kuch\s+bhi)\s*[?!.]*\s*$",
    re.IGNORECASE,
)
_QUANTITY_ONLY_RE = re.compile(
    r"^\s*(?:(?:actually,?\s*)?(?:make\s+it|isko|quantity)\s+(?:two|2|three|3|four|4|do|rendu)(?:\s+(?:kar\s+do|cheyyi))?|add\s+one\s+more|double\s+it|ek\s+aur|inkokati)\s*[!.]*\s*$",
    re.IGNORECASE,
)
_QUANTITY_EXTRACT_RE = re.compile(
    r"\b(?:make\s+it|isko|quantity)\s+(\d{1,2}|two|three|four|do|rendu)\b|\b(\d{1,2})\s+(?:plates?|items?|pcs)\b",
    re.IGNORECASE,
)

_HINGLISH_MARKERS = (
    "mujhe",
    "chahiye",
    "dikhao",
    "rupaye",
    "ke andar",
    "kar do",
    "isko",
    "mera",
    "kholo",
    "kahan hai",
    "teekha",
    "kam teekha",
    "abhi",
    "mat karo",
    "kuch",
    "bina",
)
_TELUGU_EN_MARKERS = (
    "naaku",
    "kavali",
    "chupinchu",
    "lopala",
    "lopu",
    "rendu",
    "cheyyi",
    "ekkada",
    "undi",
    "karam",
    "takkuva",
    "vaddu",
    "cheyyaku",
    "pettaku",
    "ippudu",
    "okati",
)

_INFO_OR_COMPOUND_RE = re.compile(
    r"\b(?:tell\s+me|how\s+much|what\s+(?:is|are)|total|cost|price|status|where|preferences?|kahan|ekkada|kya|entha|describe|explain)\b",
    re.IGNORECASE,
)
_RESPONSE_LANG_RE = re.compile(
    r"\b(?:speak|reply|answer|respond|talk)\s+(?:to\s+me\s+)?in\s+(telugu|hindi|english)\b|\b(telugu)\s+lo\s+(?:cheppu|matladu)\b|\b(hindi)\s+mein\s+(?:bolo|batao)\b",
    re.IGNORECASE,
)

_NAV_PATTERNS: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    (
        "genie",
        "/genie",
        re.compile(
            r"\b(?:open|go\s+to|take\s+me\s+to|navigate\s+to|show)\s+(?:the\s+|my\s+)?(?:(?:genie|jeanie|geni|gini|g-e)\s+(?:chat|chart)|g-e-chart|chatbot|ai\s+chat|conversation\s+with\s+genie)(?:\s+page)?\b"
            r"|\blet\s+me\s+chat\s+with\s+you\b|\bopen\s+genie\b",
            re.IGNORECASE,
        ),
    ),
    (
        "chat_history",
        "/genie",
        re.compile(r"\b(?:open|show|view)\s+(?:my\s+)?chat\s+history\b", re.IGNORECASE),
    ),
    (
        "order_tracking",
        "/orders",
        re.compile(
            r"\b(?:track|where\s+is)\s+(?:my\s+|the\s+)?(?:latest\s+)?(?:food|order)\b"
            r"|\b(?:open|show|view)\s+(?:track\s*(?:and|&)\s*details|tracking\s+details|(?:my\s+)?latest\s+order\s+status|the\s+details\s+of\s+this\s+order)\b"
            r"|\bhas\s+my\s+food\s+arrived\b",
            re.IGNORECASE,
        ),
    ),
    (
        "restaurant_menu",
        "/restaurants",
        re.compile(
            r"\b(?:open|show|view)\s+(?:this|that|the)?\s*(?:restaurant(?:'s)?\s+)?menu\b"
            r"|\b(?:open|take\s+me\s+to|show)\s+(?:the\s+)?(?:first|second|third|that)\s+restaurant(?:'s\s+menu)?\b"
            r"|\b(?:show\s+me\s+what\s+this\s+restaurant\s+serves|what\s+(?:dishes|food)\s+(?:are\s+available\s+here|does\s+this\s+restaurant\s+have))\b",
            re.IGNORECASE,
        ),
    ),
    ("profile", "/profile", re.compile(r"\b(?:open|show|go\s+to|view|take\s+me\s+to)\s+(?:my\s+)?(?:profile|account|settings)\b|\b(?:mera|na)\s+profile\s+(?:kholo|open\s+cheyyi|chupinchu)\b", re.IGNORECASE)),
    ("addresses", "/profile", re.compile(r"\b(?:open|show|manage|go\s+to)\s+(?:my\s+)?address(?:es)?\b", re.IGNORECASE)),
    ("preferences", "/profile", re.compile(r"\b(?:open|show|go\s+to)\s+(?:my\s+)?(?:saved\s+)?preferences?\b", re.IGNORECASE)),
    ("restaurants", "/restaurants", re.compile(r"\b(?:open|browse|show|go\s+to|take\s+me\s+to)\s+(?:the\s+|all\s+)?restaurants?\b", re.IGNORECASE)),
    ("cart", "/genie", re.compile(r"\b(?:open|show|view)\s+(?:my\s+)?cart\b|\b(?:mera|na)\s+cart\s+(?:kholo|open\s+cheyyi|chupinchu)\b", re.IGNORECASE)),
    ("orders", "/orders", re.compile(r"\b(?:open|show|view)\s+(?:my\s+)?(?:orders?|order\s+history|previous\s+purchases)\b|\bwhat\s+have\s+i\s+ordered\b|\bmera\s+order\s+kahan\s+hai\b|\bna\s+order\s+ekkada\s+undi\b", re.IGNORECASE)),
    ("home", "/", re.compile(r"\b(?:open|go\s+to)\s+(?:the\s+)?home(?:\s*page)?\b", re.IGNORECASE)),
    ("back", "__back__", re.compile(r"\b(?:take\s+me\s+back|go\s+back|previous\s+page)\b", re.IGNORECASE)),
    ("forward", "__forward__", re.compile(r"\b(?:go\s+forward)\b", re.IGNORECASE)),
    ("scroll_top", "__scroll_top__", re.compile(r"\b(?:scroll\s+to\s+top|go\s+to\s+(?:the\s+)?top|back\s+to\s+top)\b", re.IGNORECASE)),
    ("scroll_bottom", "__scroll_bottom__", re.compile(r"\b(?:scroll\s+to\s+bottom|go\s+to\s+(?:the\s+)?bottom)\b", re.IGNORECASE)),
    ("scroll_down", "__scroll_down__", re.compile(r"\b(?:scroll\s+down)\b", re.IGNORECASE)),
    ("scroll_up", "__scroll_up__", re.compile(r"\b(?:scroll\s+up)\b", re.IGNORECASE)),
)


@dataclass(frozen=True, slots=True)
class ExtractedTurnIntent:
    max_total_rupees: int | None = None
    max_eta_minutes: int | None = None
    min_spice_level: int | None = None
    max_spice_level: int | None = None
    requested_diet: str | None = None
    extra_allergens: list[str] = field(default_factory=list)
    unknown_allergens: list[str] = field(default_factory=list)
    explicit_cancel_order: bool = False
    cancel_order_id: str | None = None
    explicit_clear_cart: bool = False
    is_conversational_approval: bool = False
    clarification_needed: str | None = None
    detected_language: str = "en"
    primary_intent: str = "order_or_recommend"
    quantity_requested: int | None = None
    navigation_target: str | None = None
    navigation_route: str | None = None
    negated_order_placement: bool = False
    requires_tool_answer: bool = False
    preferred_response_language: str | None = None
    restaurant_ordinal: int | None = None
    is_idle_or_goodbye: bool = False
    dish_query: str | None = None
    is_recommendation: bool = False


_DISH_STOP_WORDS_RE = re.compile(
    r"\b(?:hey|genie|suggest|recommend|find|search|open|show|browse|list|get|give|order|add|want|need|craving|like|love|"
    r"me|my|for|to|of|the|a|an|this|that|some|something|anything|everything|anything|else|"
    r"best|good|great|tasty|delicious|yummy|nice|popular|top|favorite|favourite|suitable|eligible|"
    r"food|dish|dishes|meal|meals|item|items|eat|eating|have|having|right|now|today|tonight|please|pls|can|you|could|would|i|i'm|im|i'd|"
    r"veg|vegetarian|nonveg|non-veg|jain|eggetarian|spicy|mild|hot|medium|"
    r"under|below|within|less|than|budget|max|maximum|rupees|rs|inr|minutes|mins|min)\b",
    re.IGNORECASE,
)

_GENERIC_REC_PHRASES_RE = re.compile(
    r"\b(?:suggest|recommend|something\s+(?:delicious|tasty|good|nice|spicy|sweet|light|healthy)|"
    r"best\s+food|what\s+(?:should|can)\s+i\s+(?:eat|order)|surprise\s+me)\b",
    re.IGNORECASE,
)


def _normalize_safe_phonetics(text: str) -> str:
    """Normalize common English speech-recognition variants for safe navigation and food search only."""
    out = re.sub(r"\b(?:biriyani|briyani)\b", "biryani", text, flags=re.IGNORECASE)
    out = re.sub(r"\boder\b", "order", out, flags=re.IGNORECASE)
    out = re.sub(r"\b(?:gini|geni|jeanie|g-e)\s+(?:chart|chat)\b|\bg-e-chart\b", "genie chat", out, flags=re.IGNORECASE)
    out = re.sub(r"\bideal\s+mode\b", "idle mode", out, flags=re.IGNORECASE)
    return out


def _extract_dish_query(text: str) -> tuple[str | None, bool]:
    """Extract clean dish query (stripped of filler/quantities/budgets) and recommendation flag."""
    cleaned = _normalize_safe_phonetics(text)
    cleaned = _TIME_EXPR_RE.sub(" ", cleaned)
    cleaned = _BUDGET_RE.sub(" ", cleaned)
    cleaned = _ALLERGEN_CLAUSE_RE.sub(" ", cleaned)
    cleaned = _SUFFIX_FREE_RE.sub(" ", cleaned)
    cleaned = re.sub(r"\b(?:one|two|three|four|five|six|seven|eight|nine|ten|\d+)\b", " ", cleaned, flags=re.IGNORECASE)
    cleaned = _DISH_STOP_WORDS_RE.sub(" ", cleaned)
    cleaned = re.sub(r"[^a-zA-Z\s-]", " ", cleaned)
    dish_q = " ".join(cleaned.split()).strip().lower() or None
    is_rec = dish_q is None and bool(_GENERIC_REC_PHRASES_RE.search(text))
    return dish_q, is_rec


def _normalize_spoken_numbers(text: str) -> str:
    """Convert spoken number words and half/quarter hour phrases into digits."""
    out = _HALF_HOUR_RE.sub("30 minutes", text)
    out = _QUARTER_HOUR_RE.sub("15 minutes", out)
    # Replace multi-word numbers first, then single-word numbers.
    for phrase in sorted(_SPOKEN_NUMBERS.keys(), key=len, reverse=True):
        val = _SPOKEN_NUMBERS[phrase]
        out = re.sub(rf"\b{re.escape(phrase)}\b", str(val), out, flags=re.IGNORECASE)
    return out


def _detect_language(text: str, lowered: str) -> str:
    if any("\u0900" <= ch <= "\u097f" for ch in text):
        return "hi"
    if any("\u0c00" <= ch <= "\u0c7f" for ch in text):
        return "te"
    if any(m in lowered for m in _TELUGU_EN_MARKERS):
        return "te_en"
    if any(m in lowered for m in _HINGLISH_MARKERS):
        return "hinglish"
    return "en"


def _extract_allergens_from_text(lowered: str) -> tuple[list[str], list[str]]:
    known: list[str] = []
    unknown: list[str] = []

    def _add_candidate(raw_token: str) -> None:
        token = " ".join(raw_token.strip().lower().replace("-", "_").split())
        if not token or token in _ALLERGEN_NON_FOOD_STOPWORDS:
            return
        canonical = ALLERGEN_ALIASES.get(token) or ALLERGEN_ALIASES.get(token.replace("_", " "))
        if canonical:
            if canonical not in known:
                known.append(canonical)
        else:
            if token not in unknown:
                unknown.append(token)

    for match in _ALLERGEN_CLAUSE_RE.finditer(lowered):
        clause = match.group(1).strip()
        is_explicit_allergy = "allerg" in match.group(0).lower()
        parts = re.split(r"\s+(?:and|or)\s+|,", clause)
        for part in parts:
            cleaned = part.strip()
            if not cleaned:
                continue
            words = cleaned.split()
            two_word = " ".join(words[:2]) if len(words) >= 2 else ""
            if two_word and (two_word in ALLERGEN_ALIASES or two_word.replace(" ", "_") in ALLERGEN_ALIASES):
                _add_candidate(two_word)
            elif words:
                candidate = words[0]
                if candidate in ALLERGEN_ALIASES or is_explicit_allergy or "without" in match.group(0).lower():
                    _add_candidate(candidate)

    for match in _SUFFIX_FREE_RE.finditer(lowered):
        _add_candidate(match.group(1))

    return known, unknown


def extract_turn_intent(
    message: str,
    *,
    has_cart_or_selection: bool,
    has_pending_confirmation: bool,
    active_cancellable_order_count: int = 0,
) -> ExtractedTurnIntent:
    """Extract deterministic multilingual constraints, intents, and ambiguity checks."""
    text = message.strip()
    lowered = text.lower()
    detected_lang = _detect_language(text, lowered)

    normalized = _normalize_spoken_numbers(text)
    norm_lower = normalized.lower()

    eta_match = _ETA_RE.search(normalized)
    max_eta_minutes: int | None = None
    if eta_match:
        eta_val = eta_match.group(1) or eta_match.group(2)
        if eta_val:
            max_eta_minutes = int(eta_val)

    text_without_time = _TIME_EXPR_RE.sub(" ", normalized)
    budget_match = _BUDGET_RE.search(text_without_time)
    max_total_rupees: int | None = None
    if budget_match:
        raw_num = budget_match.group(1) or budget_match.group(2) or budget_match.group(3)
        if raw_num:
            max_total_rupees = int(raw_num)

    min_spice: int | None = None
    max_spice: int | None = None
    if any(
        p in norm_lower
        for p in (
            "less spicy",
            "not spicy",
            "not too spicy",
            "mild",
            "low spice",
            "non spicy",
            "kam teekha",
            "takkuva karam",
            "spicy vaddu",
        )
    ):
        max_spice = 2
    elif any(p in norm_lower for p in ("spicy", "teekha", "masaledar", "chatpata", "karam")):
        min_spice = 3

    requested_diet: str | None = None
    if re.search(r"\bjain\b|జైన్", norm_lower):
        requested_diet = "jain"
    elif re.search(r"\bvegetarian\b|\bveg\b|\bshakahari\b|शाकाहारी|శాకాహారి", norm_lower):
        requested_diet = "veg"

    extra_allergens, unknown_allergens = _extract_allergens_from_text(lowered)

    qty_requested: int | None = None
    q_match = _QUANTITY_EXTRACT_RE.search(normalized)
    if q_match:
        q_raw = q_match.group(1) or q_match.group(2)
        if q_raw and q_raw.isdigit():
            qty_requested = max(1, min(50, int(q_raw)))

    # Destructive intent must NOT come from quoted text, negations, or policy questions.
    unquoted = _QUOTED_TEXT_RE.sub(" ", text)
    is_negated = bool(_NEGATED_DESTRUCTIVE_RE.search(unquoted))
    is_question = bool(_QUESTION_CANCEL_RE.search(unquoted))
    explicit_cancel = (not is_negated and not is_question) and bool(_EXPLICIT_CANCEL_RE.search(unquoted))
    explicit_clear = (not is_negated) and bool(_EXPLICIT_CLEAR_CART_RE.search(unquoted))
    order_id_match = _ORDER_ID_RE.search(unquoted)
    cancel_order_id = order_id_match.group(1).lower() if order_id_match else None

    negated_order = bool(_NEGATED_ORDER_RE.search(unquoted))
    is_approval = bool(has_pending_confirmation and not negated_order and _APPROVAL_YES_RE.match(text))
    is_idle = bool(_IDLE_GOODBYE_RE.match(text))

    lang_match = _RESPONSE_LANG_RE.search(text)
    pref_resp_lang: str | None = None
    if lang_match:
        raw_l = (lang_match.group(1) or lang_match.group(2) or lang_match.group(3) or "").lower()
        pref_resp_lang = {"telugu": "te-IN", "hindi": "hi-IN", "english": "en-IN"}.get(raw_l)

    nav_target: str | None = None
    nav_route: str | None = None
    for target, route, pat in _NAV_PATTERNS:
        if pat.search(text):
            nav_target = target
            nav_route = route
            break

    requires_tool_answer = bool(
        _INFO_OR_COMPOUND_RE.search(text)
        or nav_target in ("cart", "preferences", "orders", "order_tracking", "restaurant_menu")
    )
    rest_ordinal: int | None = None
    if nav_target == "restaurant_menu":
        if re.search(r"\bfirst\b", lowered):
            rest_ordinal = 0
        elif re.search(r"\bsecond\b", lowered):
            rest_ordinal = 1
        elif re.search(r"\bthird\b", lowered):
            rest_ordinal = 2

    primary_intent = "order_or_recommend"
    if is_idle:
        primary_intent = "idle_goodbye"
    elif is_approval:
        primary_intent = "approve_confirmation"
    elif _PAUSE_WAIT_RE.match(text):
        primary_intent = "pause_wait"
    elif _ACK_ONLY_RE.match(text):
        primary_intent = "acknowledgement"
    elif explicit_cancel:
        primary_intent = "cancel_order"
    elif explicit_clear:
        primary_intent = "clear_cart"
    elif nav_target == "orders":
        primary_intent = "track_order"
    elif nav_target is not None:
        primary_intent = "navigate"
    elif _QUANTITY_ONLY_RE.match(text):
        primary_intent = "modify_quantity"

    clarification: str | None = None
    if not is_approval:
        if unknown_allergens:
            clarification = (
                f"I only have verified dataset allergen tags for peanut, tree_nut, dairy, gluten, soy, egg, and shellfish — "
                f"I cannot verify '{', '.join(unknown_allergens)}' from menu metadata. "
                "Would you like to proceed with known allergen filters or specify another dish?"
            )
        elif explicit_cancel and cancel_order_id is None and active_cancellable_order_count > 1:
            clarification = (
                "You have multiple active orders that can be cancelled. Please provide the specific order ID (e.g. ord_...) you want to cancel."
            )
        elif (
            _AMBIGUOUS_GENERIC_RE.match(text)
            and max_total_rupees is None
            and max_eta_minutes is None
            and min_spice is None
            and max_spice is None
            and requested_diet is None
            and not extra_allergens
        ):
            clarification = (
                "What kind of cuisine or dish are you in the mood for, and do you have a budget or spice preference?"
            )
        elif _QUANTITY_ONLY_RE.match(text) and not has_cart_or_selection:
            clarification = (
                "Which dish would you like me to add or adjust? You don't have any items in your cart yet."
            )

    dish_q, is_rec = _extract_dish_query(unquoted)
    if qty_requested is None:
        m_one = re.search(r"\b(?:one|1)\s+(?:[a-z]+\s+){0,3}(?:biryani|dosa|paneer|chicken|mutton|egg|food|dish|meal|thali|curry|rice|noodles|chaat|puri|vada|paratha|brownie|custard|halwa|jamun|rasmalai|salad|khichdi|upma|roll|bowl)\b", lowered)
        if m_one:
            qty_requested = 1

    return ExtractedTurnIntent(
        max_total_rupees=max_total_rupees,
        max_eta_minutes=max_eta_minutes,
        min_spice_level=min_spice,
        max_spice_level=max_spice,
        requested_diet=requested_diet,
        extra_allergens=extra_allergens,
        unknown_allergens=unknown_allergens,
        explicit_cancel_order=explicit_cancel,
        cancel_order_id=cancel_order_id,
        explicit_clear_cart=explicit_clear,
        is_conversational_approval=is_approval,
        clarification_needed=clarification,
        detected_language=detected_lang,
        primary_intent=primary_intent,
        quantity_requested=qty_requested,
        navigation_target=nav_target,
        navigation_route=nav_route,
        negated_order_placement=negated_order,
        requires_tool_answer=requires_tool_answer,
        preferred_response_language=pref_resp_lang,
        restaurant_ordinal=rest_ordinal,
        is_idle_or_goodbye=is_idle,
        dish_query=dish_q,
        is_recommendation=is_rec,
    )
