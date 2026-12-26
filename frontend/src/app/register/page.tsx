"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Eye, EyeOff } from "lucide-react";
import { useAuth } from "@/components/AuthProvider";
import { GiftBoxReveal, type GiftBoxState } from "@/components/GiftBoxReveal";
import { AlertBanner, Button, Card, Input } from "@/components/ui";
import { ApiClientError } from "@/lib/api";
import { CANONICAL_ALLERGENS, SUPPORTED_CITIES, type DietType } from "@/lib/types";

const DIET_OPTIONS: Array<{ value: DietType; label: string }> = [
  { value: "veg", label: "Vegetarian" },
  { value: "jain", label: "Jain (No root veg)" },
  { value: "eggetarian", label: "Eggetarian" },
  { value: "nonveg", label: "Non-Vegetarian" },
];

export default function RegisterPage() {
  const { register } = useAuth();
  const router = useRouter();
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [diet, setDiet] = useState<DietType>("veg");
  const [allergens, setAllergens] = useState<string[]>([]);
  const [city, setCity] = useState<string>("Bengaluru");
  const [budget, setBudget] = useState<string>("500");
  const [error, setError] = useState<string | null>(null);
  const [coldStartNotice, setColdStartNotice] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [giftState, setGiftState] = useState<GiftBoxState>("idle");

  const toggleAllergen = (a: string) => {
    setAllergens((prev) => (prev.includes(a) ? prev.filter((x) => x !== a) : [...prev, a]));
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submitting) return;
    setError(null);
    setColdStartNotice(null);
    setSubmitting(true);
    setGiftState("pending");
    try {
      await register(
        {
          email: email.trim(),
          password,
          full_name: fullName.trim() || undefined,
          diet,
          allergens,
          city,
          default_budget_rupees: budget.trim() ? Number(budget) : null,
        },
        {
          onColdStart: () =>
            setColdStartNotice(
              "Waking up the backend server (free-tier cold start takes ~30–60s). Retrying automatically...",
            ),
        },
      );
      setColdStartNotice(null);
      setGiftState("revealed");
      setTimeout(() => {
        router.push("/login?registered=1");
      }, 550);
    } catch (err) {
      setColdStartNotice(null);
      setGiftState("error");
      setSubmitting(false);
      if (err instanceof ApiClientError) {
        setError(err.message);
      } else {
        setError("Registration failed. Please try again.");
      }
    }
  };

  return (
    <div className="mx-auto max-w-4xl px-4 py-10 grid gap-8 md:grid-cols-12 items-start">
      <div className="md:col-span-5 md:sticky md:top-24">
        <GiftBoxReveal state={giftState} />
      </div>
      <Card className="md:col-span-7 p-6 sm:p-8 space-y-6">
        <div className="space-y-1">
          <h1 className="text-2xl font-bold">Create your account</h1>
          <p className="text-sm text-brand-muted">
            Your dietary and allergen settings are enforced deterministically on every order.
          </p>
        </div>

        {coldStartNotice && <AlertBanner tone="info" message={coldStartNotice} />}
        {error && <AlertBanner tone="error" message={error} />}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="space-y-1.5">
            <label htmlFor="reg-name" className="block text-sm font-medium">
              Full name
            </label>
            <Input
              id="reg-name"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              placeholder="Aarav Sharma"
            />
          </div>

          <div className="space-y-1.5">
            <label htmlFor="reg-email" className="block text-sm font-medium">
              Email address
            </label>
            <Input
              id="reg-email"
              type="email"
              required
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@example.com"
            />
          </div>

          <div className="space-y-1.5">
            <label htmlFor="reg-password" className="block text-sm font-medium">
              Password (min 8 characters)
            </label>
            <div className="relative">
              <Input
                id="reg-password"
                type={showPassword ? "text" : "password"}
                required
                minLength={8}
                autoComplete="new-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="pr-10"
              />
              <button
                type="button"
                aria-label={showPassword ? "Hide password" : "Show password"}
                onClick={() => setShowPassword((v) => !v)}
                className="absolute right-3 top-1/2 -translate-y-1/2 text-brand-muted hover:text-brand-ink"
              >
                {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
              </button>
            </div>
          </div>

          <div className="grid sm:grid-cols-2 gap-4">
            <div className="space-y-1.5">
              <label htmlFor="reg-diet" className="block text-sm font-medium">
                Dietary preference
              </label>
              <select
                id="reg-diet"
                value={diet}
                onChange={(e) => setDiet(e.target.value as DietType)}
                className="w-full rounded-xl border border-brand-border bg-white px-3 py-2.5 text-sm min-h-[42px]"
              >
                {DIET_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>

            <div className="space-y-1.5">
              <label htmlFor="reg-city" className="block text-sm font-medium">
                City
              </label>
              <select
                id="reg-city"
                value={city}
                onChange={(e) => setCity(e.target.value)}
                className="w-full rounded-xl border border-brand-border bg-white px-3 py-2.5 text-sm min-h-[42px]"
              >
                {SUPPORTED_CITIES.map((c) => (
                  <option key={c} value={c}>{c}</option>
                ))}
              </select>
            </div>
          </div>

          <div className="space-y-1.5">
            <label htmlFor="reg-budget" className="block text-sm font-medium">
              Default budget (INR ₹)
            </label>
            <Input
              id="reg-budget"
              type="number"
              min={0}
              value={budget}
              onChange={(e) => setBudget(e.target.value)}
            />
          </div>

          <fieldset className="space-y-2">
            <legend className="text-sm font-medium">Allergens (dataset-declared)</legend>
            <div className="flex flex-wrap gap-2">
              {CANONICAL_ALLERGENS.map((a) => {
                const selected = allergens.includes(a);
                return (
                  <button
                    key={a}
                    type="button"
                    aria-pressed={selected}
                    onClick={() => toggleAllergen(a)}
                    className={`rounded-full px-3 py-1.5 text-xs font-medium border transition-colors ${
                      selected
                        ? "bg-red-50 border-red-300 text-red-900"
                        : "bg-white border-brand-border text-brand-ink hover:bg-orange-50"
                    }`}
                  >
                    {a.replace("_", " ")}
                  </button>
                );
              })}
            </div>
          </fieldset>

          <Button type="submit" className="w-full" disabled={submitting}>
            {submitting ? "Creating account..." : "Create account"}
          </Button>
        </form>

        <p className="text-center text-sm text-brand-muted">
          Already have an account?{" "}
          <Link href="/login" className="font-semibold text-brand-orange-dark hover:underline">
            Log in
          </Link>
        </p>
      </Card>
    </div>
  );
}
