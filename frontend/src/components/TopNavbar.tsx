"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Activity,
  ArrowUpRight,
  BarChart3,
  Bot,
  ChevronDown,
  Compass,
  CreditCard,
  HeartHandshake,
  LifeBuoy,
  LogOut,
  Menu,
  Moon,
  Percent,
  Plug,
  RefreshCw,
  ShieldCheck,
  ShoppingBag,
  SlidersHorizontal,
  Store,
  Sun,
  Terminal,
  UserCheck,
  Users,
  UtensilsCrossed,
  X,
} from "lucide-react";
import { useAuth } from "@/lib/auth-context";

export const PRIMARY_NAV = [
  { href: "/twiggy", label: "Twiggy AI", icon: Bot },
  { href: "/restaurants", label: "Restaurants", icon: Compass },
  { href: "/menu", label: "Menu", icon: UtensilsCrossed },
  { href: "/orders", label: "Orders", icon: ShoppingBag },
];

export const FEATURE_NAV = [
  { href: "/safety", label: "Allergy Shield", icon: ShieldCheck },
  { href: "/substitutions", label: "Smart Substitution", icon: RefreshCw },
  { href: "/optimizer", label: "Price Optimizer", icon: Percent },
  { href: "/groups", label: "Group Dining", icon: Users },
  { href: "/recovery", label: "Order Recovery", icon: LifeBuoy },
  { href: "/preferences", label: "Saved Preferences", icon: HeartHandshake },
  { href: "/onboarding", label: "Taste Profile", icon: SlidersHorizontal },
  { href: "/orders/payment", label: "Payments Console", icon: CreditCard },
];

export const PLATFORM_NAV = [
  { href: "/pilot", label: "Merchant Pilot", icon: Store },
  { href: "/developer", label: "Developer Console", icon: Terminal },
  { href: "/mcp-connect", label: "MCP Connections", icon: Plug },
  { href: "/admin", label: "Analytics", icon: BarChart3 },
  { href: "/evaluation", label: "Evaluation Suite", icon: Activity },
];

function isItemActive(pathname: string, href: string) {
  if (href === "/orders") {
    return pathname === "/orders" || (pathname.startsWith("/orders/") && !pathname.startsWith("/orders/payment"));
  }
  return pathname === href || pathname.startsWith(href + "/");
}

export function TopNavbar({
  showCartButton = false,
  onOpenCart,
  showOrderCta = false,
}: {
  showCartButton?: boolean;
  onOpenCart?: () => void;
  showOrderCta?: boolean;
}) {
  const pathname = usePathname() || "/";
  const { profile, theme, toggleTheme, logout, token, cart } = useAuth();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [openMenu, setOpenMenu] = useState<"features" | "platform" | "account" | null>(null);
  const navRef = useRef<HTMLDivElement | null>(null);

  const cartCount = cart?.items.reduce((sum, item) => sum + item.quantity, 0) ?? 0;

  const initials = (profile?.full_name || "T")
    .split(" ")
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase())
    .join("");

  useEffect(() => {
    setOpenMenu(null);
    setMobileOpen(false);
  }, [pathname]);

  useEffect(() => {
    function handleOutside(ev: MouseEvent) {
      if (navRef.current && !navRef.current.contains(ev.target as Node)) {
        setOpenMenu(null);
      }
    }
    document.addEventListener("mousedown", handleOutside);
    return () => document.removeEventListener("mousedown", handleOutside);
  }, []);

  const featuresActive = FEATURE_NAV.some((item) => isItemActive(pathname, item.href));
  const platformActive = PLATFORM_NAV.some((item) => isItemActive(pathname, item.href));

  return (
    <header
      ref={navRef}
      className="sticky top-0 z-40 border-b border-white/10 bg-[#15110e]/95 text-white backdrop-blur-lg"
    >
      <div className="mx-auto flex h-16 max-w-7xl items-center justify-between gap-4 px-4 sm:px-6 lg:px-8">
        <div className="flex items-center gap-6">
          <Link href="/" className="flex shrink-0 items-center gap-2.5">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-red-600 text-white shadow-md">
              <UtensilsCrossed className="h-4 w-4" />
            </span>
            <span className="font-display text-2xl font-black tracking-tight text-white">Twiggy</span>
          </Link>

          <nav className="hidden items-center gap-1 lg:flex">
            {PRIMARY_NAV.map((item) => {
              const Icon = item.icon;
              const active = isItemActive(pathname, item.href);
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className={`inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-sm font-semibold transition ${
                    active ? "bg-red-600 text-white shadow-sm" : "text-stone-200 hover:bg-white/10 hover:text-white"
                  }`}
                >
                  <Icon className="h-4 w-4" />
                  {item.label}
                </Link>
              );
            })}

            <div className="relative">
              <button
                type="button"
                onClick={() => setOpenMenu((cur) => (cur === "features" ? null : "features"))}
                className={`inline-flex items-center gap-1 rounded-xl px-3.5 py-2 text-sm font-semibold transition ${
                  featuresActive || openMenu === "features"
                    ? "bg-white/15 text-white"
                    : "text-stone-200 hover:bg-white/10 hover:text-white"
                }`}
              >
                Features <ChevronDown className="h-3.5 w-3.5 opacity-80" />
              </button>
              {openMenu === "features" && (
                <div className="absolute left-0 top-full mt-2 w-60 rounded-2xl border border-stone-200 bg-white p-2 text-stone-800 shadow-2xl dark:border-stone-800 dark:bg-stone-950 dark:text-stone-100">
                  {FEATURE_NAV.map((item) => {
                    const Icon = item.icon;
                    const active = isItemActive(pathname, item.href);
                    return (
                      <Link
                        key={item.href}
                        href={item.href}
                        onClick={() => setOpenMenu(null)}
                        className={`flex items-center gap-2.5 rounded-xl px-3 py-2 text-sm font-semibold transition ${
                          active
                            ? "bg-red-50 text-red-700 dark:bg-red-950/60 dark:text-red-300"
                            : "hover:bg-stone-100 dark:hover:bg-stone-800"
                        }`}
                      >
                        <Icon className="h-4 w-4 text-red-600 dark:text-red-400" />
                        {item.label}
                      </Link>
                    );
                  })}
                </div>
              )}
            </div>

            <div className="relative">
              <button
                type="button"
                onClick={() => setOpenMenu((cur) => (cur === "platform" ? null : "platform"))}
                className={`inline-flex items-center gap-1 rounded-xl px-3.5 py-2 text-sm font-semibold transition ${
                  platformActive || openMenu === "platform"
                    ? "bg-white/15 text-white"
                    : "text-stone-200 hover:bg-white/10 hover:text-white"
                }`}
              >
                Platform <ChevronDown className="h-3.5 w-3.5 opacity-80" />
              </button>
              {openMenu === "platform" && (
                <div className="absolute left-0 top-full mt-2 w-60 rounded-2xl border border-stone-200 bg-white p-2 text-stone-800 shadow-2xl dark:border-stone-800 dark:bg-stone-950 dark:text-stone-100">
                  {PLATFORM_NAV.map((item) => {
                    const Icon = item.icon;
                    const active = isItemActive(pathname, item.href);
                    return (
                      <Link
                        key={item.href}
                        href={item.href}
                        onClick={() => setOpenMenu(null)}
                        className={`flex items-center gap-2.5 rounded-xl px-3 py-2 text-sm font-semibold transition ${
                          active
                            ? "bg-red-50 text-red-700 dark:bg-red-950/60 dark:text-red-300"
                            : "hover:bg-stone-100 dark:hover:bg-stone-800"
                        }`}
                      >
                        <Icon className="h-4 w-4 text-red-600 dark:text-red-400" />
                        {item.label}
                      </Link>
                    );
                  })}
                </div>
              )}
            </div>
          </nav>
        </div>

        <div className="flex items-center gap-2">
          {showCartButton && (
            <button
              type="button"
              onClick={onOpenCart}
              aria-label="Open cart"
              className="relative inline-flex h-9 items-center gap-1.5 rounded-xl border border-white/15 bg-white/5 px-3 text-xs font-bold text-white transition hover:bg-white/15 xl:hidden"
            >
              <ShoppingBag className="h-4 w-4 text-amber-300" />
              <span className="hidden sm:inline">Cart</span>
              {cartCount > 0 && (
                <span className="flex h-5 min-w-5 items-center justify-center rounded-full bg-red-600 px-1.5 text-[10px] font-extrabold text-white">
                  {cartCount}
                </span>
              )}
            </button>
          )}

          <button
            type="button"
            onClick={toggleTheme}
            aria-label="Toggle theme"
            className="flex h-9 w-9 items-center justify-center rounded-full border border-white/15 bg-white/5 text-stone-200 transition hover:bg-white/15"
          >
            {theme === "light" ? <Moon className="h-4 w-4" /> : <Sun className="h-4 w-4 text-amber-400" />}
          </button>

          {profile ? (
            <div className="relative">
              <button
                type="button"
                onClick={() => setOpenMenu((cur) => (cur === "account" ? null : "account"))}
                className="inline-flex items-center gap-2 rounded-full border border-white/15 bg-white/10 py-1 pl-1.5 pr-3 text-xs font-bold text-white transition hover:bg-white/20"
              >
                <span className="flex h-7 w-7 items-center justify-center rounded-full bg-red-600 text-[11px] font-extrabold text-white">
                  {initials}
                </span>
                <span className="hidden max-w-[110px] truncate sm:inline">{profile.full_name}</span>
                <ChevronDown className="h-3.5 w-3.5 opacity-80" />
              </button>

              {openMenu === "account" && (
                <div className="absolute right-0 top-full mt-2 w-72 rounded-2xl border border-stone-200 bg-white p-4 text-stone-800 shadow-2xl dark:border-stone-800 dark:bg-stone-950 dark:text-stone-100">
                  <div className="flex items-center gap-3 border-b border-stone-100 pb-3 dark:border-stone-800">
                    <span className="flex h-10 w-10 items-center justify-center rounded-full bg-red-600 text-xs font-extrabold text-white">
                      {initials}
                    </span>
                    <div className="min-w-0">
                      <div className="truncate text-sm font-bold">{profile.full_name}</div>
                      <div className="truncate text-xs text-stone-500 dark:text-stone-400">
                        {profile.city} · ₹{profile.default_budget} budget
                      </div>
                    </div>
                  </div>

                  <div className="mt-3 flex flex-wrap gap-1.5">
                    <span className="rounded-md bg-emerald-50 px-2 py-0.5 text-[11px] font-bold uppercase text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300">
                      {profile.diet === "all" ? "All Food" : profile.diet}
                    </span>
                    {profile.allergens.slice(0, 3).map((a) => (
                      <span
                        key={a}
                        className="rounded-md bg-rose-50 px-2 py-0.5 text-[11px] font-semibold text-rose-700 dark:bg-rose-950/60 dark:text-rose-300"
                      >
                        no {a.replace("_", " ")}
                      </span>
                    ))}
                  </div>

                  <div className="mt-4 flex items-center justify-between border-t border-stone-100 pt-3 dark:border-stone-800">
                    <Link
                      href="/auth"
                      onClick={() => setOpenMenu(null)}
                      className="inline-flex items-center gap-1.5 text-xs font-bold text-stone-700 hover:text-red-600 dark:text-stone-200"
                    >
                      <UserCheck className="h-3.5 w-3.5" /> Edit profile
                    </Link>
                    <button
                      type="button"
                      onClick={() => {
                        setOpenMenu(null);
                        void logout();
                      }}
                      className="inline-flex items-center gap-1.5 text-xs font-bold text-rose-600 hover:text-rose-700"
                    >
                      <LogOut className="h-3.5 w-3.5" /> Sign out
                    </button>
                  </div>
                </div>
              )}
            </div>
          ) : (
            <Link
              href="/auth"
              className="inline-flex items-center rounded-xl bg-red-600 px-3.5 py-2 text-xs font-bold text-white shadow-sm transition hover:bg-red-500"
            >
              {token ? "Loading…" : "Sign In"}
            </Link>
          )}

          {showOrderCta && (
            <Link
              href="/restaurants"
              className="hidden items-center gap-1.5 rounded-xl bg-red-600 px-4 py-2 text-xs font-bold text-white shadow-md transition hover:bg-red-500 sm:inline-flex"
            >
              Order Now <ArrowUpRight className="h-3.5 w-3.5" />
            </Link>
          )}

          <button
            type="button"
            onClick={() => setMobileOpen((v) => !v)}
            aria-label="Toggle navigation"
            className="flex h-9 w-9 items-center justify-center rounded-xl border border-white/15 bg-white/5 text-white lg:hidden"
          >
            {mobileOpen ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
          </button>
        </div>
      </div>

      {mobileOpen && (
        <div className="max-h-[75vh] overflow-y-auto border-t border-white/10 bg-[#15110e] px-4 py-4 lg:hidden">
          <div className="flex flex-col gap-4">
            <div>
              <div className="px-2 pb-1 text-[11px] font-bold uppercase tracking-wider text-stone-400">Main</div>
              <div className="grid grid-cols-2 gap-1.5">
                {PRIMARY_NAV.map((item) => {
                  const Icon = item.icon;
                  return (
                    <Link
                      key={item.href}
                      href={item.href}
                      onClick={() => setMobileOpen(false)}
                      className="flex items-center gap-2 rounded-xl bg-white/5 px-3 py-2.5 text-sm font-semibold text-white hover:bg-white/10"
                    >
                      <Icon className="h-4 w-4 text-red-400" />
                      {item.label}
                    </Link>
                  );
                })}
              </div>
            </div>

            <div>
              <div className="px-2 pb-1 text-[11px] font-bold uppercase tracking-wider text-stone-400">Features</div>
              <div className="grid grid-cols-2 gap-1.5">
                {FEATURE_NAV.map((item) => {
                  const Icon = item.icon;
                  return (
                    <Link
                      key={item.href}
                      href={item.href}
                      onClick={() => setMobileOpen(false)}
                      className="flex items-center gap-2 rounded-xl bg-white/5 px-3 py-2 text-xs font-semibold text-stone-200 hover:bg-white/10"
                    >
                      <Icon className="h-3.5 w-3.5 text-amber-400" />
                      {item.label}
                    </Link>
                  );
                })}
              </div>
            </div>

            <div>
              <div className="px-2 pb-1 text-[11px] font-bold uppercase tracking-wider text-stone-400">Platform</div>
              <div className="grid grid-cols-2 gap-1.5">
                {PLATFORM_NAV.map((item) => {
                  const Icon = item.icon;
                  return (
                    <Link
                      key={item.href}
                      href={item.href}
                      onClick={() => setMobileOpen(false)}
                      className="flex items-center gap-2 rounded-xl bg-white/5 px-3 py-2 text-xs font-semibold text-stone-200 hover:bg-white/10"
                    >
                      <Icon className="h-3.5 w-3.5 text-stone-400" />
                      {item.label}
                    </Link>
                  );
                })}
              </div>
            </div>
          </div>
        </div>
      )}
    </header>
  );
}
