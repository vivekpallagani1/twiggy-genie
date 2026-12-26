"use client";

import React, { Suspense, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { ArrowLeft, Clock, Flame, Plus, Minus, ShoppingBag, Star } from "lucide-react";
import { useAuth } from "@/components/AuthProvider";
import { FoodImage } from "@/components/FoodImage";
import { AlertBanner, Badge, Button, Card, DietBadge, Spinner } from "@/components/ui";
import { ApiClientError, api } from "@/lib/api";
import { resolveDishImage, resolveRestaurantCover } from "@/lib/foodImages";
import { formatAllergen, formatRupees } from "@/lib/format";
import type { DishOut, RestaurantOut } from "@/lib/types";

function isDishCompatibleWithUser(
  dish: DishOut,
  userDiet?: string,
  userAllergens?: string[],
): { ok: boolean; reason?: string } {
  if (userDiet === "veg" && dish.veg_type !== "veg") {
    return { ok: false, reason: "Restricted by your Vegetarian profile" };
  }
  if (userDiet === "jain" && (dish.veg_type !== "veg" || !dish.jain_friendly)) {
    return { ok: false, reason: "Not Jain-friendly" };
  }
  if (userDiet === "eggetarian" && dish.veg_type === "nonveg") {
    return { ok: false, reason: "Restricted by your Eggetarian profile" };
  }
  if (userAllergens && userAllergens.length > 0) {
    const hit = dish.allergens.find((a) => userAllergens.includes(a));
    if (hit) {
      return { ok: false, reason: `Contains allergen: ${formatAllergen(hit)}` };
    }
  }
  return { ok: true };
}

export default function RestaurantMenuPage() {
  return (
    <Suspense
      fallback={
        <div className="max-w-6xl w-full mx-auto px-4 sm:px-6 py-8">
          <Spinner label="Loading menu..." />
        </div>
      }
    >
      <RestaurantMenuPageContent />
    </Suspense>
  );
}

function RestaurantMenuPageContent() {
  const params = useParams<{ id: string }>();
  const restaurantId = params.id;
  const router = useRouter();
  const searchParams = useSearchParams();
  const highlightedDishId = searchParams.get("dish");
  const { user } = useAuth();

  const [restaurant, setRestaurant] = useState<RestaurantOut | null>(null);
  const [dishes, setDishes] = useState<DishOut[]>([]);
  const [quantities, setQuantities] = useState<Record<string, number>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [cartNotice, setCartNotice] = useState<string | null>(null);
  const [addingId, setAddingId] = useState<string | null>(null);
  const [conflictPrompt, setConflictPrompt] = useState<string | null>(null);
  const [flyingThumb, setFlyingThumb] = useState<{ src: string | null; key: number } | null>(null);
  const [cartBadgeCount, setCartBadgeCount] = useState<number>(0);

  const loadMenu = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getMenu(restaurantId, { limit: 100 });
      setRestaurant(res.restaurant);
      setDishes(res.items);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Could not load restaurant menu.");
    } finally {
      setLoading(false);
    }
  }, [restaurantId]);

  useEffect(() => {
    void loadMenu();
  }, [loadMenu]);

  useEffect(() => {
    if (!highlightedDishId || loading || dishes.length === 0) return;
    const el = document.getElementById(`dish-${highlightedDishId}`);
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }, [highlightedDishId, loading, dishes.length]);

  function getQty(dishId: string): number {
    return quantities[dishId] ?? 1;
  }

  function setQty(dishId: string, next: number) {
    setQuantities((prev) => ({ ...prev, [dishId]: Math.max(1, Math.min(20, next)) }));
  }

  async function handleAddToCart(dish: DishOut) {
    if (!user) {
      router.push(`/login?next=/restaurants/${restaurantId}`);
      return;
    }
    setAddingId(dish.id);
    setError(null);
    setCartNotice(null);
    setConflictPrompt(null);
    try {
      const qty = getQty(dish.id);
      const updatedCart = await api.addToCart({ dish_id: dish.id, quantity: qty });
      const totalItems = updatedCart.items.reduce((acc, i) => acc + i.quantity, 0);
      setCartBadgeCount(totalItems);
      setCartNotice(`Added ${qty} × ${dish.name} to your cart.`);
      const img = resolveDishImage(dish.name, dish.veg_type);
      setFlyingThumb({ src: img.src, key: Date.now() });
      setTimeout(() => setFlyingThumb(null), 650);
    } catch (err) {
      if (err instanceof ApiClientError && err.code === "RESTAURANT_CONFLICT") {
        setConflictPrompt(err.message);
      } else {
        setError(err instanceof ApiClientError ? err.message : "Could not add dish to cart.");
      }
    } finally {
      setAddingId(null);
    }
  }

  async function handleClearCartForConflict() {
    setError(null);
    try {
      await api.clearCart();
      setConflictPrompt(null);
      setCartNotice("Previous cart cleared. You can now add dishes from this restaurant.");
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Could not clear cart.");
    }
  }

  return (
    <div className="max-w-6xl w-full mx-auto px-4 sm:px-6 py-8 space-y-6">
      <div className="flex items-center justify-between gap-3">
        <Link
          href="/restaurants"
          className="inline-flex items-center gap-1.5 text-base font-medium text-brand-muted hover:text-brand-ink"
        >
          <ArrowLeft className="w-4 h-4" aria-hidden="true" />
          Back to restaurants
        </Link>
        <Link href="/genie">
          <Button size="md" variant="secondary">
            <ShoppingBag className="w-4 h-4" aria-hidden="true" />
            Open Genie &amp; Cart
            {cartBadgeCount > 0 && (
              <Badge tone="orange" className="ml-1 animate-pop-in">
                {cartBadgeCount}
              </Badge>
            )}
          </Button>
        </Link>
      </div>

      {flyingThumb && (
        <div
          key={flyingThumb.key}
          aria-hidden="true"
          className="fixed bottom-10 right-1/2 z-50 pointer-events-none transition-all duration-500 ease-in-out translate-x-[35vw] -translate-y-[65vh] scale-50 opacity-0 animate-pop-in"
        >
          <FoodImage
            src={flyingThumb.src}
            alt=""
            className="w-14 h-14 rounded-full border-2 border-brand-orange shadow-glow"
          />
        </div>
      )}

      {loading ? (
        <div className="py-12 flex justify-center">
          <Spinner label="Loading menu..." />
        </div>
      ) : restaurant ? (
        <>
          <Card className="overflow-hidden">
            <div className="grid md:grid-cols-12 items-center">
              <div className="md:col-span-4 h-44 md:h-full bg-brand-orange-soft">
                <FoodImage
                  src={resolveRestaurantCover(restaurant.id, restaurant.name, restaurant.cuisine).src}
                  alt={resolveRestaurantCover(restaurant.id, restaurant.name, restaurant.cuisine).alt}
                  priority
                  className="w-full h-full"
                />
              </div>
              <div className="md:col-span-8 p-6 space-y-3">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="flex items-center gap-2.5 flex-wrap">
                      <h1 className="text-[28px] sm:text-[34px] font-bold text-brand-ink leading-tight">
                        {restaurant.name}
                      </h1>
                      {restaurant.is_open ? (
                        <Badge tone="green">Open</Badge>
                      ) : (
                        <Badge tone="red">Closed</Badge>
                      )}
                    </div>
                    <p className="text-base text-brand-muted mt-1">
                      {restaurant.cuisine} • {restaurant.city} • Hours: {restaurant.open_hours}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <Badge tone="amber" className="font-semibold">
                      <Star className="w-3.5 h-3.5 fill-amber-500 text-amber-500" aria-hidden="true" />
                      {restaurant.rating.toFixed(1)}
                    </Badge>
                    {restaurant.estimated_eta_minutes != null && (
                      <Badge tone="orange">
                        <Clock className="w-3.5 h-3.5" aria-hidden="true" />
                        ~{restaurant.estimated_eta_minutes} min (sim)
                      </Badge>
                    )}
                  </div>
                </div>
                {!restaurant.is_open && (
                  <AlertBanner
                    tone="warning"
                    message="This restaurant is currently closed. Ordering actions are disabled."
                  />
                )}
              </div>
            </div>
          </Card>

          {error && <AlertBanner tone="error" message={error} />}
          {cartNotice && (
            <AlertBanner
              tone="success"
              message={cartNotice}
              action={
                <Link href="/genie">
                  <Button size="sm" variant="outline">
                    Go to Cart
                  </Button>
                </Link>
              }
            />
          )}
          {conflictPrompt && (
            <AlertBanner
              tone="warning"
              title="Cart contains items from another restaurant"
              message={conflictPrompt}
              action={
                <Button size="sm" variant="danger" onClick={handleClearCartForConflict}>
                  Clear Existing Cart
                </Button>
              }
            />
          )}

          <p className="text-xs text-brand-muted">
            Dish photos are illustrative category visuals. Dietary tags and allergens come directly
            from authoritative restaurant menu records.
          </p>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
            {dishes.map((dish) => {
              const compat = isDishCompatibleWithUser(
                dish,
                user?.diet,
                user?.allergens,
              );
              const disabled = !restaurant.is_open || !compat.ok || addingId === dish.id;
              const dishImg = resolveDishImage(dish.name, dish.veg_type);
              const isHighlighted = highlightedDishId === dish.id;
              return (
                <Card
                  key={dish.id}
                  id={`dish-${dish.id}`}
                  className={`group p-5 flex flex-col justify-between gap-4 card-interactive ${
                    isHighlighted
                      ? "ring-2 ring-brand-orange-dark bg-orange-50/50 shadow-lg"
                      : !compat.ok
                        ? "bg-slate-50 border-slate-200 opacity-90"
                        : ""
                  }`}
                >
                  <div className="flex items-start gap-4">
                    <div className="w-24 h-24 rounded-full overflow-hidden shrink-0 border-2 border-brand-border shadow-sm bg-brand-orange-soft">
                      <FoodImage
                        src={dishImg.src}
                        alt={dishImg.alt}
                        className="w-full h-full img-zoom"
                      />
                    </div>
                    <div className="flex-1 min-w-0 space-y-2">
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <div className="flex items-center gap-2 flex-wrap">
                            <h2 className="font-bold text-[20px] text-brand-ink leading-snug">
                              {dish.name}
                            </h2>
                            {isHighlighted && <Badge tone="orange">Genie&apos;s Pick</Badge>}
                          </div>
                          <p className="text-xs text-brand-muted mt-0.5">
                            Prep ~{dish.prep_minutes} min • ★ {dish.rating.toFixed(1)}
                          </p>
                        </div>
                        <span className="font-extrabold text-[22px] text-brand-orange-dark shrink-0">
                          {formatRupees(dish.price_rupees)}
                        </span>
                      </div>

                      <div className="flex flex-wrap items-center gap-1.5">
                        <DietBadge vegType={dish.veg_type} jainFriendly={dish.jain_friendly} />
                        <Badge tone="neutral">
                          <Flame className="w-3.5 h-3.5 text-brand-orange-dark" aria-hidden="true" />
                          Spice {dish.spice_level}/5
                        </Badge>
                        {dish.allergens.map((al) => (
                          <Badge key={al} tone="red">
                            {formatAllergen(al)}
                          </Badge>
                        ))}
                      </div>

                      {!compat.ok && compat.reason && (
                        <p className="text-xs font-semibold text-red-800">{compat.reason}</p>
                      )}
                    </div>
                  </div>

                  <div className="flex items-center justify-between gap-2 pt-3 border-t border-brand-border">
                    <div className="inline-flex items-center rounded-2xl border border-brand-border bg-white">
                      <button
                        type="button"
                        aria-label={`Decrease quantity for ${dish.name}`}
                        disabled={disabled}
                        onClick={() => setQty(dish.id, getQty(dish.id) - 1)}
                        className="p-2.5 text-brand-ink disabled:opacity-40"
                      >
                        <Minus className="w-4 h-4" aria-hidden="true" />
                      </button>
                      <span className="px-3 text-base font-semibold">{getQty(dish.id)}</span>
                      <button
                        type="button"
                        aria-label={`Increase quantity for ${dish.name}`}
                        disabled={disabled}
                        onClick={() => setQty(dish.id, getQty(dish.id) + 1)}
                        className="p-2.5 text-brand-ink disabled:opacity-40"
                      >
                        <Plus className="w-4 h-4" aria-hidden="true" />
                      </button>
                    </div>
                    <Button
                      size="md"
                      disabled={disabled}
                      onClick={() => handleAddToCart(dish)}
                    >
                      {addingId === dish.id
                        ? "Adding..."
                        : !restaurant.is_open
                          ? "Closed"
                          : !compat.ok
                            ? "Incompatible"
                            : "Add to Cart"}
                    </Button>
                  </div>
                </Card>
              );
            })}
          </div>
        </>
      ) : (
        <AlertBanner tone="error" message="Restaurant not found." />
      )}
    </div>
  );
}
