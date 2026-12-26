"use client";

import React, { Suspense, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Eye, EyeOff } from "lucide-react";
import { useAuth } from "@/components/AuthProvider";
import { GrandRevealCloche, type ClocheState } from "@/components/GrandRevealCloche";
import { AlertBanner, Button, Card, Input, Spinner } from "@/components/ui";
import { ApiClientError, api } from "@/lib/api";

export default function LoginPage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-[60vh] flex items-center justify-center p-8">
          <Spinner label="Loading login..." />
        </div>
      }
    >
      <LoginPageContent />
    </Suspense>
  );
}

function LoginPageContent() {
  const { login } = useAuth();
  const router = useRouter();
  const searchParams = useSearchParams();
  const justRegistered = searchParams.get("registered") === "1";
  const nextPath = searchParams.get("next");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [coldStartNotice, setColdStartNotice] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [clocheState, setClocheState] = useState<ClocheState>("idle");

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submitting) return;
    setError(null);
    setColdStartNotice(null);
    setSubmitting(true);
    setClocheState("pending");
    try {
      await login(email.trim(), password, {
        onColdStart: () =>
          setColdStartNotice(
            "Waking up the backend server (free-tier cold start takes ~30–60s). Retrying automatically...",
          ),
      });
      setColdStartNotice(null);
      setClocheState("revealed");
      let dest = nextPath && nextPath.startsWith("/") ? nextPath : "/genie";
      try {
        const addrs = await api.listAddresses();
        if (addrs.length === 0) {
          dest = "/profile?setupAddress=1";
        }
      } catch {
        // fallback to default dest
      }
      setTimeout(() => {
        router.push(dest);
      }, 550);
    } catch (err) {
      setColdStartNotice(null);
      setClocheState("error");
      setSubmitting(false);
      if (err instanceof ApiClientError) {
        setError(err.message);
      } else {
        setError("Unable to reach the server. Please wait a moment and try again.");
      }
    }
  };

  return (
    <div className="mx-auto max-w-4xl px-4 py-10 sm:py-14 grid gap-8 md:grid-cols-12 items-center">
      <div className="md:col-span-5">
        <GrandRevealCloche state={clocheState} />
      </div>

      <Card className="md:col-span-7 p-6 sm:p-8 space-y-6">
        <div className="space-y-1">
          <h1 className="text-[28px] sm:text-[32px] font-bold text-brand-ink">Welcome back</h1>
          <p className="text-base text-brand-muted">
            Log in to order with Genie and manage your dietary profile.
          </p>
        </div>

        {justRegistered && !error && (
          <AlertBanner
            tone="success"
            message="Your account has been created successfully. Please log in to continue."
          />
        )}
        {coldStartNotice && <AlertBanner tone="info" message={coldStartNotice} />}
        {error && <AlertBanner tone="error" message={error} />}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="space-y-1.5">
            <label htmlFor="login-email" className="block text-sm font-medium">
              Email address
            </label>
            <Input
              id="login-email"
              type="email"
              required
              disabled={submitting}
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@example.com"
            />
          </div>

          <div className="space-y-1.5">
            <label htmlFor="login-password" className="block text-sm font-medium">
              Password
            </label>
            <div className="relative">
              <Input
                id="login-password"
                type={showPassword ? "text" : "password"}
                required
                disabled={submitting}
                autoComplete="current-password"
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

          <Button type="submit" size="lg" className="w-full" disabled={submitting}>
            {submitting ? "Preparing your experience..." : "Log in"}
          </Button>
        </form>

        <p className="text-sm text-center text-brand-muted">
          New to Twiggy Genie?{" "}
          <Link href="/register" className="font-semibold text-brand-orange-dark hover:underline">
            Create an account
          </Link>
        </p>
      </Card>
    </div>
  );
}
