"""Comprehensive 30+ case NLU regression suite (English, Hindi, Hinglish, Telugu-English)."""

from __future__ import annotations

import pytest

from app.agent.intent import extract_turn_intent


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Under three hundred rupees", {"max_total_rupees": 300}),
        ("Within half an hour", {"max_eta_minutes": 30, "max_total_rupees": None}),
        ("Under ₹300 within 30 minutes", {"max_total_rupees": 300, "max_eta_minutes": 30}),
        ("Two plates of paneer tikka", {"quantity_requested": 2}),
        ("Make it two", {"primary_intent": "modify_quantity", "quantity_requested": 2}),
        ("Actually, make it three", {"primary_intent": "modify_quantity", "quantity_requested": 3}),
        ("Not too spicy", {"max_spice_level": 2}),
        ("Something spicy", {"min_spice_level": 3}),
        ("No peanuts or dairy", {"extra_allergens": ["peanut", "dairy"]}),
        ("Allergic to tree nuts and soy", {"extra_allergens": ["tree_nut", "soy"]}),
        ("Gluten free jain food", {"extra_allergens": ["gluten"], "requested_diet": "jain"}),
        ("Do not order yet", {"negated_order_placement": True, "is_conversational_approval": False}),
        ("Don't cancel my order", {"explicit_cancel_order": False}),
        ("Do not clear my cart", {"explicit_clear_cart": False}),
        ("How do I cancel an order?", {"explicit_cancel_order": False}),
        ("Cancel my order ord_abc123", {"explicit_cancel_order": True, "cancel_order_id": "ord_abc123"}),
        ("Open my profile", {"primary_intent": "navigate", "navigation_target": "profile", "navigation_route": "/profile"}),
        ("Open my cart", {"primary_intent": "navigate", "navigation_target": "cart", "navigation_route": "/genie"}),
        ("Browse restaurants", {"primary_intent": "navigate", "navigation_target": "restaurants", "navigation_route": "/restaurants"}),
        ("Open my addresses", {"primary_intent": "navigate", "navigation_target": "addresses", "navigation_route": "/profile"}),
        ("Open my preferences", {"primary_intent": "navigate", "navigation_target": "preferences", "navigation_route": "/profile"}),
        # Hinglish & Hindi
        ("Hey Genie, mujhe kuch spicy chahiye", {"detected_language": "hinglish", "min_spice_level": 3}),
        ("300 rupaye ke andar veg food dikhao", {"detected_language": "hinglish", "max_total_rupees": 300, "requested_diet": "veg"}),
        ("Isko do kar do", {"detected_language": "hinglish", "primary_intent": "modify_quantity", "quantity_requested": 2}),
        ("Mera order kahan hai?", {"detected_language": "hinglish", "primary_intent": "track_order", "navigation_target": "orders"}),
        ("Kam teekha khana dikhao", {"detected_language": "hinglish", "max_spice_level": 2}),
        ("Abhi order mat karo", {"detected_language": "hinglish", "negated_order_placement": True}),
        ("मुझे शाकाहारी खाना चाहिए", {"detected_language": "hi", "requested_diet": "veg"}),
        # Telugu-English & Telugu
        ("Hey Genie, naaku biryani kavali", {"detected_language": "te_en"}),
        ("300 lopala vegetarian food chupinchu", {"detected_language": "te_en", "max_total_rupees": 300, "requested_diet": "veg"}),
        ("Quantity rendu cheyyi", {"detected_language": "te_en", "primary_intent": "modify_quantity", "quantity_requested": 2}),
        ("Na order ekkada undi?", {"detected_language": "te_en", "primary_intent": "track_order", "navigation_target": "orders"}),
        ("Takkuva karam food kavali", {"detected_language": "te_en", "max_spice_level": 2}),
        ("నాకు జైన్ ఫుడ్ కావాలి", {"detected_language": "te", "requested_diet": "jain"}),
    ],
)
def test_multilingual_nlu_extraction(text: str, expected: dict) -> None:
    res = extract_turn_intent(
        text,
        has_cart_or_selection=True,
        has_pending_confirmation=True,
        active_cancellable_order_count=1,
    )
    for key, val in expected.items():
        assert getattr(res, key) == val, f"{text!r}: expected {key}={val!r}, got {getattr(res, key)!r}"


def test_nlu_ambiguity_and_unknown_allergen_clarification() -> None:
    for phrase in (
        "I want something nice",
        "Can you suggest something nice?",
        "Get me something good",
        "I feel like eating something",
        "I want some food",
    ):
        ambig = extract_turn_intent(phrase, has_cart_or_selection=False, has_pending_confirmation=False)
        assert ambig.clarification_needed is not None, f"Expected clarification for {phrase!r}"

    specific = extract_turn_intent(
        "I want something nice and spicy under ₹300",
        has_cart_or_selection=False,
        has_pending_confirmation=False,
    )
    assert specific.clarification_needed is None
    assert specific.min_spice_level == 3
    assert specific.max_total_rupees == 300

    empty_qty = extract_turn_intent("Make it two", has_cart_or_selection=False, has_pending_confirmation=False)
    assert empty_qty.clarification_needed is not None

    unk = extract_turn_intent("Allergic to sesame", has_cart_or_selection=True, has_pending_confirmation=False)
    assert unk.unknown_allergens == ["sesame"]
    assert unk.clarification_needed is not None
