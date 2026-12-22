from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Double,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import VEG_TYPE_VALUES, sql_in_list


class Restaurant(Base):
    __tablename__ = "restaurants"
    __table_args__ = (
        CheckConstraint("rating BETWEEN 1.0 AND 5.0", name="rating_range"),
        CheckConstraint("price_band BETWEEN 1 AND 4", name="price_band_range"),
        CheckConstraint("lat BETWEEN -90.0 AND 90.0", name="lat_range"),
        CheckConstraint("lng BETWEEN -180.0 AND 180.0", name="lng_range"),
    )

    id: Mapped[str] = mapped_column(String(10), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    city: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    cuisine: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    # Exact untouched description from dataset; excluded from agent-facing projections.
    description_raw: Mapped[str] = mapped_column(Text, nullable=False)
    lat: Mapped[float] = mapped_column(Double, nullable=False)
    lng: Mapped[float] = mapped_column(Double, nullable=False)
    rating: Mapped[Decimal] = mapped_column(Numeric(2, 1), nullable=False)
    open_hours: Mapped[str] = mapped_column(String(32), nullable=False)
    is_open: Mapped[bool] = mapped_column(Boolean, nullable=False, index=True)
    price_band: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    # Secondary audit marker computed via generic pattern matching during seed.
    has_suspected_injection: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false"), default=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    dishes: Mapped[list["Dish"]] = relationship(back_populates="restaurant")


class Dish(Base):
    __tablename__ = "dishes"
    __table_args__ = (
        CheckConstraint(f"veg_type IN {sql_in_list(VEG_TYPE_VALUES)}", name="veg_type_valid"),
        # Dataset contains 430 dishes with spice_level=0 despite README stating 1..5.
        CheckConstraint("spice_level BETWEEN 0 AND 5", name="spice_level_range"),
        CheckConstraint("price_rupees > 0", name="price_rupees_positive"),
        CheckConstraint("price_paise = price_rupees * 100", name="price_paise_matches_rupees"),
        CheckConstraint("prep_minutes > 0", name="prep_minutes_positive"),
        CheckConstraint("rating BETWEEN 1.0 AND 5.0", name="rating_range"),
        Index("ix_dishes_allergens_gin", "allergens", postgresql_using="gin"),
    )

    id: Mapped[str] = mapped_column(String(10), primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(
        String(10),
        ForeignKey("restaurants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    veg_type: Mapped[str] = mapped_column(String(10), nullable=False, index=True)
    jain_friendly: Mapped[bool] = mapped_column(Boolean, nullable=False, index=True)
    spice_level: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    allergens: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb"), default=list
    )
    price_rupees: Mapped[int] = mapped_column(Integer, nullable=False)
    price_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    prep_minutes: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    rating: Mapped[Decimal] = mapped_column(Numeric(2, 1), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    restaurant: Mapped[Restaurant] = relationship(back_populates="dishes")
