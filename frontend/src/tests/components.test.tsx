import React from "react";
import { describe, it, expect, afterEach } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";

afterEach(() => {
  cleanup();
  authState.token = null;
  authState.profile = null;
});
import { DietBadge, EmptyState, ErrorBanner, SafetyBadge } from "@/components/ui";
import { getCuisineImage } from "@/lib/cuisine-art";

import { vi } from "vitest";
import { ApprovalCard } from "@/components/twiggy/ApprovalCard";
import { FoodCards } from "@/components/twiggy/FoodCards";
import { TwiggyOrb } from "@/components/twiggy/TwiggyOrb";
import { TwiggyAssistant } from "@/components/twiggy/TwiggyAssistant";
import { PostLoginFilterBar } from "@/components/PostLoginFilterBar";
import AuthPage from "@/app/auth/page";

const authState = vi.hoisted(() => ({
  token: null as string | null,
  profile: null as Record<string, unknown> | null,
}));

vi.mock("next/link", () => ({
  default: ({
    href,
    children,
    ...rest
  }: {
    href: string;
    children: React.ReactNode;
    [key: string]: unknown;
  }) => (
    <a href={href} {...rest}>
      {children}
    </a>
  ),
}));

vi.mock("next/navigation", () => ({
  usePathname: () => "/twiggy",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

vi.mock("@/lib/auth-context", () => ({
  useAuth: () => ({
    token: authState.token,
    profile: authState.profile,
    cart: null,
    refreshCart: vi.fn(),
    refreshProfile: vi.fn(),
    loginWithToken: vi.fn(),
    logout: vi.fn(),
    notify: vi.fn(),
    theme: "light",
    toggleTheme: vi.fn(),
  }),
}));

describe("Twiggy Genie UI Safety & Diet Components", () => {
  it("renders PASS, BLOCKED, and UNKNOWN safety badges distinctly", () => {
    const { rerender } = render(<SafetyBadge status="PASS" />);
    expect(screen.getByText("PASS")).toBeTruthy();

    rerender(<SafetyBadge status="BLOCKED" />);
    expect(screen.getByText("BLOCKED")).toBeTruthy();

    rerender(<SafetyBadge status="UNKNOWN" />);
    expect(screen.getByText("UNKNOWN")).toBeTruthy();
  });

  it("renders veg and jain diet badges accurately", () => {
    render(<DietBadge vegType="veg" jain={true} />);
    expect(screen.getByText("veg")).toBeTruthy();
    expect(screen.getByText("JAIN")).toBeTruthy();
  });

  it("renders ErrorBanner, EmptyState, and resolves cuisine art paths", () => {
    render(<ErrorBanner message="Rate limit exceeded" />);
    expect(screen.getByText("Rate limit exceeded")).toBeTruthy();

    render(<EmptyState title="No Orders" description="Start with Genie" />);
    expect(screen.getByText("No Orders")).toBeTruthy();

    expect(getCuisineImage("Biryani")).toBe("/images/biryani.svg");
    expect(getCuisineImage("UnknownCuisine")).toBe("/images/south-indian.svg");
  });

  it("renders multilingual English/Hindi/Tamil voice controls and sample prompts in TwiggyAssistant", () => {
    render(<TwiggyAssistant />);
    expect(screen.getByText("Auto")).toBeTruthy();
    expect(screen.getByText("हिन्दी")).toBeTruthy();
    expect(screen.getByText("Voice On")).toBeTruthy();
    expect(screen.getByText(/मुझे 300 रुपये के अंदर/)).toBeTruthy();
    expect(screen.getByLabelText("Start voice command")).toBeTruthy();
  });

  it("renders TwiggyOrb, ApprovalCard decisions, and Tamil/Tanglish/English JARVIS assistant", () => {
    render(<TwiggyOrb state="thinking" />);
    expect(screen.getByLabelText("Twiggy Assistant Orb (thinking)")).toBeTruthy();

    const onConfirm = vi.fn();
    const onCancel = vi.fn();
    render(
      <ApprovalCard
        proposal={{
          proposal_id: "p1",
          action: "add_to_cart",
          status: "PENDING",
          arguments: { dish_id: "D0001", quantity: 1 },
          preview_summary: {
            dish_name: "Masala Dosa",
            restaurant_name: "Udupi House",
            estimated_line_total: 140,
            safety_status: "PASS",
            cross_contamination_status: "UNKNOWN",
          },
          idempotency_key: "k1",
          expires_at: "2026-12-27T01:00:00Z",
        }}
        onConfirm={onConfirm}
        onCancel={onCancel}
      />
    );
    expect(screen.getByText("Confirm Cart Update")).toBeTruthy();
    expect(screen.getByText(/Cross-contamination status is UNKNOWN/)).toBeTruthy();

    render(
      <FoodCards
        items={[
          {
            dish_id: "D0001",
            dish_name: "Masala Dosa",
            restaurant_id: "R001",
            restaurant_name: "Udupi House",
            cuisine: "South Indian",
            veg_type: "veg",
            jain_friendly: false,
            price: 140,
            eta_minutes: 25,
            safety_status: "PASS",
            cross_contamination_status: "UNKNOWN",
          },
        ]}
        onProposeAdd={vi.fn()}
      />
    );
    expect(screen.getByText("Cross-contam: UNKNOWN")).toBeTruthy();

    render(
      <ApprovalCard
        proposal={{
          proposal_id: "p2",
          action: "update_cart_item",
          status: "PENDING",
          arguments: { cart_item_id: "c1", quantity: 3 },
          preview_summary: { dish_name: "Paneer Curry", old_quantity: 1, new_quantity: 3, quantity: 3, estimated_line_total: 420, safety_status: "PASS" },
          idempotency_key: "k2",
          expires_at: "2026-12-27T01:00:00Z",
        }}
        onConfirm={onConfirm}
        onCancel={onCancel}
      />
    );
    expect(screen.getByText(/Update 1x → 3x/)).toBeTruthy();

    render(
      <ApprovalCard
        proposal={{
          proposal_id: "p3",
          action: "remove_cart_item",
          status: "PENDING",
          arguments: { cart_item_id: "c1" },
          preview_summary: { dish_name: "Pani Puri", removed_quantity: 2, quantity: 2 },
          idempotency_key: "k3",
          expires_at: "2026-12-27T01:00:00Z",
        }}
        onConfirm={onConfirm}
        onCancel={onCancel}
      />
    );
    expect(screen.getByText(/Remove 2x/)).toBeTruthy();

    render(<TwiggyAssistant />);
    expect(screen.getByText("Twiggy AI")).toBeTruthy();
    expect(screen.getByText("தமிழ்")).toBeTruthy();
    expect(screen.getByText(/Verkadalai illaama veg saapadu kaattu/)).toBeTruthy();
  });

  it("omits Diet during signup/login and exposes Diet/City/Budget filters after login", () => {
    render(<AuthPage />);
    expect(screen.queryByText("Diet")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /Create Account/i }));
    expect(screen.getByLabelText("Full name")).toBeTruthy();
    expect(screen.queryByLabelText("Diet")).toBeNull();

    authState.token = "tok-123";
    authState.profile = {
      user_id: "u1",
      email: "u@example.com",
      full_name: "Kavya Nair",
      is_eval_user: false,
      is_admin: false,
      address_line: "Indiranagar",
      city: "Bengaluru",
      lat: null,
      lng: null,
      diet: "all",
      allergens: [],
      default_budget: 500,
      spice_tolerance: 3,
      memory_enabled: true,
    };
    render(<PostLoginFilterBar />);
    expect(screen.getByText("All Food")).toBeTruthy();
    expect(screen.getByText("Veg")).toBeTruthy();
    expect(screen.getByText("Non-Veg")).toBeTruthy();
    expect(screen.getByText("Jain")).toBeTruthy();
    expect(screen.getByText("Eggetarian")).toBeTruthy();
    expect(screen.getByText("Decide diet filter anytime")).toBeTruthy();
  });
});
