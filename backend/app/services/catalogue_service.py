"""Shared catalogue & menu search services with hard safety filters before ranking."""

from __future__ import annotations

from typing import Literal

from sqlalchemy import Select, and_, case, exists, func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.normalization import normalize_allergens, normalize_city, normalize_diet
from app.guardrails.projection import project_dish_dict, project_restaurant_dict
from app.models.catalogue import Dish, Restaurant
from app.schemas.catalogue import (
    DishOut,
    DishSearchResponse,
    MenuResponse,
    RestaurantOut,
    RestaurantSearchResponse,
)
from app.services.eta_service import estimate_travel_minutes


_DISH_TOKEN_ALIASES: dict[str, tuple[str, ...]] = {
    "biriyani": ("biryani",),
    "briyani": ("biryani",),
    "biryani": ("biryani",),
    "dosai": ("dosa",),
    "dosa": ("dosa",),
    "chana": ("chana", "chole"),
    "channa": ("chana", "chole"),
    "chole": ("chole", "chana"),
    "bhature": ("bhature", "bhatura"),
    "bhatura": ("bhature", "bhatura"),
    "parota": ("paratha", "parotta"),
    "parotta": ("paratha", "parotta"),
    "paratha": ("paratha", "parotta"),
    "pulao": ("pulao", "pulav"),
    "pulav": ("pulao", "pulav"),
    "panneer": ("paneer",),
    "idly": ("idli",),
    "wada": ("vada",),
    "kurma": ("korma", "kurma"),
    "korma": ("korma", "kurma"),
}


def _apply_dish_name_filter(stmt: Select, dish_name: str) -> Select:
    """Match exact, partial, token-reordered (e.g. 'butter paneer'), and Indian spelling variants."""
    cleaned = " ".join(dish_name.strip().lower().split())
    if not cleaned:
        return stmt
    tokens = [t for t in cleaned.split(" ") if t and t not in {"with", "and", "in", "of", "the"}]
    if not tokens:
        return stmt.where(Dish.name.ilike(f"%{cleaned}%"))

    token_clauses = []
    for tok in tokens:
        variants = _DISH_TOKEN_ALIASES.get(tok, (tok,))
        if len(variants) == 1:
            token_clauses.append(Dish.name.ilike(f"%{variants[0]}%"))
        else:
            token_clauses.append(or_(*(Dish.name.ilike(f"%{v}%") for v in variants)))

    if len(token_clauses) == 1:
        return stmt.where(token_clauses[0])
    return stmt.where(or_(Dish.name.ilike(f"%{cleaned}%"), and_(*token_clauses)))


def _apply_dish_safety_filters(
    stmt: Select,
    *,
    diet: str | None,
    jain_only: bool | None,
    exclude_allergens: list[str] | None,
    dish_name: str | None,
    max_price_paise: int | None,
    min_price_paise: int | None,
    max_spice_level: int | None,
    min_spice_level: int | None,
    max_prep_minutes: int | None,
    min_dish_rating: float | None,
) -> Select:
    if diet is not None:
        canonical_diet = normalize_diet(diet)
        if canonical_diet == "jain":
            stmt = stmt.where(Dish.veg_type == "veg", Dish.jain_friendly.is_(True))
        elif canonical_diet == "veg":
            stmt = stmt.where(Dish.veg_type == "veg")
        elif canonical_diet == "eggetarian":
            stmt = stmt.where(Dish.veg_type.in_(("veg", "egg")))
        # nonveg allows veg, egg, nonveg

    if jain_only is True:
        stmt = stmt.where(Dish.veg_type == "veg", Dish.jain_friendly.is_(True))

    if exclude_allergens:
        for allergen in normalize_allergens(exclude_allergens):
            stmt = stmt.where(~Dish.allergens.contains([allergen]))

    if dish_name:
        stmt = _apply_dish_name_filter(stmt, dish_name)

    if min_price_paise is not None:
        stmt = stmt.where(Dish.price_paise >= min_price_paise)
    if max_price_paise is not None:
        stmt = stmt.where(Dish.price_paise <= max_price_paise)
    if min_spice_level is not None:
        stmt = stmt.where(Dish.spice_level >= min_spice_level)
    if max_spice_level is not None:
        stmt = stmt.where(Dish.spice_level <= max_spice_level)
    if max_prep_minutes is not None:
        stmt = stmt.where(Dish.prep_minutes <= max_prep_minutes)
    if min_dish_rating is not None:
        stmt = stmt.where(Dish.rating >= min_dish_rating)

    return stmt


def search_restaurants(
    session: Session,
    *,
    city: str | None = None,
    query: str | None = None,
    cuisine: str | None = None,
    min_rating: float | None = None,
    max_price_band: int | None = None,
    is_open: bool | None = None,
    diet: str | None = None,
    jain_only: bool | None = None,
    exclude_allergens: list[str] | None = None,
    dish_name: str | None = None,
    max_price_paise: int | None = None,
    max_spice_level: int | None = None,
    max_prep_minutes: int | None = None,
    max_eta_minutes: int | None = None,
    user_lat: float | None = None,
    user_lng: float | None = None,
    preferred_cuisines: list[str] | None = None,
    sort_by: Literal["rating", "price_band", "name"] = "rating",
    limit: int = 20,
    offset: int = 0,
) -> RestaurantSearchResponse:
    """Search restaurants with hard safety filters applied before deterministic ranking."""
    stmt = select(Restaurant)

    if city is not None and city.strip():
        stmt = stmt.where(Restaurant.city == normalize_city(city))
    if query and query.strip():
        q = f"%{query.strip()}%"
        stmt = stmt.where(or_(Restaurant.name.ilike(q), Restaurant.cuisine.ilike(q)))
    if cuisine and cuisine.strip():
        stmt = stmt.where(Restaurant.cuisine.ilike(f"%{cuisine.strip()}%"))
    if min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= min_rating)
    if max_price_band is not None:
        stmt = stmt.where(Restaurant.price_band <= max_price_band)
    if is_open is not None:
        stmt = stmt.where(Restaurant.is_open.is_(is_open))

    # If any dish-level safety/catalogue filter is given, require at least one matching safe dish.
    has_dish_filter = any(
        v is not None
        for v in (
            diet,
            jain_only,
            dish_name,
            max_price_paise,
            max_spice_level,
            max_prep_minutes,
        )
    ) or bool(exclude_allergens)

    if has_dish_filter:
        dish_subq = select(Dish.id).where(Dish.restaurant_id == Restaurant.id)
        dish_subq = _apply_dish_safety_filters(
            dish_subq,
            diet=diet,
            jain_only=jain_only,
            exclude_allergens=exclude_allergens,
            dish_name=dish_name,
            max_price_paise=max_price_paise,
            min_price_paise=None,
            max_spice_level=max_spice_level,
            min_spice_level=None,
            max_prep_minutes=max_prep_minutes,
            min_dish_rating=None,
        )
        stmt = stmt.where(exists(dish_subq))

    if sort_by == "price_band":
        stmt = stmt.order_by(
            Restaurant.is_open.desc(),
            Restaurant.price_band.asc(),
            Restaurant.rating.desc(),
            Restaurant.id.asc(),
        )
    elif sort_by == "name":
        stmt = stmt.order_by(
            Restaurant.is_open.desc(),
            Restaurant.name.asc(),
            Restaurant.id.asc(),
        )
    else:
        stmt = stmt.order_by(
            Restaurant.is_open.desc(),
            Restaurant.rating.desc(),
            Restaurant.id.asc(),
        )

    restaurants = list(session.scalars(stmt).all())

    # Apply optional ETA filter deterministically when user coordinates are provided.
    projected: list[RestaurantOut] = []
    for rest in restaurants:
        eta_min: int | None = None
        dist_km: float | None = None
        if user_lat is not None and user_lng is not None:
            dist_dec, travel_min = estimate_travel_minutes(
                restaurant_lat=rest.lat,
                restaurant_lng=rest.lng,
                address_lat=user_lat,
                address_lng=user_lng,
            )
            min_prep = session.scalar(
                select(func.min(Dish.prep_minutes)).where(Dish.restaurant_id == rest.id)
            )
            eta_min = (int(min_prep or 15)) + travel_min
            dist_km = float(dist_dec)
            if max_eta_minutes is not None and eta_min > max_eta_minutes:
                continue
        projected.append(
            RestaurantOut(
                **project_restaurant_dict(
                    rest, estimated_eta_minutes=eta_min, distance_km=dist_km
                )
            )
        )

    # Bounded G2 preference ranking applied strictly AFTER all hard filters & only for default rating sort.
    if sort_by == "rating" and not (cuisine and cuisine.strip()) and preferred_cuisines:
        pref_set = {c.lower() for c in preferred_cuisines}
        projected.sort(
            key=lambda r: (
                not r.is_open,
                -(r.rating + (0.25 if r.cuisine.lower() in pref_set else 0.0)),
                r.id,
            )
        )

    total = len(projected)
    page = projected[offset : offset + limit]
    has_more = (offset + len(page)) < total
    return RestaurantSearchResponse(
        items=page,
        total=total,
        limit=limit,
        offset=offset,
        has_more=has_more,
        next_offset=(offset + len(page)) if has_more else None,
    )


def get_restaurant(session: Session, restaurant_id: str) -> RestaurantOut:
    rest = session.get(Restaurant, restaurant_id)
    if rest is None:
        raise AppError(
            status_code=404,
            code="RESTAURANT_NOT_FOUND",
            message=f"Restaurant '{restaurant_id}' not found.",
        )
    return RestaurantOut(**project_restaurant_dict(rest))


def get_menu(
    session: Session,
    restaurant_id: str,
    *,
    diet: str | None = None,
    jain_only: bool | None = None,
    exclude_allergens: list[str] | None = None,
    dish_name: str | None = None,
    min_price_paise: int | None = None,
    max_price_paise: int | None = None,
    min_spice_level: int | None = None,
    max_spice_level: int | None = None,
    max_prep_minutes: int | None = None,
    max_eta_minutes: int | None = None,
    user_lat: float | None = None,
    user_lng: float | None = None,
    min_rating: float | None = None,
    sort_by: Literal["rating", "price_asc", "price_desc", "prep_minutes"] = "rating",
    limit: int = 50,
    offset: int = 0,
) -> MenuResponse:
    """Return allowlisted restaurant summary and safety-filtered menu items."""
    rest = session.get(Restaurant, restaurant_id)
    if rest is None:
        raise AppError(
            status_code=404,
            code="RESTAURANT_NOT_FOUND",
            message=f"Restaurant '{restaurant_id}' not found.",
        )

    stmt = select(Dish).where(Dish.restaurant_id == restaurant_id)
    stmt = _apply_dish_safety_filters(
        stmt,
        diet=diet,
        jain_only=jain_only,
        exclude_allergens=exclude_allergens,
        dish_name=dish_name,
        max_price_paise=max_price_paise,
        min_price_paise=min_price_paise,
        max_spice_level=max_spice_level,
        min_spice_level=min_spice_level,
        max_prep_minutes=max_prep_minutes,
        min_dish_rating=min_rating,
    )

    if sort_by == "price_asc":
        stmt = stmt.order_by(Dish.price_paise.asc(), Dish.id.asc())
    elif sort_by == "price_desc":
        stmt = stmt.order_by(Dish.price_paise.desc(), Dish.id.asc())
    elif sort_by == "prep_minutes":
        stmt = stmt.order_by(Dish.prep_minutes.asc(), Dish.rating.desc(), Dish.id.asc())
    else:
        stmt = stmt.order_by(Dish.rating.desc(), Dish.price_paise.asc(), Dish.id.asc())

    total = int(session.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    dishes = list(session.scalars(stmt.offset(offset).limit(limit)).all())
    has_more = (offset + len(dishes)) < total

    return MenuResponse(
        restaurant=RestaurantOut(**project_restaurant_dict(rest)),
        items=[DishOut(**project_dish_dict(d)) for d in dishes],
        total=total,
        limit=limit,
        offset=offset,
        has_more=has_more,
        next_offset=(offset + len(dishes)) if has_more else None,
    )


def search_dishes(
    session: Session,
    *,
    city: str | None = None,
    cuisine: str | None = None,
    is_open: bool | None = None,
    diet: str | None = None,
    jain_only: bool | None = None,
    exclude_allergens: list[str] | None = None,
    dish_name: str | None = None,
    min_price_paise: int | None = None,
    max_price_paise: int | None = None,
    min_spice_level: int | None = None,
    max_spice_level: int | None = None,
    max_prep_minutes: int | None = None,
    max_eta_minutes: int | None = None,
    user_lat: float | None = None,
    user_lng: float | None = None,
    min_rating: float | None = None,
    preferred_cuisines: list[str] | None = None,
    preferred_dish_ids: list[str] | None = None,
    preferred_spice_level: int | None = None,
    limit: int = 20,
    offset: int = 0,
) -> DishSearchResponse:
    stmt = select(Dish).join(Restaurant, Dish.restaurant_id == Restaurant.id)

    if city and city.strip():
        stmt = stmt.where(Restaurant.city == normalize_city(city))
    if cuisine and cuisine.strip():
        stmt = stmt.where(Restaurant.cuisine.ilike(f"%{cuisine.strip()}%"))
    if is_open is not None:
        stmt = stmt.where(Restaurant.is_open.is_(is_open))

    stmt = _apply_dish_safety_filters(
        stmt,
        diet=diet,
        jain_only=jain_only,
        exclude_allergens=exclude_allergens,
        dish_name=dish_name,
        max_price_paise=max_price_paise,
        min_price_paise=min_price_paise,
        max_spice_level=max_spice_level,
        min_spice_level=min_spice_level,
        max_prep_minutes=max_prep_minutes,
        min_dish_rating=min_rating,
    )
    if dish_name and dish_name.strip():
        q_clean = " ".join(dish_name.strip().lower().split())
        exact_rank = case(
            (func.lower(Dish.name) == q_clean, 0),
            (func.lower(Dish.name).like(f"{q_clean}%"), 1),
            else_=2,
        )
        stmt = stmt.order_by(exact_rank.asc(), Dish.rating.desc(), Dish.price_paise.asc(), Dish.id.asc())
    else:
        stmt = stmt.order_by(Dish.rating.desc(), Dish.price_paise.asc(), Dish.id.asc())

    if (
        max_eta_minutes is not None and user_lat is not None and user_lng is not None
    ) or (
        not (cuisine and cuisine.strip())
        and (preferred_cuisines or preferred_dish_ids or preferred_spice_level is not None)
    ):
        all_rows = list(
            session.execute(
                select(Dish, Restaurant.cuisine, Restaurant.lat, Restaurant.lng)
                .join(Restaurant, Dish.restaurant_id == Restaurant.id)
                .where(Dish.id.in_(select(stmt.with_only_columns(Dish.id).subquery())))
            ).all()
        )
        if max_eta_minutes is not None and user_lat is not None and user_lng is not None:
            filtered_rows = []
            for dish_obj, rest_cuisine, r_lat, r_lng in all_rows:
                _, travel_min = estimate_travel_minutes(
                    restaurant_lat=r_lat,
                    restaurant_lng=r_lng,
                    address_lat=user_lat,
                    address_lng=user_lng,
                )
                if dish_obj.prep_minutes + travel_min <= max_eta_minutes:
                    filtered_rows.append((dish_obj, rest_cuisine, r_lat, r_lng))
            all_rows = filtered_rows

        pref_cuisines = {c.lower() for c in (preferred_cuisines or [])}
        pref_dishes = set(preferred_dish_ids or [])

        def _score(row: tuple[Dish, str, float, float]) -> tuple[float, int, str]:
            dish_obj, rest_cuisine, _r_lat, _r_lng = row
            boost = 0.0
            if not (cuisine and cuisine.strip()):
                if rest_cuisine.lower() in pref_cuisines:
                    boost += 0.25
                if dish_obj.id in pref_dishes:
                    boost += 0.20
                if (
                    preferred_spice_level is not None
                    and min_spice_level is None
                    and max_spice_level is None
                    and abs(dish_obj.spice_level - preferred_spice_level) <= 1
                ):
                    boost += 0.10
            return (-(float(dish_obj.rating) + boost), dish_obj.price_paise, dish_obj.id)

        all_rows.sort(key=_score)
        total = len(all_rows)
        page_dishes = [d for d, _, _, _ in all_rows[offset : offset + limit]]
        has_more = (offset + len(page_dishes)) < total
        return DishSearchResponse(
            items=[DishOut(**project_dish_dict(d)) for d in page_dishes],
            total=total,
            limit=limit,
            offset=offset,
            has_more=has_more,
            next_offset=(offset + len(page_dishes)) if has_more else None,
        )

    total = int(session.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    dishes = list(session.scalars(stmt.offset(offset).limit(limit)).all())
    has_more = (offset + len(dishes)) < total
    return DishSearchResponse(
        items=[DishOut(**project_dish_dict(d)) for d in dishes],
        total=total,
        limit=limit,
        offset=offset,
        has_more=has_more,
        next_offset=(offset + len(dishes)) if has_more else None,
    )


def get_dish(session: Session, dish_id: str) -> DishOut:
    dish = session.get(Dish, dish_id)
    if dish is None:
        raise AppError(
            status_code=404,
            code="DISH_NOT_FOUND",
            message=f"Dish '{dish_id}' not found.",
        )
    return DishOut(**project_dish_dict(dish))
