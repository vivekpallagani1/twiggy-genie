"use client";

import React, { useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { LogOut, MapPin, Menu, Sparkles, Store, Package, UserCircle, X } from "lucide-react";
import { useAuth } from "@/components/AuthProvider";
import { Button, cn } from "@/components/ui";

export function Navbar() {
  const { user, logout, loading } = useAuth();
  const pathname = usePathname();
  const router = useRouter();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [logoutMessage, setLogoutMessage] = useState(false);

  const navLinks = [
    { href: "/genie", label: "Genie Chat", icon: Sparkles },
    { href: "/restaurants", label: "Restaurants", icon: Store },
    { href: "/orders", label: "Orders", icon: Package },
    { href: "/profile", label: "Profile", icon: UserCircle },
  ];

  const handleLogout = async () => {
    await logout();
    setMobileOpen(false);
    setLogoutMessage(true);
    setTimeout(() => setLogoutMessage(false), 3000);
    router.push("/login");
  };

  return (
    <header className="sticky top-0 z-40 border-b border-brand-border bg-white/95 backdrop-blur-md">
      <div className="mx-auto flex max-w-7xl items-center justify-between px-4 sm:px-6 py-3">
        <Link href="/" className="flex items-center gap-2.5 font-bold text-xl text-brand-ink group">
          <span className="flex h-10 w-10 items-center justify-center rounded-2xl bg-gradient-to-br from-brand-orange to-brand-orange-dark text-white shadow-glow transition-transform group-hover:scale-105">
            <Sparkles className="h-5 w-5" aria-hidden="true" />
          </span>
          <span className="tracking-tight">Twiggy Genie</span>
        </Link>

        <nav className="hidden md:flex items-center gap-1.5" aria-label="Primary">
          {navLinks.map(({ href, label, icon: Icon }) => {
            const active = pathname?.startsWith(href);
            return (
              <Link
                key={href}
                href={href}
                className={cn(
                  "relative inline-flex items-center gap-1.5 rounded-2xl px-4 py-2 text-base font-medium transition-colors",
                  active
                    ? "bg-brand-orange-soft text-brand-orange-dark font-semibold"
                    : "text-brand-muted hover:bg-orange-50 hover:text-brand-ink",
                )}
              >
                <Icon className="h-4 w-4" aria-hidden="true" />
                {label}
                {active && (
                  <span
                    aria-hidden="true"
                    className="absolute bottom-1 left-4 right-4 h-0.5 rounded-full bg-brand-orange-dark"
                  />
                )}
              </Link>
            );
          })}
        </nav>

        <div className="hidden md:flex items-center gap-2.5">
          {!loading && user ? (
            <>
              <Link
                href="/profile#addresses"
                className="inline-flex items-center gap-1 rounded-full border border-brand-border bg-orange-50/70 px-2.5 py-1 text-xs font-medium text-brand-ink hover:bg-orange-100"
                title="Change delivery location"
              >
                <MapPin className="h-3.5 w-3.5 text-brand-orange-dark" aria-hidden="true" />
                <span>{user.city || "Select Address"}</span>
              </Link>
              <span
                className="text-sm font-medium text-brand-muted max-w-[140px] truncate"
                title={user.email}
              >
                {user.full_name || user.email}
              </span>
              <Button variant="outline" size="sm" onClick={handleLogout}>
                <LogOut className="h-4 w-4" aria-hidden="true" />
                Log out
              </Button>
            </>
          ) : !loading ? (
            <>
              <Link href="/login">
                <Button variant="ghost" size="sm" className="text-base">
                  Log in
                </Button>
              </Link>
              <Link href="/register">
                <Button variant="primary" size="sm" className="text-base">
                  Get started
                </Button>
              </Link>
            </>
          ) : null}
        </div>

        <button
          type="button"
          className="md:hidden rounded-2xl p-2 text-brand-ink hover:bg-orange-50"
          aria-label={mobileOpen ? "Close menu" : "Open menu"}
          onClick={() => setMobileOpen((v) => !v)}
        >
          {mobileOpen ? <X className="h-6 w-6" /> : <Menu className="h-6 w-6" />}
        </button>
      </div>

      {mobileOpen && (
        <div className="md:hidden border-t border-brand-border bg-white px-4 py-3 space-y-1.5 animate-fade-up">
          {navLinks.map(({ href, label, icon: Icon }) => (
            <Link
              key={href}
              href={href}
              onClick={() => setMobileOpen(false)}
              className="flex items-center gap-2.5 rounded-2xl px-3.5 py-2.5 text-base font-medium text-brand-ink hover:bg-orange-50"
            >
              <Icon className="h-4 w-4 text-brand-orange-dark" aria-hidden="true" />
              {label}
            </Link>
          ))}
          <div className="pt-2 border-t border-brand-border flex items-center gap-2">
            {user ? (
              <Button variant="outline" size="sm" className="w-full" onClick={handleLogout}>
                Log out
              </Button>
            ) : (
              <>
                <Link href="/login" className="flex-1" onClick={() => setMobileOpen(false)}>
                  <Button variant="outline" size="sm" className="w-full">
                    Log in
                  </Button>
                </Link>
                <Link href="/register" className="flex-1" onClick={() => setMobileOpen(false)}>
                  <Button variant="primary" size="sm" className="w-full">
                    Get started
                  </Button>
                </Link>
              </>
            )}
          </div>
        </div>
      )}
      {logoutMessage && (
        <div
          role="status"
          className="bg-brand-orange-soft border-t border-orange-200 px-4 py-2 text-center text-sm font-medium text-brand-orange-dark animate-fade-up"
        >
          See you at your next craving.
        </div>
      )}
    </header>
  );
}
