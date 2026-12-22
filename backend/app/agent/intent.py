"""Deterministic intent & constraint extraction for Genie multi-turn conversations."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.core.normalization import ALLERGEN_ALIASES

# Strip time expressions before budget extraction so "within 30 minutes" is never parsed as INR 30.
_TIME_EXPR_RE = re.compile(
    r"\b(?:within|under|in|less\s+than|below)?\s*\d{1,3}\s*(?:min(?:ute)?s?|mins?|hr|hrs|hour|hours)\b",
    re.IGNORECASE,
)
_ETA_RE = re.compile(
    r"(?:within|under|in|less\s+than)\s*(\d{1,3})\s*(?:min(?:ute)?s?|mins?)\b",
    re.IGNORECASE,
)
# Budget semantics: inclusive upper bound (total_paise <= max_total_rupees * 100).
_BUDGET_RE = re.compile(
    r"(?:(?:under|below|within|max(?:imum)?(?:\s+budget)?|budget(?:\s+of)?)\s*(?:₹|rs\.?|inr)?\s*(\d{2,6})|(?:₹|rs\.?|inr)\s*(\d{2,6}))(?!\s*(?:min(?:ute)?s?|mins?|hr|hrs|hour|hours)\b)",
    re.IGNORECASE,
)

# Allergen patterns: "no X", "without X", "allergic to X", "X free", "X-free"
_ALLERGEN_CLAUSE_RE = re.compile(
    r"\b(?:no|without|allerg(?:ic|y)\s+to|free\s+of)\s+([a-zA-Z0-9_\- ]{2,45}?)(?=(?:,|\.|;|\bunder\b|\bbelow\b|\bwithin\b|\bin\b|\bfor\b|\bi\s+am\b|\bi'm\b|$))",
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
}

_QUOTED_TEXT_RE = re.compile(r"([\"']).*?\1")
_NEGATED_DESTRUCTIVE_RE = re.compile(
    r"\b(?:don't|do\s+not|dont|never|not|stop|avoid|shouldn't|wouldn't)\b.{0,24}\b(?:cancel|clear|empty)\b",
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
    r"^\s*(?:yes|yep|yeah|confirm|confirmed|approve|approved|go\s+ahead|place\s+(?:the\s+)?order|proceed)\s*[!.]*\s*$",
    re.IGNORECASE,
)
_AMBIGUOUS_GENERIC_RE = re.compile(
    r"^\s*(?:order\s+)?(?:something\s+nice|anything\s+good|surprise\s+me|food|order\s+food)\s*[?!.]*\s*$",
    re.IGNORECASE,
)
_QUANTITY_ONLY_RE = re.compile(
    r"^\s*(?:make\s+it\s+(?:two|2|three|3|four|4)|add\s+one\s+more|double\s+it)\s*[!.]*\s*$",
    re.IGNORECASE,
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
    """Extract deterministic constraints, destructive intent, and ambiguity checks."""
    text = message.strip()
    lowered = text.lower()

    eta_match = _ETA_RE.search(text)
    max_eta_minutes = int(eta_match.group(1)) if eta_match else None

    text_without_time = _TIME_EXPR_RE.sub(" ", text)
    budget_match = _BUDGET_RE.search(text_without_time)
    max_total_rupees: int | None = None
    if budget_match:
        raw_num = budget_match.group(1) or budget_match.group(2)
        if raw_num:
            max_total_rupees = int(raw_num)

    min_spice: int | None = None
    max_spice: int | None = None
    if any(p in lowered for p in ("less spicy", "not spicy", "mild", "low spice", "non spicy")):
        max_spice = 2
    elif "spicy" in lowered:
        min_spice = 3

    requested_diet: str | None = None
    if re.search(r"\bjain\b", lowered):
        requested_diet = "jain"
    elif re.search(r"\bvegetarian\b|\bveg\s+only\b|\bpure\s+veg\b", lowered):
        requested_diet = "veg"

    extra_allergens, unknown_allergens = _extract_allergens_from_text(lowered)

    # Destructive intent must NOT come from quoted text, negations, or policy questions.
    unquoted = _QUOTED_TEXT_RE.sub(" ", text)
    is_negated = bool(_NEGATED_DESTRUCTIVE_RE.search(unquoted))
    is_question = bool(_QUESTION_CANCEL_RE.search(unquoted))
    explicit_cancel = (not is_negated and not is_question) and bool(_EXPLICIT_CANCEL_RE.search(unquoted))
    explicit_clear = (not is_negated) and bool(_EXPLICIT_CLEAR_CART_RE.search(unquoted))
    order_id_match = _ORDER_ID_RE.search(unquoted)
    cancel_order_id = order_id_match.group(1).lower() if order_id_match else None

    is_approval = bool(has_pending_confirmation and _APPROVAL_YES_RE.match(text))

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
        elif _AMBIGUOUS_GENERIC_RE.match(text):
            clarification = (
                "What kind of cuisine or dish are you in the mood for, and do you have a budget or spice preference?"
            )
        elif _QUANTITY_ONLY_RE.match(text) and not has_cart_or_selection:
            clarification = (
                "Which dish would you like me to add or adjust? You don't have any items in your cart yet."
            )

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
    )
