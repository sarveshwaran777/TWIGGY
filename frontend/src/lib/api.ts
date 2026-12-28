export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000").replace(/\/+$/, "");
export const MCP_URL = process.env.NEXT_PUBLIC_MCP_URL || "http://127.0.0.1:8080/mcp";

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem("twiggy_genie_token");
}

export function setStoredToken(token: string | null): void {
  if (typeof window === "undefined") return;
  if (token) {
    localStorage.setItem("twiggy_genie_token", token);
  } else {
    localStorage.removeItem("twiggy_genie_token");
  }
}

export async function apiFetch<T = unknown>(
  path: string,
  options: {
    method?: "GET" | "POST" | "PATCH" | "DELETE";
    body?: unknown;
    token?: string | null;
  } = {}
): Promise<T> {
  const token = options.token !== undefined ? options.token : getStoredToken();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
  };
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const res = await fetch(`${API_URL}${path}`, {
    method: options.method || "GET",
    headers,
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
  });

  const text = await res.text();
  let data: unknown = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }

  if (!res.ok) {
    const msg =
      data && typeof data === "object" && "detail" in data
        ? String((data as { detail: unknown }).detail)
        : `Request failed (${res.status})`;
    throw new Error(msg);
  }
  return data as T;
}

export interface UserProfile {
  user_id: string;
  email: string;
  full_name: string;
  is_eval_user: boolean;
  is_admin: boolean;
  address_line: string;
  city: string;
  lat: number | null;
  lng: number | null;
  diet: "all" | "veg" | "nonveg" | "jain" | "eggetarian";
  allergens: string[];
  default_budget: number;
  spice_tolerance: number;
  memory_enabled: boolean;
}

export interface CartItem {
  id: string;
  dish_id: string;
  dish_name: string;
  veg_type: string;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  quantity: number;
  unit_price: number;
  line_total: number;
  safety_status: string;
  cross_contamination_status: string;
  safety_reason: string;
  notes?: string | null;
}

export interface CartData {
  cart_id: string;
  restaurant_id: string | null;
  restaurant_name: string | null;
  restaurant_is_open: boolean | null;
  city: string;
  items: CartItem[];
  subtotal: number;
  tax_amount?: number;
  delivery_fee: number;
  discount_amount: number;
  total_amount: number;
  eta_minutes: number;
  safety_status: string;
  cross_contamination_status: string;
  safety_warnings: string[];
  requires_high_value_ack: boolean;
  item_count: number;
}
