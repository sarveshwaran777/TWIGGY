"use client";

import React from "react";
import Link from "next/link";
import { motion } from "framer-motion";
import {
  ArrowRight,
  Bot,
  Compass,
  Lock,
  Plug,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Users,
  Zap,
} from "lucide-react";
import { useAuth } from "@/lib/auth-context";

const INNOVATIONS = [
  { num: "01", title: "Cognitive Food Intelligence", desc: "Intent decomposition + 5-factor explainable scoring across diet, ETA, price, and quality.", href: "/genie", icon: Sparkles },
  { num: "02", title: "Genie Allergy Shield", desc: "Deterministic PASS / BLOCKED / UNKNOWN verification with lexical risk inference.", href: "/safety", icon: ShieldCheck },
  { num: "03", title: "Smart Dish Substitution", desc: "Constraint-preserving alternatives with explicit side-by-side approval.", href: "/substitutions", icon: RefreshCw },
  { num: "04", title: "Genie Price Optimizer", desc: "Multi-objective optimization across dish price, delivery fees, and promo codes.", href: "/optimizer", icon: Zap },
  { num: "05", title: "Multi-Restaurant Basket", desc: "Parent meal orchestration preserving single-restaurant checkout integrity.", href: "/optimizer", icon: Compass },
  { num: "06", title: "Predictive Preference Memory", desc: "Consent-governed confidence scores with full user edit, disable, and delete.", href: "/preferences", icon: Bot },
  { num: "07", title: "Genie Group Intelligence", desc: "Private member profile isolation, conflict alerts, and cost split calculation.", href: "/groups", icon: Users },
  { num: "08", title: "Restaurant Trust Engine", desc: "6-dimension catalog quality and prompt-injection detection across 120 venues.", href: "/restaurants", icon: Lock },
  { num: "09", title: "Autonomous Order Recovery", desc: "Goal-preserving failure recovery requiring fresh explicit user confirmation.", href: "/orders", icon: RefreshCw },
  { num: "10", title: "Universal MCP Fabric", desc: "Remote Streamable HTTP /mcp server with 8 typed tools for ChatGPT, Claude & Cursor.", href: "/mcp-connect", icon: Plug },
];

export default function LandingPage() {
  const { profile, theme, toggleTheme } = useAuth();

  return (
    <div className="min-h-screen flex flex-col">
      <header className="border-b border-stone-200 dark:border-stone-800 bg-white/80 dark:bg-stone-950/80 backdrop-blur sticky top-0 z-20">
        <div className="max-w-6xl mx-auto px-5 py-3.5 flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-brand-500 to-brand-600 text-white flex items-center justify-center">
              <Bot className="w-5 h-5" />
            </div>
            <div>
              <div className="font-bold text-sm">Twiggy Genie</div>
              <div className="text-[11px] text-stone-500">Intelligence Layer for AI-Native Food Commerce</div>
            </div>
          </div>
          <div className="flex items-center gap-3 text-xs font-semibold">
            <Link href="/restaurants" className="hidden sm:inline text-stone-600 dark:text-stone-300 hover:text-brand-600">
              Restaurants
            </Link>
            <Link href="/evaluation" className="hidden sm:inline text-stone-600 dark:text-stone-300 hover:text-brand-600">
              Evaluations
            </Link>
            <Link href="/developer" className="hidden sm:inline text-stone-600 dark:text-stone-300 hover:text-brand-600">
              Developer
            </Link>
            <button
              type="button"
              onClick={toggleTheme}
              className="px-2.5 py-1.5 rounded-lg border border-stone-200 dark:border-stone-800"
            >
              {theme === "light" ? "Dark" : "Light"}
            </button>
            <Link
              href={profile ? "/genie" : "/auth"}
              className="px-3.5 py-2 rounded-xl bg-brand-500 hover:bg-brand-600 text-white transition"
            >
              {profile ? "Open Genie" : "Sign In"}
            </Link>
          </div>
        </div>
      </header>

      <main className="flex-1">
        <section className="max-w-6xl mx-auto px-5 py-16 md:py-24">
          <motion.div
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.4 }}
            className="max-w-3xl"
          >
            <span className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-brand-50 dark:bg-brand-950/60 border border-brand-200 dark:border-brand-800 text-brand-700 dark:text-brand-300 text-xs font-semibold mb-5">
              <Sparkles className="w-3.5 h-3.5" />
              Safety-First Multi-Agent Commerce + Remote MCP Server
            </span>
            <h1 className="text-4xl md:text-5xl font-bold tracking-tight leading-tight">
              The Intelligence Layer for{" "}
              <span className="text-brand-500">AI-Native Food Commerce</span>.
            </h1>
            <p className="mt-5 text-base md:text-lg text-stone-600 dark:text-stone-300 leading-relaxed">
              Discover safe meals across 120 restaurants and 3,000 dishes in 6 Indian cities, enforce deterministic dietary and allergen protection, coordinate 5-person group baskets, and order seamlessly from Twiggy Genie, Claude, ChatGPT, or Cursor over Streamable HTTP MCP.
            </p>
            <div className="mt-8 flex flex-wrap gap-3">
              <Link
                href="/genie"
                className="inline-flex items-center gap-2 px-5 py-3 rounded-xl bg-brand-500 hover:bg-brand-600 text-white text-sm font-semibold shadow-sm transition"
              >
                Launch Genie Workspace <ArrowRight className="w-4 h-4" />
              </Link>
              <Link
                href="/restaurants"
                className="inline-flex items-center gap-2 px-5 py-3 rounded-xl card-surface hover:border-brand-300 text-sm font-semibold transition"
              >
                Explore 120 Restaurants
              </Link>
              <Link
                href="/mcp-connect"
                className="inline-flex items-center gap-2 px-5 py-3 rounded-xl subtle-surface text-sm font-semibold transition"
              >
                Connect External MCP Client
              </Link>
            </div>
          </motion.div>

          <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mt-14">
            {[
              { label: "Verified Restaurants", value: "120", sub: "6 Indian Cities" },
              { label: "Indexed Dishes", value: "3,000", sub: "Dietary & Allergen Tagged" },
              { label: "Safety Architecture", value: "3-State", sub: "PASS / BLOCKED / UNKNOWN" },
              { label: "MCP Protocol", value: "8 Tools", sub: "Streamable HTTP + Bearer" },
            ].map((stat) => (
              <div key={stat.label} className="card-surface rounded-2xl p-5">
                <div className="text-2xl font-bold text-brand-600">{stat.value}</div>
                <div className="text-sm font-semibold mt-1">{stat.label}</div>
                <div className="text-xs text-stone-500 dark:text-stone-400 mt-0.5">{stat.sub}</div>
              </div>
            ))}
          </div>
        </section>

        <section className="max-w-6xl mx-auto px-5 pb-20">
          <div className="mb-8">
            <h2 className="text-2xl font-bold tracking-tight">Ten Interconnected Innovation Modules</h2>
            <p className="text-sm text-stone-500 dark:text-stone-400 mt-1">
              Every module executes against live PostgreSQL/SQLite persistence, deterministic safety rules, and two-stage HMAC confirmations.
            </p>
          </div>
          <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
            {INNOVATIONS.map((mod) => {
              const Icon = mod.icon;
              return (
                <Link
                  key={mod.num}
                  href={mod.href}
                  className="card-surface rounded-2xl p-5 hover:border-brand-400 transition group flex flex-col justify-between gap-3"
                >
                  <div>
                    <div className="flex items-center justify-between mb-3">
                      <span className="text-xs font-bold text-brand-600">MODULE {mod.num}</span>
                      <Icon className="w-4 h-4 text-brand-500 group-hover:scale-110 transition" />
                    </div>
                    <h3 className="font-semibold text-sm">{mod.title}</h3>
                    <p className="text-xs text-stone-500 dark:text-stone-400 mt-1.5 leading-relaxed">{mod.desc}</p>
                  </div>
                  <div className="text-xs font-semibold text-brand-600 flex items-center gap-1">
                    Open Module <ArrowRight className="w-3.5 h-3.5" />
                  </div>
                </Link>
              );
            })}
          </div>
        </section>
      </main>
    </div>
  );
}
