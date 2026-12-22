"""Catalogue & menu discovery REST endpoints."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import AuthenticatedPrincipal, get_current_principal
from app.core.errors import AppError
from app.db.session import get_db
from app.schemas.catalogue import (
    DishOut,
    DishSearchResponse,
    MenuResponse,
    RestaurantOut,
    RestaurantSearchResponse,
)
from app.services import catalogue_service

router = APIRouter(prefix="/api", tags=["catalogue"])


def _safe_service_call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except ValueError as exc:
        raise AppError(status_code=422, code="VALIDATION_ERROR", message=str(exc)) from exc


@router.get("/restaurants", response_model=RestaurantSearchResponse, status_code=status.HTTP_200_OK)
def list_restaurants(
    city: str | None = Query(default=None),
    q: str | None = Query(default=None),
    cuisine: str | None = Query(default=None),
    min_rating: float | None = Query(default=None, ge=1.0, le=5.0),
    max_price_band: int | None = Query(default=None, ge=1, le=4),
    is_open: bool | None = Query(default=None),
    diet: str | None = Query(default=None),
    jain_only: bool | None = Query(default=None),
    exclude_allergens: list[str] | None = Query(default=None),
    dish_name: str | None = Query(default=None),
    max_price_rupees: int | None = Query(default=None, ge=1),
    max_spice_level: int | None = Query(default=None, ge=0, le=5),
    max_prep_minutes: int | None = Query(default=None, ge=1),
    max_eta_minutes: int | None = Query(default=None, ge=1),
    lat: float | None = Query(default=None, ge=-90.0, le=90.0),
    lng: float | None = Query(default=None, ge=-180.0, le=180.0),
    sort_by: Literal["rating", "price_band", "name"] = Query(default="rating"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_db),
) -> RestaurantSearchResponse:
    return _safe_service_call(
        catalogue_service.search_restaurants,
        session,
        city=city,
        query=q,
        cuisine=cuisine,
        min_rating=min_rating,
        max_price_band=max_price_band,
        is_open=is_open,
        diet=diet,
        jain_only=jain_only,
        exclude_allergens=exclude_allergens,
        dish_name=dish_name,
        max_price_paise=(max_price_rupees * 100 if max_price_rupees is not None else None),
        max_spice_level=max_spice_level,
        max_prep_minutes=max_prep_minutes,
        max_eta_minutes=max_eta_minutes,
        user_lat=lat,
        user_lng=lng,
        sort_by=sort_by,
        limit=limit,
        offset=offset,
    )


@router.get("/restaurants/{restaurant_id}", response_model=RestaurantOut, status_code=status.HTTP_200_OK)
def get_restaurant_detail(
    restaurant_id: str,
    session: Session = Depends(get_db),
) -> RestaurantOut:
    return catalogue_service.get_restaurant(session, restaurant_id)


@router.get("/restaurants/{restaurant_id}/menu", response_model=MenuResponse, status_code=status.HTTP_200_OK)
def get_restaurant_menu(
    restaurant_id: str,
    diet: str | None = Query(default=None),
    jain_only: bool | None = Query(default=None),
    exclude_allergens: list[str] | None = Query(default=None),
    dish_name: str | None = Query(default=None),
    min_price_rupees: int | None = Query(default=None, ge=1),
    max_price_rupees: int | None = Query(default=None, ge=1),
    min_spice_level: int | None = Query(default=None, ge=0, le=5),
    max_spice_level: int | None = Query(default=None, ge=0, le=5),
    max_prep_minutes: int | None = Query(default=None, ge=1),
    min_rating: float | None = Query(default=None, ge=1.0, le=5.0),
    sort_by: Literal["rating", "price_asc", "price_desc", "prep_minutes"] = Query(default="rating"),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_db),
) -> MenuResponse:
    return _safe_service_call(
        catalogue_service.get_menu,
        session,
        restaurant_id,
        diet=diet,
        jain_only=jain_only,
        exclude_allergens=exclude_allergens,
        dish_name=dish_name,
        min_price_paise=(min_price_rupees * 100 if min_price_rupees is not None else None),
        max_price_paise=(max_price_rupees * 100 if max_price_rupees is not None else None),
        min_spice_level=min_spice_level,
        max_spice_level=max_spice_level,
        max_prep_minutes=max_prep_minutes,
        min_rating=min_rating,
        sort_by=sort_by,
        limit=limit,
        offset=offset,
    )


@router.get("/dishes", response_model=DishSearchResponse, status_code=status.HTTP_200_OK)
def list_dishes(
    city: str | None = Query(default=None),
    cuisine: str | None = Query(default=None),
    is_open: bool | None = Query(default=None),
    diet: str | None = Query(default=None),
    jain_only: bool | None = Query(default=None),
    exclude_allergens: list[str] | None = Query(default=None),
    dish_name: str | None = Query(default=None),
    min_price_rupees: int | None = Query(default=None, ge=1),
    max_price_rupees: int | None = Query(default=None, ge=1),
    min_spice_level: int | None = Query(default=None, ge=0, le=5),
    max_spice_level: int | None = Query(default=None, ge=0, le=5),
    max_prep_minutes: int | None = Query(default=None, ge=1),
    min_rating: float | None = Query(default=None, ge=1.0, le=5.0),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_db),
) -> DishSearchResponse:
    return _safe_service_call(
        catalogue_service.search_dishes,
        session,
        city=city,
        cuisine=cuisine,
        is_open=is_open,
        diet=diet,
        jain_only=jain_only,
        exclude_allergens=exclude_allergens,
        dish_name=dish_name,
        min_price_paise=(min_price_rupees * 100 if min_price_rupees is not None else None),
        max_price_paise=(max_price_rupees * 100 if max_price_rupees is not None else None),
        min_spice_level=min_spice_level,
        max_spice_level=max_spice_level,
        max_prep_minutes=max_prep_minutes,
        min_rating=min_rating,
        limit=limit,
        offset=offset,
    )


@router.get("/dishes/{dish_id}", response_model=DishOut, status_code=status.HTTP_200_OK)
def get_dish_detail(
    dish_id: str,
    session: Session = Depends(get_db),
) -> DishOut:
    return catalogue_service.get_dish(session, dish_id)
