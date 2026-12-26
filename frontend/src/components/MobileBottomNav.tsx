"use client";

import React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Home, Package, Sparkles, Store, UserCircle } from "lucide-react";
import { cn } from "@/components/ui";

const MOBILE_NAV_ITEMS = [
  { href: "/", label: "Home", icon: Home },
  { href: "/restaurants", label: "Explore", icon: Store },
  { href: "/genie", label: "Genie", icon: Sparkles },
  { href: "/orders", label: "Orders", icon: Package },
  { href: "/profile", label: "Profile", icon: UserCircle },
];

/**
 * Compact mobile bottom navigation bar with safe-area padding and >=44px touch targets.
 */
export function MobileBottomNav() {
  const pathname = usePathname();

  return (
    <nav
      aria-label="Mobile navigation"
      className="md:hidden fixed bottom-0 inset-x-0 z-30 border-t border-brand-border bg-white/95 backdrop-blur-md pb-[env(safe-area-inset-bottom)]"
    >
      <div className="grid grid-cols-5 h-16">
        {MOBILE_NAV_ITEMS.map(({ href, label, icon: Icon }) => {
          const active = href === "/" ? pathname === "/" : pathname?.startsWith(href);
          return (
            <Link
              key={href}
              href={href}
              className={cn(
                "flex flex-col items-center justify-center gap-0.5 text-[11px] font-medium min-h-[44px] transition-colors",
                active ? "text-brand-orange-dark font-semibold" : "text-brand-muted hover:text-brand-ink",
              )}
            >
              <Icon className={cn("h-5 w-5", active && "text-brand-orange-dark")} aria-hidden="true" />
              <span>{label}</span>
            </Link>
          );
        })}
      </div>
    </nav>
  );
}
