"use client";

import React, { useState } from "react";
import { usePathname } from "next/navigation";
import { ShoppingBag, Sparkles, X } from "lucide-react";
import { CartPanel } from "@/components/CartPanel";
import { TopNavbar } from "@/components/TopNavbar";
import { TwiggyAssistant } from "@/components/twiggy/TwiggyAssistant";
import { TwiggyOrb } from "@/components/twiggy/TwiggyOrb";

export function AppShell({
  children,
  showRightCart = true,
}: {
  children: React.ReactNode;
  showRightCart?: boolean;
}) {
  const pathname = usePathname() || "/";
  const [twiggyDrawerOpen, setTwiggyDrawerOpen] = useState(false);
  const [cartDrawerOpen, setCartDrawerOpen] = useState(false);

  return (
    <div className="flex min-h-screen flex-col bg-[var(--bg-page)]">
      <TopNavbar showCartButton={showRightCart} onOpenCart={() => setCartDrawerOpen(true)} />

      {/* Full-Width Workspace + Optional Right Cart Panel */}
      <div className="mx-auto flex w-full max-w-7xl flex-1 gap-6 px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
        <main className="min-w-0 flex-1 animate-fade-up">{children}</main>

        {showRightCart && (
          <aside className="sticky top-24 hidden h-fit max-h-[calc(100vh-7rem)] w-[330px] shrink-0 overflow-y-auto rounded-3xl border border-stone-200/80 bg-white/75 p-4 shadow-card backdrop-blur xl:block dark:border-stone-800 dark:bg-stone-950/60">
            <CartPanel />
          </aside>
        )}
      </div>

      {/* Cart slide-over for viewports below xl */}
      {cartDrawerOpen && (
        <>
          <button
            type="button"
            aria-label="Close cart drawer"
            onClick={() => setCartDrawerOpen(false)}
            className="fixed inset-0 z-40 bg-ink-950/35 backdrop-blur-[2px] xl:hidden"
          />
          <div className="fixed inset-y-0 right-0 z-50 flex w-full max-w-[380px] flex-col border-l border-stone-200 bg-[var(--bg-page)] shadow-2xl xl:hidden dark:border-stone-800">
            <div className="flex items-center justify-between border-b border-stone-200 px-4 py-3 dark:border-stone-800">
              <span className="flex items-center gap-2 text-xs font-bold uppercase tracking-[0.14em] text-stone-500">
                <ShoppingBag className="h-3.5 w-3.5 text-red-600" /> Your cart
              </span>
              <button
                type="button"
                onClick={() => setCartDrawerOpen(false)}
                aria-label="Close cart"
                className="flex h-8 w-8 items-center justify-center rounded-full border border-stone-200 transition hover:bg-stone-100 dark:border-stone-800 dark:hover:bg-stone-800"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="min-h-0 flex-1 overflow-y-auto p-4" onClick={() => setCartDrawerOpen(false)}>
              <CartPanel />
            </div>
          </div>
        </>
      )}

      {/* Floating assistant drawer */}
      {pathname !== "/twiggy" && (
        <>
          <div className="fixed bottom-5 right-5 z-40">
            <TwiggyOrb state="idle" size="md" onClick={() => setTwiggyDrawerOpen((v) => !v)} />
          </div>

          {twiggyDrawerOpen && (
            <>
              <button
                type="button"
                aria-label="Close Twiggy assistant"
                onClick={() => setTwiggyDrawerOpen(false)}
                className="fixed inset-0 z-40 bg-ink-950/30 backdrop-blur-[2px]"
              />
              <div className="fixed inset-y-0 right-0 z-50 flex w-full max-w-[520px] flex-col border-l border-stone-200 bg-[var(--bg-page)] shadow-2xl dark:border-stone-800">
                <div className="flex items-center justify-between border-b border-stone-200 px-5 py-3 dark:border-stone-800">
                  <span className="flex items-center gap-2 text-xs font-bold uppercase tracking-[0.14em] text-stone-500">
                    <Sparkles className="h-3.5 w-3.5 text-violet-600" /> Twiggy Assistant
                  </span>
                  <button
                    type="button"
                    onClick={() => setTwiggyDrawerOpen(false)}
                    aria-label="Close Twiggy drawer"
                    className="flex h-8 w-8 items-center justify-center rounded-full border border-stone-200 transition hover:bg-stone-100 dark:border-stone-800 dark:hover:bg-stone-800"
                  >
                    <X className="h-4 w-4" />
                  </button>
                </div>
                <div className="min-h-0 flex-1 overflow-y-auto p-4">
                  <TwiggyAssistant compact={true} />
                </div>
              </div>
            </>
          )}
        </>
      )}
    </div>
  );
}
