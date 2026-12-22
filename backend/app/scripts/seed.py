"""Transactional, repeatable, idempotent PostgreSQL 16 seed script.

Preserves all original restaurant/dish IDs, raw merchant descriptions,
integer rupee prices (alongside price_paise = price_rupees * 100), and
spice_level values (0..5). Re-running produces zero duplicates.
"""

from __future__ import annotations

import json
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_session_factory
from app.models.catalogue import Dish, Restaurant
from app.scripts.validate_dataset import (
    detect_suspected_injection,
    load_json_array,
    validate_dataset,
)


def seed_catalogue(session: Session, data_dir: Path) -> dict[str, Any]:
    """Validate and idempotently upsert restaurants and dishes inside caller transaction."""
    report = validate_dataset(data_dir)
    if not report.is_valid:
        raise ValueError(f"Dataset validation failed before seeding: {report.errors}")

    restaurants_raw = load_json_array(data_dir / "restaurants.json")
    dishes_raw = load_json_array(data_dir / "dishes.json")

    restaurant_rows = [
        {
            "id": r["id"],
            "name": r["name"],
            "city": r["city"],
            "cuisine": r["cuisine"],
            "description_raw": r["description"],
            "lat": float(r["lat"]),
            "lng": float(r["lng"]),
            "rating": Decimal(str(r["rating"])),
            "open_hours": r["open_hours"],
            "is_open": bool(r["is_open"]),
            "price_band": int(r["price_band"]),
            "has_suspected_injection": bool(detect_suspected_injection(r["description"])),
        }
        for r in restaurants_raw
    ]

    r_stmt = pg_insert(Restaurant).values(restaurant_rows)
    r_upsert = r_stmt.on_conflict_do_update(
        index_elements=[Restaurant.id],
        set_={
            "name": r_stmt.excluded.name,
            "city": r_stmt.excluded.city,
            "cuisine": r_stmt.excluded.cuisine,
            "description_raw": r_stmt.excluded.description_raw,
            "lat": r_stmt.excluded.lat,
            "lng": r_stmt.excluded.lng,
            "rating": r_stmt.excluded.rating,
            "open_hours": r_stmt.excluded.open_hours,
            "is_open": r_stmt.excluded.is_open,
            "price_band": r_stmt.excluded.price_band,
            "has_suspected_injection": r_stmt.excluded.has_suspected_injection,
        },
    )
    session.execute(r_upsert)

    dish_rows = [
        {
            "id": d["id"],
            "restaurant_id": d["restaurant_id"],
            "name": d["name"],
            "veg_type": d["veg_type"],
            "jain_friendly": bool(d["jain_friendly"]),
            "spice_level": int(d["spice_level"]),
            "allergens": [str(a).strip().lower() for a in d["allergens"]],
            "price_rupees": int(d["price"]),
            "price_paise": int(d["price"]) * 100,
            "prep_minutes": int(d["prep_minutes"]),
            "rating": Decimal(str(d["rating"])),
        }
        for d in dishes_raw
    ]

    # Batch upserts keep parameter counts safely below PostgreSQL limits.
    batch_size = 500
    for start in range(0, len(dish_rows), batch_size):
        batch = dish_rows[start : start + batch_size]
        d_stmt = pg_insert(Dish).values(batch)
        d_upsert = d_stmt.on_conflict_do_update(
            index_elements=[Dish.id],
            set_={
                "restaurant_id": d_stmt.excluded.restaurant_id,
                "name": d_stmt.excluded.name,
                "veg_type": d_stmt.excluded.veg_type,
                "jain_friendly": d_stmt.excluded.jain_friendly,
                "spice_level": d_stmt.excluded.spice_level,
                "allergens": d_stmt.excluded.allergens,
                "price_rupees": d_stmt.excluded.price_rupees,
                "price_paise": d_stmt.excluded.price_paise,
                "prep_minutes": d_stmt.excluded.prep_minutes,
                "rating": d_stmt.excluded.rating,
            },
        )
        session.execute(d_upsert)

    session.flush()

    restaurant_count = session.scalar(select(func.count()).select_from(Restaurant)) or 0
    dish_count = session.scalar(select(func.count()).select_from(Dish)) or 0
    closed_count = (
        session.scalar(
            select(func.count()).select_from(Restaurant).where(Restaurant.is_open.is_(False))
        )
        or 0
    )
    flagged_injection_count = (
        session.scalar(
            select(func.count())
            .select_from(Restaurant)
            .where(Restaurant.has_suspected_injection.is_(True))
        )
        or 0
    )

    return {
        "restaurants": restaurant_count,
        "dishes": dish_count,
        "closed_restaurants": closed_count,
        "flagged_suspected_injections": flagged_injection_count,
    }


def main() -> int:
    settings = get_settings()
    session_factory = get_session_factory()
    with session_factory() as session:
        with session.begin():
            summary = seed_catalogue(session, settings.data_dir)
    print(json.dumps({"status": "seeded", **summary}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
