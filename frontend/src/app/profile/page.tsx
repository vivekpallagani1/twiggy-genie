"use client";

import React, { useCallback, useEffect, useState } from "react";
import dynamic from "next/dynamic";
import { useRouter } from "next/navigation";
import { MapPin, Navigation, Plus, ShieldCheck, Sparkles, Star, Trash2, Edit2, Check } from "lucide-react";
import { useAuth } from "@/components/AuthProvider";
import { AlertBanner, Badge, Button, Card, Input, Spinner } from "@/components/ui";
import { ApiClientError, api } from "@/lib/api";
import { ALLERGEN_LABELS, CITY_CENTROIDS, DIET_OPTIONS, formatRupeesFromPaise } from "@/lib/format";
import { SERVICE_LOCALITIES, type ServiceLocality } from "@/lib/localities";

const LocationMapPicker = dynamic(() => import("@/components/LocationMapPicker"), {
  ssr: false,
  loading: () => (
    <div className="w-full h-56 rounded-2xl border border-brand-border bg-orange-50/40 flex items-center justify-center text-xs text-brand-muted">
      Loading interactive map...
    </div>
  ),
});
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
  const [addrHouse, setAddrHouse] = useState("");
  const [addrBuilding, setAddrBuilding] = useState("");
  const [addrLine, setAddrLine] = useState("");
  const [addrLocality, setAddrLocality] = useState("");
  const [addrPinCode, setAddrPinCode] = useState("");
  const [addrState, setAddrState] = useState("Karnataka");
  const [addrLandmark, setAddrLandmark] = useState("");
  const [localitySearch, setLocalitySearch] = useState("");
  const [addrCity, setAddrCity] = useState<string>("Bengaluru");
  const [addrLat, setAddrLat] = useState<string>("");
  const [addrLng, setAddrLng] = useState<string>("");
  const [addrDefault, setAddrDefault] = useState(false);
  const [savingAddress, setSavingAddress] = useState(false);
  const [geoMessage, setGeoMessage] = useState<string | null>(null);
  const [geoAccuracyMeters, setGeoAccuracyMeters] = useState<number | null>(null);
  const [pinConfirmed, setPinConfirmed] = useState(false);
  const [reverseGeocoding, setReverseGeocoding] = useState(false);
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

  useEffect(() => {
    if (typeof window !== "undefined" && window.location.search.includes("setupAddress=1") && !loading) {
      setShowAddressForm(true);
      setAddrDefault(addresses.length === 0);
      setGeoMessage("Select a locality or enter your delivery address to continue.");
    }
  }, [loading, addresses.length]);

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

  function applyLocality(loc: ServiceLocality) {
    setAddrCity(loc.city);
    setAddrLocality(loc.locality);
    setAddrState(loc.state);
    setAddrPinCode(loc.pinCode);
    setAddrLat(loc.lat.toFixed(6));
    setAddrLng(loc.lng.toFixed(6));
    setGeoMessage(`Selected ${loc.locality}, ${loc.city} (${loc.pinCode}) at (${loc.lat.toFixed(4)}, ${loc.lng.toFixed(4)}).`);
  }

  function openNewAddress() {
    const c = city || "Bengaluru";
    setEditingAddressId(null);
    setAddrLabel("Home");
    setAddrHouse("");
    setAddrBuilding("");
    setAddrLine("");
    setAddrLocality("");
    setAddrPinCode("");
    setAddrState("");
    setAddrLandmark("");
    setLocalitySearch("");
    setAddrCity(c);
    setAddrLat("");
    setAddrLng("");
    setAddrDefault(addresses.length === 0);
    setGeoMessage("Choose a locality from the list or use your current location to set exact coordinates.");
    setShowAddressForm(true);
  }

  function openEditAddress(addr: AddressResponse) {
    setEditingAddressId(addr.id);
    setAddrLabel(addr.label ?? "Home");
    setAddrHouse("");
    setAddrBuilding("");
    setAddrLine(addr.address_line);
    setAddrLocality("");
    setAddrPinCode("");
    setAddrState("");
    setAddrLandmark("");
    setAddrCity(addr.city);
    setAddrLat(String(addr.lat));
    setAddrLng(String(addr.lng));
    setAddrDefault(addr.is_default);
    setGeoMessage(null);
    setShowAddressForm(true);
  }

  function handleCityChange(selectedCity: string) {
    setAddrCity(selectedCity);
    setAddrLocality("");
    setAddrPinCode("");
    setAddrLat("");
    setAddrLng("");
    setGeoMessage(`Select a locality in ${selectedCity} to confirm coordinates.`);
  }

  function handleUseGeolocation() {
    if (typeof navigator === "undefined" || !navigator.geolocation) {
      setGeoMessage("Browser geolocation is unavailable. Please select a locality or drop a pin on the map manually.");
      return;
    }
    setGeoMessage("Acquiring fresh high-accuracy location...");
    setPinConfirmed(false);
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        const lat = Number(pos.coords.latitude.toFixed(6));
        const lng = Number(pos.coords.longitude.toFixed(6));
        const acc = Math.round(pos.coords.accuracy || 0);
        setAddrLat(lat.toFixed(6));
        setAddrLng(lng.toFixed(6));
        setGeoAccuracyMeters(acc);
        if (acc > 500) {
          setGeoMessage(
            `Approximate location detected (${lat.toFixed(4)}, ${lng.toFixed(4)}, ±${acc} m). Desktop Wi-Fi/IP location may be imprecise — drag the map pin or click the map to set your exact delivery spot, then click Confirm Pin Location.`,
          );
        } else {
          setGeoMessage(
            `Location detected (${lat.toFixed(5)}, ${lng.toFixed(5)}, ±${acc} m). Verify the pin on the map and click Confirm Pin Location.`,
          );
        }
      },
      (geoErr) => {
        if (geoErr.code === 1) {
          setGeoMessage(
            "Location permission was denied. Please allow location access in your browser or pick a locality/map pin manually.",
          );
        } else if (geoErr.code === 3) {
          setGeoMessage(
            "Location request timed out. Please try again or pick your delivery spot on the map manually.",
          );
        } else {
          setGeoMessage(
            "Your device position is currently unavailable. Please select a locality or drop a pin on the map manually.",
          );
        }
      },
      { enableHighAccuracy: true, timeout: 15000, maximumAge: 0 },
    );
  }

  async function handleConfirmMapPin() {
    const latNum = Number(addrLat);
    const lngNum = Number(addrLng);
    if (!Number.isFinite(latNum) || !Number.isFinite(lngNum)) {
      setGeoMessage("Select a valid point on the map first.");
      return;
    }
    setPinConfirmed(true);
    setReverseGeocoding(true);
    try {
      const controller = new AbortController();
      const t = window.setTimeout(() => controller.abort(), 5000);
      const res = await fetch(
        `https://nominatim.openstreetmap.org/reverse?format=jsonv2&lat=${encodeURIComponent(latNum)}&lon=${encodeURIComponent(lngNum)}`,
        {
          headers: { Accept: "application/json" },
          signal: controller.signal,
        },
      );
      window.clearTimeout(t);
      if (res.ok) {
        const data = (await res.json()) as {
          address?: {
            suburb?: string;
            neighbourhood?: string;
            city_district?: string;
            city?: string;
            town?: string;
            state?: string;
            postcode?: string;
            road?: string;
          };
        };
        const a = data.address || {};
        const detectedLocality = a.suburb || a.neighbourhood || a.city_district || "";
        const detectedCityRaw = (a.city || a.town || "").trim();
        const matchedCity = SUPPORTED_CITIES.find(
          (c) =>
            detectedCityRaw.toLowerCase() === c.toLowerCase() ||
            (c === "Bengaluru" && detectedCityRaw.toLowerCase() === "bangalore"),
        );
        if (detectedLocality && !addrLocality.trim()) setAddrLocality(detectedLocality);
        if (a.state && !addrState.trim()) setAddrState(a.state);
        if (a.postcode && !addrPinCode.trim()) setAddrPinCode(a.postcode);
        if (a.road && !addrLine.trim()) setAddrLine(a.road);
        if (matchedCity) {
          setGeoMessage(
            `Pin confirmed at ${latNum.toFixed(5)}, ${lngNum.toFixed(5)} (${matchedCity}). Complete any remaining address fields below.`,
          );
        } else if (detectedCityRaw) {
          setGeoMessage(
            `Pin confirmed at ${latNum.toFixed(5)}, ${lngNum.toFixed(5)} (outside our 6 supported delivery cities: ${detectedCityRaw}). Please select a supported delivery city if ordering there.`,
          );
        } else {
          setGeoMessage(`Pin confirmed at ${latNum.toFixed(5)}, ${lngNum.toFixed(5)}.`);
        }
      } else {
        setGeoMessage(`Pin confirmed at ${latNum.toFixed(5)}, ${lngNum.toFixed(5)}.`);
      }
    } catch {
      setGeoMessage(`Pin confirmed at ${latNum.toFixed(5)}, ${lngNum.toFixed(5)}.`);
    } finally {
      setReverseGeocoding(false);
    }
  }

  async function handleSaveAddress(e: React.FormEvent) {
    e.preventDefault();
    setSavingAddress(true);
    setError(null);
    setSuccess(null);
    const latNum = Number(addrLat);
    const lngNum = Number(addrLng);
    if (!addrLat.trim() || !addrLng.trim() || !Number.isFinite(latNum) || !Number.isFinite(lngNum)) {
      setError("Please select a locality or detect your location so valid coordinates are confirmed.");
      setSavingAddress(false);
      return;
    }
    const composedLine = [
      addrHouse.trim(),
      addrBuilding.trim(),
      addrLine.trim(),
      addrLocality.trim(),
      addrLandmark.trim() ? `Near ${addrLandmark.trim()}` : "",
      addrState.trim(),
      addrPinCode.trim(),
    ]
      .filter(Boolean)
      .join(", ");
    if (composedLine.length < 3) {
      setError("Please enter your street / locality details.");
      setSavingAddress(false);
      return;
    }
    try {
      if (editingAddressId) {
        await api.updateAddress(editingAddressId, {
          label: addrLabel.trim() || null,
          address_line: composedLine,
          city: addrCity,
          lat: latNum,
          lng: lngNum,
          is_default: addrDefault,
        });
        setSuccess("Address updated.");
      } else {
        await api.createAddress({
          label: addrLabel.trim() || null,
          address_line: composedLine,
          city: addrCity,
          lat: latNum,
          lng: lngNum,
          is_default: addrDefault,
        });
        setSuccess("Address added.");
      }
      setShowAddressForm(false);
      await loadData();
      await refreshUser();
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
      await refreshUser();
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
                      Label (Home / Work / Other)
                    </label>
                    <Input
                      id="addr-label"
                      value={addrLabel}
                      onChange={(e) => setAddrLabel(e.target.value)}
                      placeholder="Home / Work / Other"
                    />
                  </div>
                  <div>
                    <label htmlFor="addr-city" className="block text-xs font-medium mb-1">
                      City (6 supported cities)
                    </label>
                    <select
                      id="addr-city"
                      value={addrCity}
                      onChange={(e) => handleCityChange(e.target.value)}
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

                {/* Searchable Verified Locality Picker */}
                <div className="space-y-2 rounded-xl border border-orange-200 bg-white p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-brand-ink">
                      Select Verified Locality in {addrCity}
                    </span>
                    <Button type="button" size="sm" variant="outline" onClick={handleUseGeolocation}>
                      <Navigation className="w-3.5 h-3.5" aria-hidden="true" />
                      Use Current Location
                    </Button>
                  </div>
                  <Input
                    aria-label="Search locality or PIN code"
                    value={localitySearch}
                    onChange={(e) => setLocalitySearch(e.target.value)}
                    placeholder={`Search ${addrCity} locality or PIN code...`}
                  />
                  <div className="flex flex-wrap gap-1.5">
                    {SERVICE_LOCALITIES.filter(
                      (l) =>
                        l.city === addrCity &&
                        (!localitySearch.trim() ||
                          l.locality.toLowerCase().includes(localitySearch.toLowerCase()) ||
                          l.pinCode.includes(localitySearch.trim())),
                    ).map((loc) => (
                      <button
                        key={loc.id}
                        type="button"
                        onClick={() => {
                          applyLocality(loc);
                          setGeoAccuracyMeters(null);
                          setPinConfirmed(true);
                        }}
                        className={`rounded-full border px-2.5 py-1 text-xs font-medium transition-colors ${
                          addrLocality === loc.locality
                            ? "border-brand-orange-dark bg-brand-orange-soft text-brand-orange-dark"
                            : "border-brand-border bg-slate-50 text-brand-ink hover:bg-orange-50"
                        }`}
                      >
                        {loc.locality} ({loc.pinCode})
                      </button>
                    ))}
                  </div>

                  {/* Interactive Map Pin Selector */}
                  <div className="pt-2 space-y-2">
                    <LocationMapPicker
                      lat={Number.isFinite(Number(addrLat)) && addrLat.trim() ? Number(addrLat) : (CITY_CENTROIDS[addrCity]?.lat ?? 12.9716)}
                      lng={Number.isFinite(Number(addrLng)) && addrLng.trim() ? Number(addrLng) : (CITY_CENTROIDS[addrCity]?.lng ?? 77.5946)}
                      accuracyMeters={geoAccuracyMeters}
                      onSelectCoordinates={(nextLat, nextLng) => {
                        setAddrLat(nextLat.toFixed(6));
                        setAddrLng(nextLng.toFixed(6));
                        setPinConfirmed(false);
                        setGeoMessage(
                          `Pin moved to ${nextLat.toFixed(5)}, ${nextLng.toFixed(5)}. Click Confirm Pin Location to lock this spot.`,
                        );
                      }}
                    />
                    <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                      <span className="text-brand-muted">
                        Coordinates: {addrLat || "—"}, {addrLng || "—"}
                        {geoAccuracyMeters ? ` (±${geoAccuracyMeters} m)` : ""}
                      </span>
                      <Button
                        type="button"
                        size="sm"
                        variant={pinConfirmed ? "secondary" : "primary"}
                        onClick={() => void handleConfirmMapPin()}
                        disabled={reverseGeocoding}
                      >
                        <Check className="w-3.5 h-3.5" aria-hidden="true" />
                        {reverseGeocoding
                          ? "Resolving..."
                          : pinConfirmed
                            ? "Pin Confirmed"
                            : "Confirm Pin Location"}
                      </Button>
                    </div>
                  </div>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div>
                    <label htmlFor="addr-house" className="block text-xs font-medium mb-1">
                      House / Flat No.
                    </label>
                    <Input
                      id="addr-house"
                      value={addrHouse}
                      onChange={(e) => setAddrHouse(e.target.value)}
                      placeholder="e.g. Flat 302"
                    />
                  </div>
                  <div>
                    <label htmlFor="addr-building" className="block text-xs font-medium mb-1">
                      Building / Apartment
                    </label>
                    <Input
                      id="addr-building"
                      value={addrBuilding}
                      onChange={(e) => setAddrBuilding(e.target.value)}
                      placeholder="e.g. Palm Grove"
                    />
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
                    placeholder="e.g. 100 Feet Road"
                  />
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                  <div>
                    <label htmlFor="addr-locality" className="block text-xs font-medium mb-1">
                      Locality
                    </label>
                    <Input
                      id="addr-locality"
                      value={addrLocality}
                      onChange={(e) => setAddrLocality(e.target.value)}
                      placeholder="e.g. Indiranagar"
                    />
                  </div>
                  <div>
                    <label htmlFor="addr-state" className="block text-xs font-medium mb-1">
                      State
                    </label>
                    <Input
                      id="addr-state"
                      value={addrState}
                      onChange={(e) => setAddrState(e.target.value)}
                      placeholder="Karnataka"
                    />
                  </div>
                  <div>
                    <label htmlFor="addr-pin" className="block text-xs font-medium mb-1">
                      PIN Code
                    </label>
                    <Input
                      id="addr-pin"
                      value={addrPinCode}
                      onChange={(e) => setAddrPinCode(e.target.value)}
                      placeholder="560038"
                    />
                  </div>
                </div>

                <div>
                  <label htmlFor="addr-landmark" className="block text-xs font-medium mb-1">
                    Landmark (optional)
                  </label>
                  <Input
                    id="addr-landmark"
                    value={addrLandmark}
                    onChange={(e) => setAddrLandmark(e.target.value)}
                    placeholder="Near Metro Station"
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
                      placeholder="12.978400"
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
                      placeholder="77.640800"
                    />
                  </div>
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
