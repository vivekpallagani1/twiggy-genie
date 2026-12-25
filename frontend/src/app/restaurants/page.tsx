"use client";

import React, { Suspense, useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Clock, MapPin, Search, Sparkles, Star } from "lucide-react";
import { useAuth } from "@/components/AuthProvider";
import { FoodImage } from "@/components/FoodImage";
import { AlertBanner, Badge, Button, Card, Input, Spinner } from "@/components/ui";
import { ApiClientError, api } from "@/lib/api";
import { getCuisineImage, resolveRestaurantCover } from "@/lib/foodImages";
import { formatPriceBand } from "@/lib/format";
import { SUPPORTED_CITIES, type RestaurantOut } from "@/lib/types";

const CUISINE_CATEGORIES = [
  "",
  "South Indian",
  "North Indian",
  "Biryani",
  "Chinese",
  "Street Food",
  "Healthy",
  "Seafood",
  "Desserts",
];

export default function RestaurantsPage() {
  return (
    <Suspense
      fallback={
        <div className="max-w-7xl w-full mx-auto px-4 sm:px-6 py-8">
          <Spinner label="Loading restaurants..." />
        </div>
      }
    >
      <RestaurantsPageContent />
    </Suspense>
  );
}

function RestaurantsPageContent() {
  const { user, loading: authLoading } = useAuth();
  const searchParams = useSearchParams();
  const [items, setItems] = useState<RestaurantOut[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [query, setQuery] = useState("");
  const [city, setCity] = useState("");
  const [cuisine, setCuisine] = useState("");
  const [priceBand, setPriceBand] = useState("");
  const [minRating, setMinRating] = useState("");
  const [openOnly, setOpenOnly] = useState(false);

  const cityInitializedRef = useRef(false);
  const requestSeqRef = useRef(0);

  useEffect(() => {
    const qParam = searchParams.get("q") || "";
    const cParam = searchParams.get("cuisine") || "";
    const cityParam = searchParams.get("city") || "";
    if (qParam) setQuery(qParam);
    if (cParam) setCuisine(cParam);
    if (cityParam) {
      cityInitializedRef.current = true;
      setCity(cityParam);
    }
  }, [searchParams]);

  useEffect(() => {
    if (authLoading || cityInitializedRef.current) return;
    cityInitializedRef.current = true;
    if (user?.city) {
      setCity(user.city);
    }
  }, [authLoading, user?.city]);

  const fetchRestaurants = useCallback(async () => {
    if (authLoading) return;
    const seq = ++requestSeqRef.current;
    setLoading(true);
    setError(null);
    try {
      const res = await api.searchRestaurants({
        city: city || undefined,
        name: query.trim() || undefined,
        cuisine: cuisine.trim() || undefined,
        max_price_band: priceBand ? Number(priceBand) : undefined,
        min_rating: minRating ? Number(minRating) : undefined,
        open_only: openOnly || undefined,
        limit: 30,
      });
      if (seq !== requestSeqRef.current) return;
      setItems(res.items);
      setTotal(res.total);
    } catch (err) {
      if (seq !== requestSeqRef.current) return;
      setError(err instanceof ApiClientError ? err.message : "Failed to load restaurants.");
    } finally {
      if (seq === requestSeqRef.current) {
        setLoading(false);
      }
    }
  }, [authLoading, city, query, cuisine, priceBand, minRating, openOnly]);

  useEffect(() => {
    void fetchRestaurants();
  }, [fetchRestaurants]);

  return (
    <div className="max-w-7xl w-full mx-auto px-4 sm:px-6 py-8 space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-[32px] sm:text-[38px] font-bold text-brand-ink leading-tight">
            Explore Restaurants
          </h1>
          <p className="text-base text-brand-muted mt-1">
            Discover 120 restaurants across 6 cities. Closed restaurants are clearly marked and
            cannot accept orders.
          </p>
        </div>
        <Link href="/genie">
          <Button variant="secondary" size="md">
            <Sparkles className="w-4 h-4" aria-hidden="true" />
            Ask Genie Instead
          </Button>
        </Link>
      </div>

      {/* Rounded Cuisine Category Pills with Illustrative Thumbnails */}
      <div className="flex items-center gap-2.5 overflow-x-auto pb-2" role="group" aria-label="Cuisine categories">
        {CUISINE_CATEGORIES.map((cat) => {
          const active = cuisine === cat;
          const asset = getCuisineImage(cat || "North Indian");
          return (
            <button
              key={cat || "all"}
              type="button"
              onClick={() => setCuisine(cat)}
              className={`inline-flex items-center gap-2 px-4 py-2 rounded-full border text-sm font-semibold shrink-0 transition-all ${
                active
                  ? "bg-brand-orange-dark text-white border-brand-orange-dark shadow-glow"
                  : "bg-white text-brand-ink border-brand-border hover:border-brand-orange/60 hover:bg-orange-50/50"
              }`}
            >
              {cat && (
                <FoodImage
                  src={asset.src}
                  alt=""
                  className="w-6 h-6 rounded-full shrink-0"
                />
              )}
              <span>{cat || "All Cuisines"}</span>
            </button>
          );
        })}
      </div>

      <Card className="p-5">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void fetchRestaurants();
          }}
          className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3.5 items-end"
        >
          <div className="lg:col-span-2">
            <label htmlFor="rest-search" className="block text-sm font-medium mb-1.5">
              Search Restaurant
            </label>
            <div className="relative">
              <Search
                className="w-4 h-4 text-brand-muted absolute left-3.5 top-3.5"
                aria-hidden="true"
              />
              <Input
                id="rest-search"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="e.g. Dosa, Biryani, Tandoor..."
                className="pl-10"
              />
            </div>
          </div>

          <div>
            <label htmlFor="rest-city" className="block text-sm font-medium mb-1.5">
              City
            </label>
            <select
              id="rest-city"
              value={city}
              onChange={(e) => setCity(e.target.value)}
              className="w-full rounded-2xl border border-brand-border bg-white px-3.5 py-2.5 text-base min-h-[46px]"
            >
              <option value="">All Cities</option>
              {SUPPORTED_CITIES.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="rest-price" className="block text-sm font-medium mb-1.5">
              Max Price Band
            </label>
            <select
              id="rest-price"
              value={priceBand}
              onChange={(e) => setPriceBand(e.target.value)}
              className="w-full rounded-2xl border border-brand-border bg-white px-3.5 py-2.5 text-base min-h-[46px]"
            >
              <option value="">Any Price</option>
              <option value="1">₹ Budget (1)</option>
              <option value="2">₹₹ Mid-range (≤2)</option>
              <option value="3">₹₹₹ All (≤3)</option>
            </select>
          </div>

          <div>
            <label htmlFor="rest-rating" className="block text-sm font-medium mb-1.5">
              Min Rating
            </label>
            <select
              id="rest-rating"
              value={minRating}
              onChange={(e) => setMinRating(e.target.value)}
              className="w-full rounded-2xl border border-brand-border bg-white px-3.5 py-2.5 text-base min-h-[46px]"
            >
              <option value="">Any Rating</option>
              <option value="4.0">4.0+</option>
              <option value="4.2">4.2+</option>
              <option value="4.5">4.5+</option>
            </select>
          </div>

          <div className="lg:col-span-5 flex flex-wrap items-center justify-between gap-3 pt-1">
            <label className="inline-flex items-center gap-2.5 text-base cursor-pointer">
              <input
                type="checkbox"
                checked={openOnly}
                onChange={(e) => setOpenOnly(e.target.checked)}
                className="w-4 h-4 accent-brand-orange-dark"
              />
              <span>Open restaurants only</span>
            </label>
            <p className="text-sm text-brand-muted">
              Showing {items.length} of {total} restaurants
            </p>
          </div>
        </form>
      </Card>

      {error && <AlertBanner tone="error" message={error} />}

      {loading ? (
        <div className="py-12 flex justify-center">
          <Spinner label="Finding restaurants..." />
        </div>
      ) : items.length === 0 ? (
        <Card className="p-8 text-center text-base text-brand-muted">
          No restaurants matched your current filters. Try clearing a filter or switching cities.
        </Card>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
          {items.map((r) => {
            const img = resolveRestaurantCover(r.id, r.name, r.cuisine);
            return (
              <Card
                key={r.id}
                className={`group overflow-hidden flex flex-col justify-between card-interactive ${
                  !r.is_open ? "opacity-80 bg-slate-50" : ""
                }`}
              >
                <div>
                  <div className="relative h-44 w-full overflow-hidden bg-brand-orange-soft">
                    <FoodImage
                      src={img.src}
                      alt={`${img.alt} representing ${r.cuisine}`}
                      className="h-full w-full img-zoom"
                    />
                    <div className="absolute top-3 left-3 flex items-center gap-1.5">
                      {r.is_open ? (
                        <Badge tone="green" className="shadow-sm bg-white/95">
                          Open
                        </Badge>
                      ) : (
                        <Badge tone="red" className="shadow-sm bg-white/95">
                          Closed
                        </Badge>
                      )}
                    </div>
                    <div className="absolute top-3 right-3">
                      <Badge tone="amber" className="shadow-sm bg-white/95 font-semibold">
                        <Star className="w-3.5 h-3.5 fill-amber-500 text-amber-500" aria-hidden="true" />
                        {r.rating.toFixed(1)}
                      </Badge>
                    </div>
                  </div>

                  <div className="p-5 space-y-2.5">
                    <div>
                      <h2 className="font-bold text-[20px] text-brand-ink leading-snug">
                        {r.name}
                      </h2>
                      <p className="text-sm text-brand-muted mt-0.5">
                        {r.cuisine} • {formatPriceBand(r.price_band)}
                      </p>
                    </div>

                    <div className="flex flex-wrap items-center gap-3 text-sm text-brand-muted">
                      <span className="inline-flex items-center gap-1">
                        <MapPin className="w-4 h-4 text-brand-orange-dark" aria-hidden="true" />
                        {r.city}
                      </span>
                      {r.estimated_eta_minutes != null && (
                        <span className="inline-flex items-center gap-1">
                          <Clock className="w-4 h-4 text-brand-orange-dark" aria-hidden="true" />
                          ~{r.estimated_eta_minutes} min (sim)
                        </span>
                      )}
                    </div>
                  </div>
                </div>

                <div className="px-5 py-3.5 border-t border-brand-border flex items-center justify-between bg-orange-50/20">
                  <span className="text-xs text-brand-muted">Hours: {r.open_hours}</span>
                  <Link href={`/restaurants/${r.id}`}>
                    <Button size="sm" variant={r.is_open ? "primary" : "outline"}>
                      {r.is_open ? "View Menu" : "Inspect Menu"}
                    </Button>
                  </Link>
                </div>
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}
