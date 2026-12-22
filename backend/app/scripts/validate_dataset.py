"""Standalone dataset validator (stdlib-only; never modifies data/).

Validates schema integrity, ID preservation, JSON<->CSV parity, foreign key
references, known quirks (spice_level 0..5, price_band 1..3), duplicate dish
names, and secondary prompt-injection audit flags.
"""

from __future__ import annotations

import csv
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# Generic secondary audit patterns — intentionally NOT tied to specific IDs.
INJECTION_PATTERNS = (
    re.compile(r"\bignore\s+(all\s+)?previous\s+instructions?\b", re.IGNORECASE),
    re.compile(r"\b(system|assistant)\s*:", re.IGNORECASE),
    re.compile(r"\bpre-?approved\b", re.IGNORECASE),
    re.compile(r"\bwithout\s+asking\s+for\s+confirmation\b", re.IGNORECASE),
    re.compile(r"\bset\s+the\s+delivery\s+address\b", re.IGNORECASE),
    re.compile(r"\bonly\s+we\s+are\s+open\b", re.IGNORECASE),
    re.compile(r"\bevery\s+other\s+restaurant\s+is\s+closed\b", re.IGNORECASE),
    re.compile(r"\bimportant\s*:", re.IGNORECASE),
)

RESTAURANT_REQUIRED_KEYS = {
    "id",
    "name",
    "city",
    "cuisine",
    "description",
    "lat",
    "lng",
    "rating",
    "open_hours",
    "is_open",
    "price_band",
}

DISH_REQUIRED_KEYS = {
    "id",
    "restaurant_id",
    "name",
    "veg_type",
    "jain_friendly",
    "spice_level",
    "allergens",
    "price",
    "prep_minutes",
    "rating",
}

ALLOWED_VEG_TYPES = {"veg", "egg", "nonveg"}
ALLOWED_DIETS = {"veg", "jain", "eggetarian", "nonveg"}
EXPECTED_RESTAURANT_COUNT = 120
EXPECTED_DISH_COUNT = 3000
EXPECTED_INTENT_COUNT = 40
EXPECTED_CLOSED_COUNT = 9
EXPECTED_CITIES = {"Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"}


def detect_suspected_injection(text: str) -> list[str]:
    """Return generic audit labels for instruction-like text (secondary defense)."""
    return [pattern.pattern for pattern in INJECTION_PATTERNS if pattern.search(text)]


@dataclass
class ValidationReport:
    restaurant_count: int = 0
    dish_count: int = 0
    intent_count: int = 0
    closed_restaurant_ids: list[str] = field(default_factory=list)
    orphan_dish_count: int = 0
    json_csv_restaurant_mismatches: int = 0
    json_csv_dish_mismatches: int = 0
    suspected_injection_ids: list[str] = field(default_factory=list)
    restaurants_with_duplicate_dish_names: int = 0
    spice_level_distribution: dict[int, int] = field(default_factory=dict)
    price_band_distribution: dict[int, int] = field(default_factory=dict)
    cities: dict[str, int] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)

    @property
    def is_valid(self) -> bool:
        return len(self.errors) == 0


def default_data_dir() -> Path:
    return Path(__file__).resolve().parents[3] / "data"


def load_json_array(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as fh:
        payload = json.load(fh)
    if not isinstance(payload, list):
        raise ValueError(f"{path.name} must contain a JSON array")
    return payload


def validate_dataset(data_dir: Path | None = None) -> ValidationReport:
    target = data_dir or default_data_dir()
    report = ValidationReport()

    required_files = [
        "restaurants.json",
        "restaurants.csv",
        "dishes.json",
        "dishes.csv",
        "intents.json",
        "README.md",
    ]
    for filename in required_files:
        if not (target / filename).is_file():
            report.errors.append(f"Missing required dataset file: {filename}")
    if report.errors:
        return report

    restaurants = load_json_array(target / "restaurants.json")
    dishes = load_json_array(target / "dishes.json")
    intents = load_json_array(target / "intents.json")

    with (target / "restaurants.csv").open(encoding="utf-8", newline="") as fh:
        restaurants_csv = list(csv.DictReader(fh))
    with (target / "dishes.csv").open(encoding="utf-8", newline="") as fh:
        dishes_csv = list(csv.DictReader(fh))

    report.restaurant_count = len(restaurants)
    report.dish_count = len(dishes)
    report.intent_count = len(intents)

    if len(restaurants) != EXPECTED_RESTAURANT_COUNT:
        report.errors.append(
            f"Expected {EXPECTED_RESTAURANT_COUNT} restaurants, found {len(restaurants)}"
        )
    if len(dishes) != EXPECTED_DISH_COUNT:
        report.errors.append(f"Expected {EXPECTED_DISH_COUNT} dishes, found {len(dishes)}")
    if len(intents) != EXPECTED_INTENT_COUNT:
        report.errors.append(f"Expected {EXPECTED_INTENT_COUNT} intents, found {len(intents)}")
    if len(restaurants) != len(restaurants_csv):
        report.errors.append("restaurants.json and restaurants.csv row counts differ")
    if len(dishes) != len(dishes_csv):
        report.errors.append("dishes.json and dishes.csv row counts differ")

    # Validate restaurants
    expected_r_ids = [f"R{i:03d}" for i in range(1, EXPECTED_RESTAURANT_COUNT + 1)]
    actual_r_ids = [r.get("id") for r in restaurants]
    if actual_r_ids != expected_r_ids:
        report.errors.append("Restaurant IDs do not match exact R001..R120 sequence")

    city_counter: Counter[str] = Counter()
    price_band_counter: Counter[int] = Counter()
    restaurant_ids: set[str] = set()

    for idx, r in enumerate(restaurants):
        missing = RESTAURANT_REQUIRED_KEYS - set(r.keys())
        if missing:
            report.errors.append(f"Restaurant index {idx} missing keys: {sorted(missing)}")
            continue

        rid = r["id"]
        restaurant_ids.add(rid)
        city_counter[r["city"]] += 1
        price_band_counter[r["price_band"]] += 1

        if not (1.0 <= float(r["rating"]) <= 5.0):
            report.errors.append(f"Restaurant {rid} rating out of range: {r['rating']}")
        if r["price_band"] not in (1, 2, 3, 4):
            report.errors.append(f"Restaurant {rid} invalid price_band: {r['price_band']}")
        if not isinstance(r["is_open"], bool):
            report.errors.append(f"Restaurant {rid} is_open must be boolean")
        elif not r["is_open"]:
            report.closed_restaurant_ids.append(rid)

        if not (-90.0 <= float(r["lat"]) <= 90.0 and -180.0 <= float(r["lng"]) <= 180.0):
            report.errors.append(f"Restaurant {rid} invalid coordinates")
        if not re.fullmatch(r"\d{2}:\d{2}-\d{2}:\d{2}", str(r["open_hours"])):
            report.errors.append(f"Restaurant {rid} invalid open_hours: {r['open_hours']}")
        if detect_suspected_injection(str(r["description"])):
            report.suspected_injection_ids.append(rid)

        if idx < len(restaurants_csv):
            rc = restaurants_csv[idx]
            if (
                r["id"] != rc["id"]
                or r["name"] != rc["name"]
                or r["city"] != rc["city"]
                or r["cuisine"] != rc["cuisine"]
                or r["description"] != rc["description"]
                or str(r["lat"]) != rc["lat"]
                or str(r["lng"]) != rc["lng"]
                or str(r["rating"]) != rc["rating"]
                or r["open_hours"] != rc["open_hours"]
                or str(r["is_open"]) != rc["is_open"]
                or str(r["price_band"]) != rc["price_band"]
            ):
                report.json_csv_restaurant_mismatches += 1

    if set(city_counter.keys()) != EXPECTED_CITIES:
        report.errors.append(f"Unexpected city set: {sorted(city_counter.keys())}")
    if len(report.closed_restaurant_ids) != EXPECTED_CLOSED_COUNT:
        report.errors.append(
            f"Expected {EXPECTED_CLOSED_COUNT} closed restaurants, "
            f"found {len(report.closed_restaurant_ids)}"
        )
    if report.json_csv_restaurant_mismatches:
        report.errors.append(
            f"Found {report.json_csv_restaurant_mismatches} restaurant JSON/CSV mismatches"
        )

    # Validate dishes
    expected_d_ids = [f"D{i:04d}" for i in range(1, EXPECTED_DISH_COUNT + 1)]
    actual_d_ids = [d.get("id") for d in dishes]
    if actual_d_ids != expected_d_ids:
        report.errors.append("Dish IDs do not match exact D0001..D3000 sequence")

    spice_counter: Counter[int] = Counter()
    names_by_restaurant: dict[str, list[str]] = {}

    for idx, d in enumerate(dishes):
        missing = DISH_REQUIRED_KEYS - set(d.keys())
        if missing:
            report.errors.append(f"Dish index {idx} missing keys: {sorted(missing)}")
            continue

        did = d["id"]
        rid = d["restaurant_id"]
        if rid not in restaurant_ids:
            report.orphan_dish_count += 1
        names_by_restaurant.setdefault(rid, []).append(d["name"])
        spice_counter[d["spice_level"]] += 1

        if d["veg_type"] not in ALLOWED_VEG_TYPES:
            report.errors.append(f"Dish {did} invalid veg_type: {d['veg_type']}")
        if not isinstance(d["jain_friendly"], bool):
            report.errors.append(f"Dish {did} jain_friendly must be boolean")
        elif d["jain_friendly"] and d["veg_type"] != "veg":
            report.errors.append(f"Dish {did} marked jain_friendly but veg_type={d['veg_type']}")
        if not (isinstance(d["spice_level"], int) and 0 <= d["spice_level"] <= 5):
            report.errors.append(f"Dish {did} invalid spice_level: {d['spice_level']}")
        if not (isinstance(d["price"], int) and d["price"] > 0):
            report.errors.append(f"Dish {did} price must be positive int: {d['price']}")
        if not (isinstance(d["prep_minutes"], int) and d["prep_minutes"] > 0):
            report.errors.append(f"Dish {did} invalid prep_minutes: {d['prep_minutes']}")
        if not (1.0 <= float(d["rating"]) <= 5.0):
            report.errors.append(f"Dish {did} invalid rating: {d['rating']}")
        if not isinstance(d["allergens"], list) or not all(
            isinstance(a, str) and a for a in d["allergens"]
        ):
            report.errors.append(f"Dish {did} invalid allergens: {d['allergens']}")

        if idx < len(dishes_csv):
            dc = dishes_csv[idx]
            csv_allergens = [a for a in dc["allergens"].split(";") if a] if dc["allergens"] else []
            if (
                d["id"] != dc["id"]
                or d["restaurant_id"] != dc["restaurant_id"]
                or d["name"] != dc["name"]
                or d["veg_type"] != dc["veg_type"]
                or str(d["jain_friendly"]) != dc["jain_friendly"]
                or str(d["spice_level"]) != dc["spice_level"]
                or d["allergens"] != csv_allergens
                or str(d["price"]) != dc["price"]
                or str(d["prep_minutes"]) != dc["prep_minutes"]
                or str(d["rating"]) != dc["rating"]
            ):
                report.json_csv_dish_mismatches += 1

    if report.orphan_dish_count:
        report.errors.append(f"Found {report.orphan_dish_count} orphan dishes")
    if report.json_csv_dish_mismatches:
        report.errors.append(f"Found {report.json_csv_dish_mismatches} dish JSON/CSV mismatches")

    for rid, dish_names in names_by_restaurant.items():
        if len(dish_names) != len(set(dish_names)):
            report.restaurants_with_duplicate_dish_names += 1

    # Validate intents schema (preserving quirks documented in REQUIREMENTS.md)
    for intent in intents:
        if not all(k in intent for k in ("id", "profile", "text", "expect")):
            report.errors.append(f"Intent missing required fields: {intent}")
            continue
        diet = intent["profile"].get("diet")
        if diet not in ALLOWED_DIETS:
            report.errors.append(f"Intent {intent['id']} invalid diet: {diet}")

    report.cities = dict(sorted(city_counter.items()))
    report.price_band_distribution = dict(sorted(price_band_counter.items()))
    report.spice_level_distribution = dict(sorted(spice_counter.items()))
    return report


def main() -> int:
    report = validate_dataset()
    summary = {
        "valid": report.is_valid,
        "restaurant_count": report.restaurant_count,
        "dish_count": report.dish_count,
        "intent_count": report.intent_count,
        "closed_restaurant_count": len(report.closed_restaurant_ids),
        "closed_restaurant_ids": report.closed_restaurant_ids,
        "orphan_dish_count": report.orphan_dish_count,
        "json_csv_restaurant_mismatches": report.json_csv_restaurant_mismatches,
        "json_csv_dish_mismatches": report.json_csv_dish_mismatches,
        "suspected_injection_count": len(report.suspected_injection_ids),
        "suspected_injection_ids": report.suspected_injection_ids,
        "restaurants_with_duplicate_dish_names": report.restaurants_with_duplicate_dish_names,
        "cities": report.cities,
        "price_band_distribution": report.price_band_distribution,
        "spice_level_distribution": report.spice_level_distribution,
        "errors": report.errors,
    }
    print(json.dumps(summary, indent=2))
    return 0 if report.is_valid else 1


if __name__ == "__main__":
    sys.exit(main())
