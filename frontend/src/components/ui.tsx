import React from "react";
import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";
import { AlertCircle, CheckCircle2, Info, Loader2 } from "lucide-react";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function Button({
  className,
  variant = "primary",
  size = "md",
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "outline" | "danger" | "ghost";
  size?: "sm" | "md" | "lg";
}) {
  const variants = {
    primary:
      "bg-brand-orange-dark text-white hover:bg-[#9A3412] disabled:bg-orange-300 shadow-glow hover:-translate-y-0.5 active:translate-y-0 active:scale-[0.98]",
    secondary:
      "bg-brand-orange-soft text-brand-orange-dark hover:bg-orange-200/80 border border-orange-200 active:scale-[0.98]",
    outline:
      "bg-white text-brand-ink border border-brand-border hover:bg-orange-50/70 hover:border-brand-orange/40 shadow-sm active:scale-[0.98]",
    danger:
      "bg-red-700 text-white hover:bg-red-800 disabled:bg-red-300 shadow-sm active:scale-[0.98]",
    ghost: "bg-transparent text-brand-ink hover:bg-orange-100/70 active:scale-[0.98]",
  };
  const sizes = {
    sm: "px-3.5 py-2 text-sm font-medium rounded-xl min-h-[38px]",
    md: "px-5 py-2.5 text-base font-semibold rounded-2xl min-h-[44px]",
    lg: "px-6 py-3.5 text-base font-semibold rounded-2xl min-h-[52px]",
  };
  return (
    <button
      className={cn(
        "inline-flex items-center justify-center gap-2 transition-all duration-150 cursor-pointer disabled:cursor-not-allowed disabled:transform-none",
        variants[variant],
        sizes[size],
        className,
      )}
      {...props}
    />
  );
}

export function Card({
  className,
  ...props
}: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn(
        "bg-white rounded-3xl border border-brand-border shadow-card",
        className,
      )}
      {...props}
    />
  );
}

export function Badge({
  children,
  tone = "neutral",
  className,
}: {
  children: React.ReactNode;
  tone?: "neutral" | "green" | "orange" | "red" | "amber";
  className?: string;
}) {
  const tones = {
    neutral: "bg-slate-100 text-slate-800 border-slate-200",
    green: "bg-emerald-50 text-emerald-800 border-emerald-200",
    orange: "bg-orange-50 text-brand-orange-dark border-orange-200",
    red: "bg-red-50 text-red-800 border-red-200",
    amber: "bg-amber-50 text-amber-900 border-amber-200",
  };
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 px-3 py-1 text-[13px] font-medium rounded-full border",
        tones[tone],
        className,
      )}
    >
      {children}
    </span>
  );
}

export function DietBadge({
  vegType,
  jainFriendly,
}: {
  vegType: string;
  jainFriendly?: boolean;
}) {
  if (vegType === "veg") {
    return (
      <span className="inline-flex items-center gap-1.5">
        <Badge tone="green">Veg</Badge>
        {jainFriendly && <Badge tone="green">Jain</Badge>}
      </span>
    );
  }
  if (vegType === "egg") {
    return <Badge tone="amber">Eggetarian</Badge>;
  }
  return <Badge tone="red">Non-Veg</Badge>;
}

export function Input({
  className,
  ...props
}: React.InputHTMLAttributes<HTMLInputElement>) {
  return (
    <input
      className={cn(
        "w-full rounded-2xl border border-brand-border bg-white px-4 py-2.5 text-base text-brand-ink placeholder:text-slate-400 focus:border-brand-orange-dark min-h-[46px] transition-colors",
        className,
      )}
      {...props}
    />
  );
}

export function AlertBanner({
  tone = "error",
  title,
  message,
  action,
}: {
  tone?: "error" | "warning" | "success" | "info";
  title?: string;
  message: string;
  action?: React.ReactNode;
}) {
  const styles = {
    error: "bg-red-50 border-red-200 text-red-900",
    warning: "bg-amber-50 border-amber-200 text-amber-950",
    success: "bg-emerald-50 border-emerald-200 text-emerald-950",
    info: "bg-orange-50 border-orange-200 text-brand-ink",
  };
  const Icon =
    tone === "success" ? CheckCircle2 : tone === "info" ? Info : AlertCircle;
  return (
    <div
      role={tone === "error" || tone === "warning" ? "alert" : "status"}
      className={cn(
        "rounded-2xl border p-4 text-sm sm:text-base flex items-start justify-between gap-3",
        styles[tone],
      )}
    >
      <div className="flex items-start gap-2.5">
        <Icon className="w-5 h-5 mt-0.5 shrink-0" aria-hidden="true" />
        <div>
          {title && <p className="font-semibold">{title}</p>}
          <p>{message}</p>
        </div>
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  );
}

export function Spinner({ label = "Loading..." }: { label?: string }) {
  return (
    <div className="inline-flex items-center gap-2 text-base text-brand-muted" role="status">
      <Loader2 className="w-5 h-5 animate-spin text-brand-orange-dark" aria-hidden="true" />
      <span>{label}</span>
    </div>
  );
}
