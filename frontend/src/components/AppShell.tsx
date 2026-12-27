"use client";

import React, { useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Activity,
  BarChart3,
  Bot,
  Compass,
  CreditCard,
  HeartHandshake,
  LayoutDashboard,
  LifeBuoy,
  LogOut,
  Menu,
  Moon,
  Percent,
  Plug,
  RefreshCw,
  Shield,
  ShoppingBag,
  SlidersHorizontal,
  Sparkles,
  Store,
  Sun,
  Terminal,
  UserCheck,
  Users,
  UtensilsCrossed,
  X,
} from "lucide-react";
import { useAuth } from "@/lib/auth-context";
import { CartPanel } from "@/components/CartPanel";
import { TwiggyAssistant } from "@/components/twiggy/TwiggyAssistant";
import { TwiggyOrb } from "@/components/twiggy/TwiggyOrb";

const PRIMARY_NAV = [
  { href: "/twiggy", label: "Twiggy JARVIS", icon: Bot },
  { href: "/genie", label: "Genie Workspace", icon: Sparkles },
  { href: "/onboarding", label: "Onboarding Setup", icon: SlidersHorizontal },
  { href: "/restaurants", label: "Explore Restaurants", icon: Compass },
  { href: "/menu", label: "Menu Explorer", icon: UtensilsCrossed },
  { href: "/orders", label: "My Orders", icon: ShoppingBag },
  { href: "/orders/payment", label: "Payments Console", icon: CreditCard },
  { href: "/recovery", label: "Order Recovery", icon: LifeBuoy },
  { href: "/groups", label: "Group Genie", icon: Users },
  { href: "/substitutions", label: "Smart Substitution", icon: RefreshCw },
  { href: "/optimizer", label: "Price Optimizer", icon: Percent },
  { href: "/preferences", label: "Preference Memory", icon: HeartHandshake },
  { href: "/safety", label: "Allergy Safety", icon: Shield },
];

const PLATFORM_NAV = [
  { href: "/pilot", label: "Merchant Pilot", icon: Store },
  { href: "/developer", label: "Developer Console", icon: Terminal },
  { href: "/mcp-connect", label: "MCP Connections", icon: Plug },
  { href: "/admin", label: "Admin Analytics", icon: BarChart3 },
  { href: "/evaluation", label: "Evaluation Suite", icon: Activity },
];

export function AppShell({
  children,
  showRightCart = true,
}: {
  children: React.ReactNode;
  showRightCart?: boolean;
}) {
  const pathname = usePathname();
  const { profile, theme, toggleTheme, logout, token } = useAuth();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [twiggyDrawerOpen, setTwiggyDrawerOpen] = useState(false);

  const navContent = (
    <div className="flex flex-col h-full justify-between p-4 gap-4">
      <div className="flex flex-col gap-5 overflow-y-auto">
        <div className="flex items-center justify-between px-1">
          <Link href="/" className="flex items-center gap-2.5">
            <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-brand-500 to-brand-600 text-white flex items-center justify-center shadow-sm">
              <Bot className="w-5 h-5" />
            </div>
            <div>
              <div className="font-bold text-sm tracking-tight">Twiggy Genie</div>
              <div className="text-[11px] text-stone-500 dark:text-stone-400">AI Food Commerce</div>
            </div>
          </Link>
          <button
            type="button"
            onClick={toggleTheme}
            aria-label="Toggle theme"
            className="p-2 rounded-xl border border-stone-200 dark:border-stone-800 hover:bg-stone-100 dark:hover:bg-stone-800 transition"
          >
            {theme === "light" ? <Moon className="w-4 h-4" /> : <Sun className="w-4 h-4 text-brand-400" />}
          </button>
        </div>

        <Link
          href="/genie"
          onClick={() => setMobileOpen(false)}
          className="flex items-center justify-center gap-2 px-3 py-2.5 rounded-xl bg-brand-500 hover:bg-brand-600 text-white text-xs font-semibold shadow-sm transition"
        >
          <LayoutDashboard className="w-4 h-4" />
          New Genie Conversation
        </Link>

        <nav className="flex flex-col gap-1">
          <div className="px-2 text-[10px] font-bold uppercase tracking-wider text-stone-400 mb-1">
            Commerce & Intelligence
          </div>
          {PRIMARY_NAV.map((item) => {
            const Icon = item.icon;
            const active = pathname === item.href || pathname.startsWith(item.href + "/");
            return (
              <Link
                key={item.href}
                href={item.href}
                onClick={() => setMobileOpen(false)}
                className={`flex items-center gap-2.5 px-3 py-2 rounded-xl text-xs font-medium transition ${
                  active
                    ? "bg-brand-50 dark:bg-brand-950/50 text-brand-700 dark:text-brand-300 font-semibold"
                    : "text-stone-600 dark:text-stone-300 hover:bg-stone-100 dark:hover:bg-stone-800/70"
                }`}
              >
                <Icon className="w-4 h-4 shrink-0" />
                {item.label}
              </Link>
            );
          })}
        </nav>

        <nav className="flex flex-col gap-1">
          <div className="px-2 text-[10px] font-bold uppercase tracking-wider text-stone-400 mb-1">
            Platform & Research
          </div>
          {PLATFORM_NAV.map((item) => {
            const Icon = item.icon;
            const active = pathname === item.href || pathname.startsWith(item.href + "/");
            return (
              <Link
                key={item.href}
                href={item.href}
                onClick={() => setMobileOpen(false)}
                className={`flex items-center gap-2.5 px-3 py-2 rounded-xl text-xs font-medium transition ${
                  active
                    ? "bg-brand-50 dark:bg-brand-950/50 text-brand-700 dark:text-brand-300 font-semibold"
                    : "text-stone-600 dark:text-stone-300 hover:bg-stone-100 dark:hover:bg-stone-800/70"
                }`}
              >
                <Icon className="w-4 h-4 shrink-0" />
                {item.label}
              </Link>
            );
          })}
        </nav>
      </div>

      <div className="border-t border-stone-200 dark:border-stone-800 pt-3 flex flex-col gap-2">
        {profile ? (
          <div className="subtle-surface rounded-xl p-2.5 text-xs flex flex-col gap-1.5">
            <div className="flex items-center justify-between">
              <span className="font-semibold truncate">{profile.full_name}</span>
              <span className="px-1.5 py-0.5 rounded bg-brand-100 text-brand-800 dark:bg-brand-950 dark:text-brand-300 text-[10px] uppercase font-bold">
                {profile.diet}
              </span>
            </div>
            <div className="text-[11px] text-stone-500 dark:text-stone-400">
              {profile.city} · Budget ₹{profile.default_budget}
            </div>
            {profile.allergens.length > 0 && (
              <div className="text-[11px] text-rose-600 dark:text-rose-400 font-medium">
                Allergens: {profile.allergens.join(", ")}
              </div>
            )}
            <div className="flex items-center justify-between pt-1">
              <Link href="/auth" className="text-[11px] font-semibold text-brand-600 hover:underline flex items-center gap-1">
                <UserCheck className="w-3 h-3" /> Edit Profile
              </Link>
              <button
                type="button"
                onClick={logout}
                className="text-[11px] text-stone-500 hover:text-red-500 flex items-center gap-1"
              >
                <LogOut className="w-3 h-3" /> Logout
              </button>
            </div>
          </div>
        ) : (
          <Link
            href="/auth"
            className="flex items-center justify-center gap-2 px-3 py-2 rounded-xl border border-stone-300 dark:border-stone-700 text-xs font-semibold hover:bg-stone-100 dark:hover:bg-stone-800 transition"
          >
            {token ? "Loading Profile..." : "Sign In / Eval Token"}
          </Link>
        )}
      </div>
    </div>
  );

  return (
    <div className="min-h-screen flex flex-col lg:flex-row">
      {/* Mobile Header */}
      <header className="lg:hidden flex items-center justify-between px-4 py-3 border-b border-stone-200 dark:border-stone-800 bg-white/90 dark:bg-stone-950/90 sticky top-0 z-30 backdrop-blur">
        <Link href="/" className="font-bold text-sm flex items-center gap-2">
          <Bot className="w-5 h-5 text-brand-500" />
          Twiggy Genie
        </Link>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={toggleTheme}
            aria-label="Toggle theme"
            className="p-2 rounded-lg border border-stone-200 dark:border-stone-800"
          >
            {theme === "light" ? <Moon className="w-4 h-4" /> : <Sun className="w-4 h-4" />}
          </button>
          <button
            type="button"
            onClick={() => setMobileOpen(!mobileOpen)}
            aria-label="Toggle navigation"
            className="p-2 rounded-lg border border-stone-200 dark:border-stone-800"
          >
            {mobileOpen ? <X className="w-4 h-4" /> : <Menu className="w-4 h-4" />}
          </button>
        </div>
      </header>

      {mobileOpen && (
        <aside className="lg:hidden fixed inset-0 z-40 bg-white dark:bg-stone-950 overflow-y-auto pt-2">
          <div className="flex justify-end px-4">
            <button type="button" onClick={() => setMobileOpen(false)} className="p-2">
              <X className="w-5 h-5" />
            </button>
          </div>
          {navContent}
        </aside>
      )}

      {/* Desktop Left Sidebar */}
      <aside className="hidden lg:block w-64 shrink-0 border-r border-stone-200 dark:border-stone-800 bg-white/80 dark:bg-stone-950/80 sticky top-0 h-screen">
        {navContent}
      </aside>

      {/* Main Content */}
      <main className="flex-1 min-w-0 p-4 sm:p-6 lg:p-7">
        <div className="max-w-6xl mx-auto">{children}</div>
      </main>

      {/* Desktop Right Cart Panel */}
      {showRightCart && (
        <aside className="hidden xl:block w-80 shrink-0 border-l border-stone-200 dark:border-stone-800 p-4 bg-white/50 dark:bg-stone-950/50 sticky top-0 h-screen overflow-y-auto">
          <CartPanel />
        </aside>
      )}

      {/* Global JARVIS Floating Twiggy Orb + Assistant Drawer */}
      {pathname !== "/twiggy" && (
        <>
          <div className="fixed bottom-5 right-5 z-40 flex items-center gap-2">
            <TwiggyOrb
              state="idle"
              size="md"
              onClick={() => setTwiggyDrawerOpen((v) => !v)}
            />
          </div>

          {twiggyDrawerOpen && (
            <div className="fixed inset-y-0 right-0 z-50 w-full max-w-xl bg-white dark:bg-stone-950 border-l border-stone-200 dark:border-stone-800 shadow-2xl p-4 flex flex-col">
              <div className="flex items-center justify-end pb-2">
                <button
                  type="button"
                  onClick={() => setTwiggyDrawerOpen(false)}
                  aria-label="Close Twiggy drawer"
                  className="p-1.5 rounded-lg border border-stone-200 dark:border-stone-800 hover:bg-stone-100 dark:hover:bg-stone-800"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
              <div className="flex-1 min-h-0 overflow-y-auto">
                <TwiggyAssistant compact={true} />
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}
