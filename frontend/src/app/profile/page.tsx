"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { MapPin, Navigation, Plus, ShieldCheck, Sparkles, Star, Trash2, Edit2, Check } from "lucide-react";
import { useAuth } from "@/components/AuthProvider";
import { AlertBanner, Badge, Button, Card, Input, Spinner } from "@/components/ui";
import { ApiClientError, api } from "@/lib/api";
import { ALLERGEN_LABELS, CITY_CENTROIDS, DIET_OPTIONS, formatRupeesFromPaise } from "@/lib/format";
import {
  CANONICAL_ALLERGENS,
  SUPPORTED_CITIES,
  type AddressResponse,
  type DietType,
  type PreferenceSummaryResponse,
  type ProfileResponse,
} from "@/lib/types";

export default function ProfilePage() {
  const { user, loading: authLoading, refreshUser } = useAuth();
  const router = useRouter();

  const [profile, setProfile] = useState<ProfileResponse | null>(null);
  const [addresses, setAddresses] = useState<AddressResponse[]>([]);
  const [preferences, setPreferences] = useState<PreferenceSummaryResponse | null>(null);
  const [confirmResetPrefs, setConfirmResetPrefs] = useState(false);
  const [updatingPrefs, setUpdatingPrefs] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  // Profile form state
  const [fullName, setFullName] = useState("");
  const [city, setCity] = useState<string>("Bengaluru");
  const [diet, setDiet] = useState<DietType>("veg");
  const [allergens, setAllergens] = useState<string[]>([]);
  const [budgetRupees, setBudgetRupees] = useState("");
  const [savingProfile, setSavingProfile] = useState(false);

  // Address form state
  const [showAddressForm, setShowAddressForm] = useState(false);
  const [editingAddressId, setEditingAddressId] = useState<string | null>(null);
  const [addrLabel, setAddrLabel] = useState("Home");
  const [addrLine, setAddrLine] = useState("");
  const [addrCity, setAddrCity] = useState<string>("Bengaluru");
  const [addrLat, setAddrLat] = useState<string>(String(CITY_CENTROIDS.Bengaluru.lat));
  const [addrLng, setAddrLng] = useState<string>(String(CITY_CENTROIDS.Bengaluru.lng));
  const [addrDefault, setAddrDefault] = useState(false);
  const [savingAddress, setSavingAddress] = useState(false);
  const [geoMessage, setGeoMessage] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [p, addrs, prefs] = await Promise.all([
        api.getProfile(),
        api.listAddresses(),
        api.getPreferences(),
      ]);
      setProfile(p);
      setFullName(p.full_name ?? "");
      setCity(p.city ?? "Bengaluru");
      setDiet(p.diet);
      setAllergens(p.allergens);
      setBudgetRupees(p.default_budget_rupees != null ? String(p.default_budget_rupees) : "");
      setAddresses(addrs);
      setPreferences(prefs);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Could not load profile.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!authLoading && !user) {
      router.replace("/login?next=/profile");
      return;
    }
    if (user) {
      void loadData();
    }
  }, [authLoading, user, router, loadData]);

  function toggleAllergen(item: string) {
    setAllergens((prev) =>
      prev.includes(item) ? prev.filter((a) => a !== item) : [...prev, item],
    );
  }

  async function handleSaveProfile(e: React.FormEvent) {
    e.preventDefault();
    setSavingProfile(true);
    setError(null);
    setSuccess(null);
    try {
      const parsedBudget =
        budgetRupees.trim() === "" ? null : Math.round(Number(budgetRupees));
      if (parsedBudget !== null && (!Number.isFinite(parsedBudget) || parsedBudget <= 0)) {
        setError("Default budget must be a positive whole rupee amount.");
        setSavingProfile(false);
        return;
      }
      const updated = await api.updateProfile({
        full_name: fullName.trim() || null,
        city,
        diet,
        allergens,
        default_budget_rupees: parsedBudget,
      });
      setProfile(updated);
      await refreshUser();
      setSuccess(
        `Profile saved (v${updated.profile_version}). Any pending unplaced confirmations were invalidated for safety.`,
      );
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Could not update profile.");
    } finally {
      setSavingProfile(false);
    }
  }

  function openNewAddress() {
    const c = city || "Bengaluru";
    const centroid = CITY_CENTROIDS[c] ?? CITY_CENTROIDS.Bengaluru;
    setEditingAddressId(null);
    setAddrLabel("Home");
    setAddrLine("");
    setAddrCity(c);
    setAddrLat(String(centroid.lat));
    setAddrLng(String(centroid.lng));
    setAddrDefault(addresses.length === 0);
    setGeoMessage("Initialized with approximate city-center coordinates.");
    setShowAddressForm(true);
  }

  function openEditAddress(addr: AddressResponse) {
    setEditingAddressId(addr.id);
    setAddrLabel(addr.label ?? "");
    setAddrLine(addr.address_line);
    setAddrCity(addr.city);
    setAddrLat(String(addr.lat));
    setAddrLng(String(addr.lng));
    setAddrDefault(addr.is_default);
    setGeoMessage(null);
    setShowAddressForm(true);
  }

  function applyCityCentroid(selectedCity: string) {
    setAddrCity(selectedCity);
    const centroid = CITY_CENTROIDS[selectedCity];
    if (centroid) {
      setAddrLat(String(centroid.lat));
      setAddrLng(String(centroid.lng));
      setGeoMessage(
        `Using ${selectedCity} city-center coordinates (${centroid.lat}, ${centroid.lng}). Simulated ETAs will be approximate.`,
      );
    }
  }

  function handleUseGeolocation() {
    if (typeof navigator === "undefined" || !navigator.geolocation) {
      setGeoMessage("Browser geolocation is unavailable; using city-center fallback.");
      return;
    }
    setGeoMessage("Requesting location permission...");
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setAddrLat(pos.coords.latitude.toFixed(6));
        setAddrLng(pos.coords.longitude.toFixed(6));
        setGeoMessage("Captured browser coordinates.");
      },
      () => {
        setGeoMessage(
          "Location permission denied or unavailable. City-center fallback coordinates remain active.",
        );
      },
      { timeout: 8000 },
    );
  }

  async function handleSaveAddress(e: React.FormEvent) {
    e.preventDefault();
    setSavingAddress(true);
    setError(null);
    setSuccess(null);
    const latNum = Number(addrLat);
    const lngNum = Number(addrLng);
    if (!Number.isFinite(latNum) || !Number.isFinite(lngNum)) {
      setError("Latitude and longitude must be valid numbers.");
      setSavingAddress(false);
      return;
    }
    try {
      if (editingAddressId) {
        await api.updateAddress(editingAddressId, {
          label: addrLabel.trim() || null,
          address_line: addrLine.trim(),
          city: addrCity,
          lat: latNum,
          lng: lngNum,
          is_default: addrDefault,
        });
        setSuccess("Address updated.");
      } else {
        await api.createAddress({
          label: addrLabel.trim() || null,
          address_line: addrLine.trim(),
          city: addrCity,
          lat: latNum,
          lng: lngNum,
          is_default: addrDefault,
        });
        setSuccess("Address added.");
      }
      setShowAddressForm(false);
      await loadData();
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Could not save address.");
    } finally {
      setSavingAddress(false);
    }
  }

  async function handleSetDefault(id: string) {
    setError(null);
    setSuccess(null);
    try {
      await api.updateAddress(id, { is_default: true });
      setSuccess("Default delivery address updated.");
      await loadData();
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Could not set default address.");
    }
  }

  async function handleDeleteAddress(id: string) {
    setDeletingId(id);
    setError(null);
    setSuccess(null);
    try {
      await api.deleteAddress(id);
      setSuccess("Address deleted.");
      await loadData();
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err.message
          : "Address could not be deleted (it may be referenced by an active cart or order).",
      );
    } finally {
      setDeletingId(null);
    }
  }

  if (authLoading || loading) {
    return (
      <div className="min-h-[60vh] flex items-center justify-center p-8">
        <Spinner label="Loading profile and addresses..." />
      </div>
    );
  }

  return (
    <div className="max-w-5xl w-full mx-auto px-4 sm:px-6 py-8 space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-bold text-brand-ink">Profile &amp; Delivery Addresses</h1>
            <p className="text-sm text-brand-muted">
              Your dietary &amp; allergen settings are enforced deterministically on every search,
              cart, and order.
            </p>
          </div>
          {profile && <Badge tone="orange">Profile v{profile.profile_version}</Badge>}
        </div>

        {error && <AlertBanner tone="error" message={error} />}
        {success && <AlertBanner tone="success" message={success} />}

        <AlertBanner
          tone="info"
          title="Deterministic safety policy"
          message="Chat messages can tighten restrictions for a single request, but never weaken your profile diet or allergens. Dataset allergen checks rely on recorded dish tags and do not guarantee the absence of kitchen cross-contamination."
        />

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          {/* Profile Form */}
          <Card className="lg:col-span-6 p-6">
            <div className="flex items-center gap-2 mb-4">
              <ShieldCheck className="w-5 h-5 text-brand-orange-dark" aria-hidden="true" />
              <h2 className="text-lg font-semibold">Dietary &amp; Ordering Preferences</h2>
            </div>
            <form onSubmit={handleSaveProfile} className="space-y-4">
              <div>
                <label htmlFor="profile-name" className="block text-sm font-medium mb-1">
                  Full Name
                </label>
                <Input
                  id="profile-name"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="Your name"
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label htmlFor="profile-city" className="block text-sm font-medium mb-1">
                    Primary City
                  </label>
                  <select
                    id="profile-city"
                    value={city}
                    onChange={(e) => setCity(e.target.value)}
                    className="w-full rounded-xl border border-brand-border bg-white px-3.5 py-2.5 text-sm min-h-[42px]"
                  >
                    {SUPPORTED_CITIES.map((c) => (
                      <option key={c} value={c}>
                        {c}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label htmlFor="profile-budget" className="block text-sm font-medium mb-1">
                    Default Budget (₹ INR)
                  </label>
                  <Input
                    id="profile-budget"
                    type="number"
                    min={1}
                    value={budgetRupees}
                    onChange={(e) => setBudgetRupees(e.target.value)}
                    placeholder="e.g. 500"
                  />
                </div>
              </div>

              <div>
                <span className="block text-sm font-medium mb-2">Dietary Preference</span>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                  {DIET_OPTIONS.map((opt) => (
                    <label
                      key={opt.value}
                      className={`flex items-start gap-2.5 p-3 rounded-xl border cursor-pointer transition-colors ${
                        diet === opt.value
                          ? "border-brand-orange-dark bg-orange-50/70"
                          : "border-brand-border hover:bg-orange-50/30"
                      }`}
                    >
                      <input
                        type="radio"
                        name="diet"
                        value={opt.value}
                        checked={diet === opt.value}
                        onChange={() => setDiet(opt.value)}
                        className="mt-1"
                      />
                      <div>
                        <p className="text-sm font-medium">{opt.label}</p>
                        <p className="text-xs text-brand-muted">{opt.description}</p>
                      </div>
                    </label>
                  ))}
                </div>
              </div>

              <div>
                <span className="block text-sm font-medium mb-2">
                  Allergens (All 7 Dataset Allergens)
                </span>
                <div className="flex flex-wrap gap-2">
                  {CANONICAL_ALLERGENS.map((item) => {
                    const checked = allergens.includes(item);
                    return (
                      <label
                        key={item}
                        className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-full border text-sm cursor-pointer ${
                          checked
                            ? "bg-red-50 border-red-300 text-red-900 font-medium"
                            : "bg-white border-brand-border text-brand-ink hover:bg-slate-50"
                        }`}
                      >
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() => toggleAllergen(item)}
                        />
                        <span>{ALLERGEN_LABELS[item]}</span>
                      </label>
                    );
                  })}
                </div>
              </div>

              <Button type="submit" disabled={savingProfile} className="w-full sm:w-auto">
                {savingProfile ? "Saving..." : "Save Profile"}
              </Button>
            </form>
          </Card>

          {/* Addresses Panel */}
          <Card className="lg:col-span-6 p-6 space-y-4">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <MapPin className="w-5 h-5 text-brand-orange-dark" aria-hidden="true" />
                <h2 className="text-lg font-semibold">Delivery Addresses</h2>
              </div>
              <Button size="sm" onClick={openNewAddress}>
                <Plus className="w-4 h-4" aria-hidden="true" />
                Add Address
              </Button>
            </div>

            {showAddressForm && (
              <form
                onSubmit={handleSaveAddress}
                className="p-4 rounded-xl border border-orange-200 bg-orange-50/40 space-y-3"
              >
                <div className="flex items-center justify-between">
                  <h3 className="text-sm font-semibold">
                    {editingAddressId ? "Edit Address" : "New Delivery Address"}
                  </h3>
                  <button
                    type="button"
                    onClick={() => setShowAddressForm(false)}
                    className="text-xs text-brand-muted hover:text-brand-ink"
                  >
                    Cancel
                  </button>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div>
                    <label htmlFor="addr-label" className="block text-xs font-medium mb-1">
                      Label
                    </label>
                    <Input
                      id="addr-label"
                      value={addrLabel}
                      onChange={(e) => setAddrLabel(e.target.value)}
                      placeholder="Home / Work"
                    />
                  </div>
                  <div>
                    <label htmlFor="addr-city" className="block text-xs font-medium mb-1">
                      City
                    </label>
                    <select
                      id="addr-city"
                      value={addrCity}
                      onChange={(e) => applyCityCentroid(e.target.value)}
                      className="w-full rounded-xl border border-brand-border bg-white px-3 py-2 text-sm min-h-[42px]"
                    >
                      {SUPPORTED_CITIES.map((c) => (
                        <option key={c} value={c}>
                          {c}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                <div>
                  <label htmlFor="addr-line" className="block text-xs font-medium mb-1">
                    Street Address
                  </label>
                  <Input
                    id="addr-line"
                    required
                    value={addrLine}
                    onChange={(e) => setAddrLine(e.target.value)}
                    placeholder="e.g. 12 Indiranagar 100ft Rd"
                  />
                </div>

                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label htmlFor="addr-lat" className="block text-xs font-medium mb-1">
                      Latitude
                    </label>
                    <Input
                      id="addr-lat"
                      required
                      value={addrLat}
                      onChange={(e) => setAddrLat(e.target.value)}
                    />
                  </div>
                  <div>
                    <label htmlFor="addr-lng" className="block text-xs font-medium mb-1">
                      Longitude
                    </label>
                    <Input
                      id="addr-lng"
                      required
                      value={addrLng}
                      onChange={(e) => setAddrLng(e.target.value)}
                    />
                  </div>
                </div>

                <div className="flex flex-wrap gap-2">
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() => applyCityCentroid(addrCity)}
                  >
                    Use City Center Fallback
                  </Button>
                  <Button type="button" size="sm" variant="outline" onClick={handleUseGeolocation}>
                    <Navigation className="w-3.5 h-3.5" aria-hidden="true" />
                    Use Browser Location
                  </Button>
                </div>

                {geoMessage && <p className="text-xs text-brand-muted">{geoMessage}</p>}

                <label className="flex items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={addrDefault}
                    onChange={(e) => setAddrDefault(e.target.checked)}
                  />
                  <span>Set as default delivery address</span>
                </label>

                <Button type="submit" size="sm" disabled={savingAddress}>
                  {savingAddress ? "Saving..." : editingAddressId ? "Update Address" : "Save Address"}
                </Button>
              </form>
            )}

            {addresses.length === 0 ? (
              <p className="text-sm text-brand-muted py-4">
                No delivery addresses saved yet. Add one to compute simulated ETAs and place
                orders.
              </p>
            ) : (
              <ul className="space-y-3">
                {addresses.map((addr) => {
                  const centroid = CITY_CENTROIDS[addr.city];
                  const isApproxCentroid =
                    centroid &&
                    Math.abs(addr.lat - centroid.lat) < 0.001 &&
                    Math.abs(addr.lng - centroid.lng) < 0.001;
                  return (
                    <li
                      key={addr.id}
                      className={`p-3.5 rounded-xl border ${
                        addr.is_default
                          ? "border-brand-orange-dark bg-orange-50/40"
                          : "border-brand-border bg-white"
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <div className="flex items-center gap-2 flex-wrap">
                            <span className="font-semibold text-sm">
                              {addr.label || "Address"}
                            </span>
                            <Badge tone="neutral">{addr.city}</Badge>
                            {addr.is_default && (
                              <Badge tone="green">
                                <Star className="w-3 h-3" aria-hidden="true" />
                                Default
                              </Badge>
                            )}
                            {isApproxCentroid && (
                              <Badge tone="amber">Approx. City Center</Badge>
                            )}
                          </div>
                          <p className="text-sm text-brand-ink mt-1">{addr.address_line}</p>
                          <p className="text-xs text-brand-muted mt-0.5">
                            ({addr.lat.toFixed(4)}, {addr.lng.toFixed(4)}) • v{addr.version}
                          </p>
                        </div>
                        <div className="flex items-center gap-1 shrink-0">
                          {!addr.is_default && (
                            <Button
                              size="sm"
                              variant="ghost"
                              title="Set as default"
                              onClick={() => handleSetDefault(addr.id)}
                            >
                              <Check className="w-4 h-4" aria-hidden="true" />
                              <span className="sr-only">Set default</span>
                            </Button>
                          )}
                          <Button
                            size="sm"
                            variant="ghost"
                            title="Edit address"
                            onClick={() => openEditAddress(addr)}
                          >
                            <Edit2 className="w-4 h-4" aria-hidden="true" />
                            <span className="sr-only">Edit</span>
                          </Button>
                          <Button
                            size="sm"
                            variant="ghost"
                            title="Delete address"
                            disabled={deletingId === addr.id}
                            onClick={() => handleDeleteAddress(addr.id)}
                          >
                            <Trash2 className="w-4 h-4 text-red-700" aria-hidden="true" />
                            <span className="sr-only">Delete</span>
                          </Button>
                        </div>
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}
          </Card>
        </div>

        {/* G2 Preference Memory Section */}
        <Card className="p-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <Sparkles className="w-5 h-5 text-brand-orange-dark" aria-hidden="true" />
              <div>
                <h2 className="text-lg font-semibold">Learned Food Preferences (G2)</h2>
                <p className="text-xs text-brand-muted">
                  Derived solely from your completed DELIVERED orders. Profile diet, allergens, and
                  explicit constraints always take precedence.
                </p>
              </div>
            </div>

            {preferences && (
              <div className="flex items-center gap-2 flex-wrap">
                <Button
                  size="sm"
                  variant="outline"
                  disabled={updatingPrefs}
                  onClick={async () => {
                    setUpdatingPrefs(true);
                    setError(null);
                    try {
                      const next = await api.updatePreferenceSettings(
                        !preferences.personalization_enabled,
                      );
                      setPreferences(next);
                      setSuccess(
                        next.personalization_enabled
                          ? "Personalization enabled."
                          : "Personalization disabled.",
                      );
                    } catch (err) {
                      setError(
                        err instanceof ApiClientError
                          ? err.message
                          : "Could not update preference settings.",
                      );
                    } finally {
                      setUpdatingPrefs(false);
                    }
                  }}
                >
                  {preferences.personalization_enabled
                    ? "Disable Personalization"
                    : "Enable Personalization"}
                </Button>

                {!confirmResetPrefs ? (
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={updatingPrefs}
                    onClick={() => setConfirmResetPrefs(true)}
                  >
                    Reset Preferences
                  </Button>
                ) : (
                  <div className="inline-flex items-center gap-2 bg-red-50 border border-red-200 rounded-xl px-3 py-1.5">
                    <span className="text-xs text-red-900 font-medium">Reset learned data?</span>
                    <Button
                      size="sm"
                      variant="danger"
                      disabled={updatingPrefs}
                      onClick={async () => {
                        setUpdatingPrefs(true);
                        setError(null);
                        try {
                          const reset = await api.resetPreferences();
                          setPreferences(reset);
                          setConfirmResetPrefs(false);
                          setSuccess("Learned preferences cleared (order history preserved).");
                        } catch (err) {
                          setError(
                            err instanceof ApiClientError
                              ? err.message
                              : "Could not reset preferences.",
                          );
                        } finally {
                          setUpdatingPrefs(false);
                        }
                      }}
                    >
                      Confirm Reset
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => setConfirmResetPrefs(false)}
                    >
                      Cancel
                    </Button>
                  </div>
                )}
              </div>
            )}
          </div>

          {!preferences || !preferences.personalization_enabled ? (
            <p className="text-sm text-brand-muted">
              Personalization is currently disabled. Recommendations use only your profile safety
              rules, explicit constraints, and general ratings.
            </p>
          ) : preferences.order_count === 0 ? (
            <p className="text-sm text-brand-muted">
              No completed DELIVERED orders yet. Preferences are learned automatically once an
              order reaches DELIVERED status.
            </p>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 text-sm">
              <div className="p-3 rounded-xl bg-orange-50/50 border border-orange-200">
                <p className="text-xs text-brand-muted">Completed Orders Used</p>
                <p className="text-lg font-bold text-brand-ink">{preferences.order_count}</p>
              </div>
              <div className="p-3 rounded-xl bg-orange-50/50 border border-orange-200">
                <p className="text-xs text-brand-muted">Typical Spice Level</p>
                <p className="text-lg font-bold text-brand-ink">
                  {preferences.typical_spice_level != null
                    ? `${preferences.typical_spice_level}/5`
                    : "—"}
                </p>
              </div>
              <div className="p-3 rounded-xl bg-orange-50/50 border border-orange-200">
                <p className="text-xs text-brand-muted">Typical Order Total</p>
                <p className="text-lg font-bold text-brand-ink">
                  {preferences.typical_order_total_paise != null
                    ? formatRupeesFromPaise(preferences.typical_order_total_paise)
                    : "—"}
                </p>
              </div>
              <div className="p-3 rounded-xl bg-orange-50/50 border border-orange-200">
                <p className="text-xs text-brand-muted">Favorite Cuisines</p>
                <div className="flex flex-wrap gap-1 mt-1">
                  {preferences.favorite_cuisines.map((c) => (
                    <Badge key={c.cuisine} tone="orange">
                      {c.cuisine} ({c.order_count})
                    </Badge>
                  ))}
                </div>
              </div>
              {preferences.favorite_dishes.length > 0 && (
                <div className="sm:col-span-2 lg:col-span-4 p-3 rounded-xl border border-brand-border">
                  <p className="text-xs text-brand-muted mb-1.5">Frequently Ordered Dishes</p>
                  <div className="flex flex-wrap gap-1.5">
                    {preferences.favorite_dishes.map((d) => (
                      <Badge key={d.dish_id} tone="neutral">
                        {d.dish_name} × {d.total_quantity}
                      </Badge>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </Card>
      </div>
  );
}
