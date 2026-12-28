"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ArrowRight,
  ArrowUpRight,
  Award,
  Clock,
  MapPin,
  Mic,
  Search,
  ShieldCheck,
  Sparkles,
  Star,
  Users,
  UtensilsCrossed,
  Wallet,
} from "lucide-react";
import { TopNavbar } from "@/components/TopNavbar";
import { apiFetch } from "@/lib/api";
import { getCuisinePhoto } from "@/lib/cuisine-art";

interface LiveRestaurant {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  rating: number;
  is_open: boolean;
  price_band: number;
  eta_minutes: number | null;
}

const CATEGORIES = [
  { label: "All", img: "/images/hero-pizza.jpg" },
  { label: "Biryani", img: "/images/biryani.jpg" },
  { label: "North Indian", img: "/images/north-indian.jpg" },
  { label: "South Indian", img: "/images/south-indian.jpg" },
  { label: "Chinese", img: "/images/chinese.jpg" },
  { label: "Street Food", img: "/images/street-food.jpg" },
  { label: "Healthy", img: "/images/healthy.jpg" },
  { label: "Desserts", img: "/images/desserts.jpg" },
];

const TRUST_CARDS = [
  {
    title: "Allergy Shield",
    desc: "Deterministic ingredient and cross-contamination checks before cart.",
    href: "/safety",
    icon: ShieldCheck,
    accent: "bg-emerald-100 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300",
  },
  {
    title: "Smart Swaps",
    desc: "Safe, spice-matched dish replacements tailored to your diet.",
    href: "/substitutions",
    icon: Sparkles,
    accent: "bg-violet-100 text-violet-700 dark:bg-violet-950/60 dark:text-violet-300",
  },
  {
    title: "Price Optimizer",
    desc: "Compare kitchen totals and keep every order inside your budget.",
    href: "/optimizer",
    icon: Wallet,
    accent: "bg-amber-100 text-amber-700 dark:bg-amber-950/60 dark:text-amber-300",
  },
  {
    title: "Group Ordering",
    desc: "Coordinate shared meals across dietary rules without confusion.",
    href: "/groups",
    icon: Users,
    accent: "bg-rose-100 text-rose-700 dark:bg-rose-950/60 dark:text-rose-300",
  },
];

export default function LandingPage() {
  const router = useRouter();

  const [finderCity, setFinderCity] = useState("Bengaluru");
  const [finderCuisine, setFinderCuisine] = useState("");
  const [finderQuery, setFinderQuery] = useState("");

  const [activeCategory, setActiveCategory] = useState("All");
  const [restaurants, setRestaurants] = useState<LiveRestaurant[]>([]);
  const [loadingKitchens, setLoadingKitchens] = useState(true);

  useEffect(() => {
    apiFetch<LiveRestaurant[]>("/api/restaurants?limit=48")
      .then((list) => setRestaurants(Array.isArray(list) ? list : []))
      .catch(() => setRestaurants([]))
      .finally(() => setLoadingKitchens(false));
  }, []);

  const filteredKitchens = (
    activeCategory === "All"
      ? restaurants
      : restaurants.filter((r) => r.cuisine.toLowerCase() === activeCategory.toLowerCase())
  ).slice(0, 6);

  function submitFinder(e: React.FormEvent) {
    e.preventDefault();
    const qs = new URLSearchParams();
    if (finderCity) qs.set("city", finderCity);
    if (finderCuisine) qs.set("cuisine", finderCuisine);
    if (finderQuery.trim()) qs.set("search", finderQuery.trim());
    router.push(`/restaurants?${qs.toString()}`);
  }

  return (
    <div className="min-h-screen bg-[var(--bg-page)] text-[var(--text-main)]">
      <TopNavbar showOrderCta={true} />

      <main>
        {/* Home Version 01 Dark Editorial Culinary Hero */}
        <section className="relative overflow-hidden bg-gradient-to-br from-[#17120e] via-[#1b1511] to-[#110d0a] pb-24 pt-12 text-white lg:pb-32 lg:pt-16">
          <div className="pointer-events-none absolute -left-24 top-10 h-80 w-80 rounded-full bg-amber-500/15 blur-3xl" />
          <div className="pointer-events-none absolute right-0 top-0 h-96 w-96 rounded-full bg-red-600/15 blur-3xl" />

          <div className="mx-auto grid max-w-7xl items-center gap-12 px-5 lg:grid-cols-[1.06fr_0.94fr] lg:px-8">
            <div className="animate-fade-up">
              <div className="font-script text-3xl text-amber-400">Best Taste in Town</div>

              <h1 className="mt-2 font-display text-5xl font-black uppercase leading-[0.98] tracking-tight text-white sm:text-6xl lg:text-[4.65rem]">
                Enjoy Our
                <span className="block">
                  Delicious <span className="text-red-500">Food</span>
                </span>
              </h1>

              <div className="mt-6 flex flex-wrap items-center gap-3">
                <span className="inline-flex items-center gap-2 rounded-full bg-red-600 px-4 py-1.5 text-xs font-extrabold uppercase tracking-wider text-white">
                  Fresh Daily
                </span>
                <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-400/35 bg-emerald-500/15 px-4 py-1.5 text-sm font-bold text-emerald-300">
                  <ShieldCheck className="h-4 w-4" /> Allergy Checked
                </span>
                <span className="text-sm font-bold text-amber-300">Dishes from ₹149</span>
              </div>

              <p className="mt-5 max-w-lg text-base leading-relaxed text-stone-200">
                Fresh, hot dishes from 120+ local kitchens across Bengaluru, Mumbai, Delhi, Hyderabad, Chennai, and
                Pune.
              </p>

              <div className="mt-8 flex flex-wrap items-center gap-4">
                <Link
                  href="/restaurants"
                  className="inline-flex items-center gap-2 rounded-2xl bg-red-600 px-7 py-3.5 text-base font-bold text-white shadow-lg shadow-red-600/30 transition hover:bg-red-500"
                >
                  Order Now <ArrowRight className="h-4 w-4" />
                </Link>
                <Link
                  href="/twiggy"
                  className="inline-flex items-center gap-2 rounded-2xl border border-white/25 bg-white/10 px-6 py-3.5 text-base font-bold text-white backdrop-blur transition hover:bg-white hover:text-stone-900"
                >
                  <Mic className="h-4 w-4 text-amber-300" /> Ask Twiggy AI
                </Link>
              </div>
            </div>

            {/* Hero Pizza Centerpiece matching Home Version 01 */}
            <div className="relative mx-auto flex w-full max-w-[470px] items-center justify-center">
              <div className="relative aspect-square w-full max-w-[430px]">
                <div className="h-full w-full overflow-hidden rounded-full border-[10px] border-white/10 shadow-[0_32px_80px_rgba(0,0,0,0.75)]">
                  <img
                    src="/images/hero-pizza.jpg"
                    alt="Wood-fired pizza platter"
                    className="h-full w-full object-cover"
                  />
                </div>
                <div className="absolute -right-2 top-6 rounded-2xl bg-red-600 px-4 py-2.5 text-center text-white shadow-xl">
                  <div className="text-[11px] font-bold uppercase tracking-wider text-red-100">6 Cities</div>
                  <div className="font-display text-xl font-black">120+ Kitchens</div>
                </div>
                <div className="absolute bottom-4 left-0 flex items-center gap-2.5 rounded-2xl bg-white px-4 py-2.5 text-stone-900 shadow-xl">
                  <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-emerald-100 text-emerald-700">
                    <ShieldCheck className="h-4 w-4" />
                  </span>
                  <div>
                    <div className="text-xs font-extrabold">Allergy Safe</div>
                    <div className="text-[11px] font-semibold text-stone-600">Verified Ingredients</div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Overlapping Floating Quick Finder Card (Home Version 01 Bridge) */}
        <section className="relative z-20 mx-auto -mt-14 max-w-6xl px-5 lg:px-8">
          <form
            onSubmit={submitFinder}
            className="rounded-3xl border border-stone-200 bg-white p-6 shadow-lift sm:p-8 dark:border-stone-800 dark:bg-stone-900"
          >
            <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
              <div>
                <div className="font-script text-2xl leading-none text-red-600 dark:text-red-400">Quick Search</div>
                <h2 className="mt-1 font-display text-2xl font-black tracking-tight text-stone-900 sm:text-3xl dark:text-white">
                  Find Your Next Meal
                </h2>
              </div>
              <Link
                href="/twiggy"
                className="inline-flex items-center gap-1.5 rounded-full bg-violet-50 px-4 py-2 text-xs font-bold text-violet-700 transition hover:bg-violet-100 dark:bg-violet-950/60 dark:text-violet-300"
              >
                <Sparkles className="h-3.5 w-3.5" /> Speak to Twiggy AI
              </Link>
            </div>

            <div className="grid gap-3 md:grid-cols-[1fr_1fr_1.4fr_auto]">
              <label className="flex flex-col gap-1.5 text-xs font-bold uppercase tracking-wide text-stone-700 dark:text-stone-200">
                City
                <select
                  value={finderCity}
                  onChange={(e) => setFinderCity(e.target.value)}
                  className="input-field h-12 text-sm font-semibold"
                >
                  <option value="">All Cities</option>
                  <option value="Bengaluru">Bengaluru</option>
                  <option value="Mumbai">Mumbai</option>
                  <option value="Delhi">Delhi</option>
                  <option value="Hyderabad">Hyderabad</option>
                  <option value="Chennai">Chennai</option>
                  <option value="Pune">Pune</option>
                </select>
              </label>

              <label className="flex flex-col gap-1.5 text-xs font-bold uppercase tracking-wide text-stone-700 dark:text-stone-200">
                Cuisine
                <select
                  value={finderCuisine}
                  onChange={(e) => setFinderCuisine(e.target.value)}
                  className="input-field h-12 text-sm font-semibold"
                >
                  <option value="">All Cuisines</option>
                  <option value="South Indian">South Indian</option>
                  <option value="North Indian">North Indian</option>
                  <option value="Biryani">Biryani</option>
                  <option value="Chinese">Chinese</option>
                  <option value="Street Food">Street Food</option>
                  <option value="Healthy">Healthy</option>
                  <option value="Desserts">Desserts</option>
                  <option value="Seafood">Seafood</option>
                </select>
              </label>

              <label className="flex flex-col gap-1.5 text-xs font-bold uppercase tracking-wide text-stone-700 dark:text-stone-200">
                Dish or Restaurant
                <div className="relative">
                  <Search className="pointer-events-none absolute left-3.5 top-4 h-4 w-4 text-stone-400" />
                  <input
                    type="text"
                    value={finderQuery}
                    onChange={(e) => setFinderQuery(e.target.value)}
                    placeholder="Dosa, Biryani, Paneer, Idli..."
                    className="input-field h-12 pl-10 text-sm font-medium"
                  />
                </div>
              </label>

              <div className="flex items-end">
                <button
                  type="submit"
                  className="h-12 w-full rounded-xl bg-red-600 px-8 text-sm font-extrabold text-white shadow-md transition hover:bg-red-500 md:w-auto"
                >
                  Find Food
                </button>
              </div>
            </div>
          </form>
        </section>

        {/* Home Version 02 Photo Promo Mosaic */}
        <section className="mx-auto max-w-7xl px-5 py-16 lg:px-8">
          <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
            <div>
              <div className="font-script text-2xl text-red-600 dark:text-red-400">Handpicked Combos</div>
              <h2 className="mt-0.5 font-display text-3xl font-black tracking-tight sm:text-4xl">
                Featured Cravings
              </h2>
            </div>
            <Link href="/menu" className="btn-secondary text-sm font-bold">
              View All Dishes <ArrowRight className="h-4 w-4" />
            </Link>
          </div>

          <div className="grid gap-4 md:grid-cols-3">
            <Link
              href="/menu"
              className="group relative flex min-h-[260px] flex-col justify-end overflow-hidden rounded-3xl shadow-card transition hover:-translate-y-1 hover:shadow-lift"
            >
              <img
                src="/images/promo-burger.jpg"
                alt="Gourmet Herb Burger"
                className="absolute inset-0 h-full w-full object-cover transition duration-500 group-hover:scale-105"
              />
              <div className="absolute inset-0 bg-gradient-to-t from-black/85 via-black/35 to-transparent" />
              <div className="relative p-6 text-white">
                <span className="inline-block rounded-full bg-amber-400 px-3 py-1 text-xs font-extrabold text-stone-950">
                  Chef Special
                </span>
                <h3 className="mt-2 font-display text-2xl font-black">Smoky Herb Burgers</h3>
                <span className="mt-3 inline-flex items-center gap-1 rounded-xl bg-red-600 px-3.5 py-1.5 text-xs font-bold text-white">
                  Order Now <ArrowUpRight className="h-3.5 w-3.5" />
                </span>
              </div>
            </Link>

            <Link
              href="/restaurants?cuisine=Healthy"
              className="group relative flex min-h-[260px] flex-col justify-end overflow-hidden rounded-3xl shadow-card transition hover:-translate-y-1 hover:shadow-lift"
            >
              <img
                src="/images/healthy.jpg"
                alt="Fresh Harvest Salad Bowl"
                className="absolute inset-0 h-full w-full object-cover transition duration-500 group-hover:scale-105"
              />
              <div className="absolute inset-0 bg-gradient-to-t from-emerald-950/90 via-emerald-900/35 to-transparent" />
              <div className="relative p-6 text-white">
                <span className="inline-block rounded-full bg-emerald-500 px-3 py-1 text-xs font-extrabold text-white">
                  Fresh Bowls
                </span>
                <h3 className="mt-2 font-display text-2xl font-black">Crispy Garden Bowls</h3>
                <span className="mt-3 inline-flex items-center gap-1 rounded-xl bg-white px-3.5 py-1.5 text-xs font-bold text-emerald-900">
                  Explore Salads <ArrowUpRight className="h-3.5 w-3.5" />
                </span>
              </div>
            </Link>

            <Link
              href="/restaurants?cuisine=South+Indian"
              className="group relative flex min-h-[260px] flex-col justify-end overflow-hidden rounded-3xl shadow-card transition hover:-translate-y-1 hover:shadow-lift"
            >
              <img
                src="/images/south-indian.jpg"
                alt="Crispy Masala Dosa"
                className="absolute inset-0 h-full w-full object-cover transition duration-500 group-hover:scale-105"
              />
              <div className="absolute inset-0 bg-gradient-to-t from-amber-950/90 via-amber-950/35 to-transparent" />
              <div className="relative p-6 text-white">
                <span className="inline-block rounded-full bg-amber-400 px-3 py-1 text-xs font-extrabold text-stone-950">
                  South Indian
                </span>
                <h3 className="mt-2 font-display text-2xl font-black">Golden Masala Dosa</h3>
                <span className="mt-3 inline-flex items-center gap-1 rounded-xl bg-stone-950 px-3.5 py-1.5 text-xs font-bold text-white">
                  Browse Kitchens <ArrowUpRight className="h-3.5 w-3.5" />
                </span>
              </div>
            </Link>
          </div>

          <div className="mt-4 grid gap-4 md:grid-cols-2">
            <Link
              href="/restaurants?cuisine=Biryani"
              className="group relative flex min-h-[220px] flex-col justify-end overflow-hidden rounded-3xl shadow-card transition hover:-translate-y-1 hover:shadow-lift"
            >
              <img
                src="/images/biryani.jpg"
                alt="Royal Saffron Biryani"
                className="absolute inset-0 h-full w-full object-cover transition duration-500 group-hover:scale-105"
              />
              <div className="absolute inset-0 bg-gradient-to-r from-black/85 via-black/45 to-transparent" />
              <div className="relative max-w-sm p-7 text-white">
                <div className="font-script text-2xl text-amber-400">Royal Feast</div>
                <h3 className="font-display text-3xl font-black">Saffron Dum Biryani</h3>
                <span className="mt-3 inline-flex items-center gap-1.5 rounded-xl bg-red-600 px-4 py-2 text-xs font-bold text-white">
                  Order Biryani <ArrowRight className="h-3.5 w-3.5" />
                </span>
              </div>
            </Link>

            <Link
              href="/restaurants?cuisine=Desserts"
              className="group relative flex min-h-[220px] flex-col justify-end overflow-hidden rounded-3xl shadow-card transition hover:-translate-y-1 hover:shadow-lift"
            >
              <img
                src="/images/desserts.jpg"
                alt="Artisan Desserts"
                className="absolute inset-0 h-full w-full object-cover transition duration-500 group-hover:scale-105"
              />
              <div className="absolute inset-0 bg-gradient-to-r from-[#1f102e]/90 via-[#1f102e]/45 to-transparent" />
              <div className="relative max-w-sm p-7 text-white">
                <div className="font-script text-2xl text-violet-300">Sweet Cravings</div>
                <h3 className="font-display text-3xl font-black">Warm Berry Crumbles &amp; Treats</h3>
                <span className="mt-3 inline-flex items-center gap-1.5 rounded-xl bg-white px-4 py-2 text-xs font-bold text-stone-900">
                  Explore Desserts <ArrowRight className="h-3.5 w-3.5" />
                </span>
              </div>
            </Link>
          </div>
        </section>

        {/* Home Version 02 Popular Menu Filter Tabs + Real Photos */}
        <section className="border-y border-stone-200/80 bg-white/80 py-16 dark:border-stone-800 dark:bg-stone-950/50">
          <div className="mx-auto max-w-7xl px-5 lg:px-8">
            <div className="text-center">
              <div className="font-script text-2xl text-red-600 dark:text-red-400">Food Items</div>
              <h2 className="mt-0.5 font-display text-3xl font-black tracking-tight sm:text-4xl">Popular Kitchens</h2>
            </div>

            <div className="mt-8 flex flex-wrap justify-center gap-2.5">
              {CATEGORIES.map((cat) => {
                const active = activeCategory === cat.label;
                return (
                  <button
                    key={cat.label}
                    type="button"
                    onClick={() => setActiveCategory(cat.label)}
                    className={`flex items-center gap-2.5 rounded-2xl border px-4 py-2.5 text-sm font-bold transition ${
                      active
                        ? "border-red-600 bg-red-600 text-white shadow-md"
                        : "border-stone-200 bg-white text-stone-800 hover:border-red-300 dark:border-stone-800 dark:bg-stone-900 dark:text-stone-100"
                    }`}
                  >
                    <img src={cat.img} alt="" className="h-7 w-7 rounded-full object-cover" />
                    {cat.label}
                  </button>
                );
              })}
            </div>

            <div className="mt-10 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
              {loadingKitchens
                ? Array.from({ length: 6 }).map((_, idx) => (
                    <div key={idx} className="card-surface overflow-hidden rounded-3xl">
                      <div className="skeleton h-48 w-full" />
                      <div className="space-y-3 p-5">
                        <div className="skeleton h-5 w-2/3 rounded-lg" />
                        <div className="skeleton h-4 w-1/3 rounded-lg" />
                      </div>
                    </div>
                  ))
                : filteredKitchens.map((rest) => (
                    <Link
                      key={rest.id}
                      href={`/restaurants/${rest.id}`}
                      className="card-surface hover-lift group overflow-hidden rounded-3xl"
                    >
                      <div className="relative h-48 w-full overflow-hidden bg-stone-200 dark:bg-stone-900">
                        <img
                          src={getCuisinePhoto(rest.cuisine)}
                          alt={rest.name}
                          className="h-full w-full object-cover transition duration-300 group-hover:scale-105"
                        />
                        <div className="absolute inset-0 bg-gradient-to-t from-black/45 via-transparent to-transparent" />
                        <span
                          className={`absolute left-3 top-3 rounded-full px-3 py-1 text-xs font-bold shadow ${
                            rest.is_open ? "bg-emerald-600 text-white" : "bg-stone-900/90 text-stone-200"
                          }`}
                        >
                          {rest.is_open ? "Open Now" : "Closed"}
                        </span>
                        <span className="absolute bottom-3 right-3 inline-flex items-center gap-1 rounded-full bg-white px-2.5 py-1 text-xs font-extrabold text-stone-900 shadow">
                          <Star className="h-3.5 w-3.5 fill-amber-400 text-amber-400" /> {rest.rating}
                        </span>
                      </div>
                      <div className="p-5">
                        <div className="flex items-start justify-between gap-2">
                          <div>
                            <h3 className="font-display text-lg font-extrabold text-stone-900 dark:text-white">
                              {rest.name}
                            </h3>
                            <p className="mt-0.5 text-sm font-semibold text-stone-600 dark:text-stone-300">
                              {rest.cuisine}
                            </p>
                          </div>
                          <span className="rounded-lg bg-red-50 px-2.5 py-1 text-xs font-extrabold text-red-700 dark:bg-red-950/60 dark:text-red-300">
                            {"₹".repeat(Math.max(1, rest.price_band))}
                          </span>
                        </div>
                        <div className="mt-4 flex items-center justify-between border-t border-stone-100 pt-3 text-xs font-bold text-stone-700 dark:border-stone-800 dark:text-stone-200">
                          <span className="inline-flex items-center gap-1">
                            <MapPin className="h-3.5 w-3.5 text-red-500" /> {rest.city}
                          </span>
                          <span className="inline-flex items-center gap-1">
                            <Clock className="h-3.5 w-3.5 text-amber-500" /> {rest.eta_minutes ?? 30} min
                          </span>
                        </div>
                      </div>
                    </Link>
                  ))}
            </div>
          </div>
        </section>

        {/* Home Version 01 Feature Story + Home Version 03 Trust Grid */}
        <section className="mx-auto max-w-7xl px-5 py-20 lg:px-8">
          <div className="grid items-center gap-12 lg:grid-cols-[0.95fr_1.05fr]">
            <div className="relative grid grid-cols-2 gap-4">
              <img
                src="/images/north-indian.jpg"
                alt="North Indian Paneer Curry"
                className="h-52 w-full rounded-3xl object-cover shadow-card"
              />
              <img
                src="/images/street-food.jpg"
                alt="Crispy Samosas"
                className="mt-8 h-52 w-full rounded-3xl object-cover shadow-card"
              />
              <img
                src="/images/chinese.jpg"
                alt="Spicy Noodle Bowl"
                className="h-44 w-full rounded-3xl object-cover shadow-card"
              />
              <img
                src="/images/seafood.jpg"
                alt="Fresh Coastal Soup Bowl"
                className="mt-4 h-44 w-full rounded-3xl object-cover shadow-card"
              />
              <div className="absolute left-1/2 top-1/2 flex h-28 w-28 -translate-x-1/2 -translate-y-1/2 flex-col items-center justify-center rounded-full border-4 border-white bg-red-600 text-center text-white shadow-lift">
                <Award className="h-5 w-5 text-amber-300" />
                <div className="font-display text-lg font-black leading-tight">3,000+</div>
                <div className="text-[10px] font-bold uppercase tracking-wide">Dishes</div>
              </div>
            </div>

            <div>
              <div className="font-script text-2xl text-red-600 dark:text-red-400">Why Choose Twiggy</div>
              <h2 className="mt-1 font-display text-3xl font-black leading-tight tracking-tight sm:text-5xl">
                Fresh Taste At A Great Price, Only For{" "}
                <span className="text-red-600 dark:text-red-400">Hungry People.</span>
              </h2>
              <p className="mt-4 text-base leading-relaxed text-stone-600 dark:text-stone-300">
                Enjoy authentic dishes with clear ingredient transparency, accurate delivery times, and simple checkout.
              </p>

              <div className="mt-8 grid gap-4 sm:grid-cols-2">
                {TRUST_CARDS.map((card) => {
                  const Icon = card.icon;
                  return (
                    <Link
                      key={card.title}
                      href={card.href}
                      className="card-surface hover-lift flex items-start gap-3.5 rounded-2xl p-4"
                    >
                      <span className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-xl ${card.accent}`}>
                        <Icon className="h-5 w-5" />
                      </span>
                      <div>
                        <h3 className="font-display text-base font-extrabold text-stone-900 dark:text-white">
                          {card.title}
                        </h3>
                        <p className="mt-1 text-xs font-medium leading-relaxed text-stone-600 dark:text-stone-300">
                          {card.desc}
                        </p>
                      </div>
                    </Link>
                  );
                })}
              </div>
            </div>
          </div>
        </section>

        {/* Clean Dark CTA Banner */}
        <section className="mx-auto max-w-7xl px-5 pb-20 lg:px-8">
          <div className="relative overflow-hidden rounded-[2rem] bg-gradient-to-r from-[#17120e] via-[#261a14] to-[#130e0b] px-8 py-14 text-white shadow-lift sm:px-14">
            <div className="pointer-events-none absolute -right-20 -top-20 h-72 w-72 rounded-full bg-red-600/25 blur-3xl" />
            <div className="relative flex flex-col items-start justify-between gap-8 lg:flex-row lg:items-center">
              <div className="max-w-xl">
                <div className="font-script text-2xl text-amber-400">Order Your Way</div>
                <h2 className="mt-1 font-display text-3xl font-black tracking-tight sm:text-4xl">
                  Speak in English, தமிழ், or हिन्दी — Twiggy Finds Your Meal Fast.
                </h2>
              </div>
              <div className="flex flex-wrap gap-3">
                <Link
                  href="/twiggy"
                  className="inline-flex items-center gap-2 rounded-2xl bg-red-600 px-6 py-3.5 text-sm font-bold text-white shadow-md transition hover:bg-red-500"
                >
                  <Mic className="h-4 w-4" /> Talk to Twiggy
                </Link>
                <Link
                  href="/restaurants"
                  className="inline-flex items-center gap-2 rounded-2xl bg-white px-6 py-3.5 text-sm font-bold text-stone-900 transition hover:bg-amber-50"
                >
                  Explore Menu <ArrowUpRight className="h-4 w-4" />
                </Link>
              </div>
            </div>
          </div>
        </section>
      </main>

      {/* Clean Footer */}
      <footer className="border-t border-stone-200 bg-white dark:border-stone-800 dark:bg-[#120f0d]">
        <div className="mx-auto grid max-w-7xl gap-10 px-5 py-12 md:grid-cols-4 lg:px-8">
          <div>
            <Link href="/" className="flex items-center gap-2.5">
              <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-red-600 text-white">
                <UtensilsCrossed className="h-4 w-4" />
              </span>
              <span className="font-display text-xl font-black tracking-tight">Twiggy</span>
            </Link>
            <p className="mt-3 text-sm font-medium leading-relaxed text-stone-600 dark:text-stone-300">
              Fresh food from 120+ local kitchens with clear allergen safety.
            </p>
          </div>

          <div>
            <div className="font-display text-sm font-black uppercase tracking-wider text-stone-900 dark:text-white">
              Order
            </div>
            <ul className="mt-3 flex flex-col gap-2 text-sm font-medium text-stone-600 dark:text-stone-300">
              <li><Link className="hover:text-red-600" href="/restaurants">Restaurants</Link></li>
              <li><Link className="hover:text-red-600" href="/menu">Menu</Link></li>
              <li><Link className="hover:text-red-600" href="/twiggy">Twiggy AI</Link></li>
              <li><Link className="hover:text-red-600" href="/orders">My Orders</Link></li>
            </ul>
          </div>

          <div>
            <div className="font-display text-sm font-black uppercase tracking-wider text-stone-900 dark:text-white">
              Features
            </div>
            <ul className="mt-3 flex flex-col gap-2 text-sm font-medium text-stone-600 dark:text-stone-300">
              <li><Link className="hover:text-red-600" href="/safety">Allergy Shield</Link></li>
              <li><Link className="hover:text-red-600" href="/substitutions">Smart Substitutions</Link></li>
              <li><Link className="hover:text-red-600" href="/optimizer">Price Optimizer</Link></li>
              <li><Link className="hover:text-red-600" href="/groups">Group Dining</Link></li>
            </ul>
          </div>

          <div>
            <div className="font-display text-sm font-black uppercase tracking-wider text-stone-900 dark:text-white">
              Platform
            </div>
            <ul className="mt-3 flex flex-col gap-2 text-sm font-medium text-stone-600 dark:text-stone-300">
              <li><Link className="hover:text-red-600" href="/developer">Developer Console</Link></li>
              <li><Link className="hover:text-red-600" href="/mcp-connect">MCP Connect</Link></li>
              <li><Link className="hover:text-red-600" href="/pilot">Merchant Pilot</Link></li>
              <li><Link className="hover:text-red-600" href="/admin">Analytics</Link></li>
            </ul>
          </div>
        </div>
        <div className="border-t border-stone-200/80 px-5 py-5 text-center text-xs font-semibold text-stone-500 dark:border-stone-800">
          © Twiggy · Fresh &amp; Safe Food Ordering
        </div>
      </footer>
    </div>
  );
}
