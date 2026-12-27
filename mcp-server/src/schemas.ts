import { z } from "zod";

export const SearchRestaurantsInputShape = {
  city: z.string().optional().describe("City name (Bengaluru, Mumbai, Delhi, Hyderabad, Chennai, Pune)"),
  cuisine: z.string().optional().describe("Cuisine filter (e.g., South Indian, North Indian, Chinese, Biryani, Street Food, Healthy, Desserts, Seafood)"),
  search: z.string().optional().describe("Search query across restaurant name or cuisine"),
  diet: z.enum(["veg", "nonveg", "jain", "eggetarian"]).optional().describe("Dietary restriction override"),
  exclude_allergens: z.array(z.string()).optional().describe("Allergens to exclude"),
  min_rating: z.number().min(0).max(5).optional().describe("Minimum restaurant rating"),
  max_price: z.number().int().positive().optional().describe("Maximum dish price in INR"),
  max_eta: z.number().int().min(5).max(180).optional().describe("Maximum delivery ETA in minutes"),
  is_open: z.boolean().optional().describe("Filter by open/closed status"),
  limit: z.number().int().min(1).max(50).optional().describe("Max restaurants to return"),
};

export const RestaurantSummarySchema = z.object({
  id: z.string(),
  name: z.string(),
  city: z.string(),
  cuisine: z.string(),
  sanitized_description: z.string(),
  has_suspicious_description: z.boolean(),
  rating: z.number(),
  open_hours: z.string(),
  is_open: z.boolean(),
  price_band: z.number(),
  eta_minutes: z.number().nullable().optional(),
  distance_km: z.number().nullable().optional(),
});

export const SearchRestaurantsOutputShape = {
  tool_version: z.string().optional(),
  count: z.number().int(),
  restaurants: z.array(RestaurantSummarySchema),
};

export const GetMenuInputShape = {
  restaurant_id: z.string().min(1).describe("Restaurant ID (e.g., R001)"),
  diet: z.enum(["veg", "nonveg", "jain", "eggetarian"]).optional(),
  exclude_allergens: z.array(z.string()).optional(),
  max_price: z.number().int().positive().optional(),
  max_spice: z.number().int().min(0).max(5).optional(),
  jain_only: z.boolean().optional(),
  safe_only: z.boolean().optional().describe("When true, returns only dishes with safety_status=PASS"),
  search: z.string().optional(),
};

export const DishSummarySchema = z.object({
  id: z.string(),
  restaurant_id: z.string(),
  restaurant_name: z.string().nullable().optional(),
  name: z.string(),
  veg_type: z.string(),
  jain_friendly: z.boolean(),
  spice_level: z.number().int(),
  allergens: z.array(z.string()),
  inferred_risk_tags: z.array(z.string()),
  price: z.number().int(),
  prep_minutes: z.number().int(),
  rating: z.number(),
  safety_status: z.string().nullable().optional(),
  cross_contamination_status: z.string(),
  safety_reason: z.string().nullable().optional(),
});

export const GetMenuOutputShape = {
  tool_version: z.string().optional(),
  restaurant_id: z.string(),
  count: z.number().int(),
  dishes: z.array(DishSummarySchema),
};

export const AddToCartInputShape = {
  dish_id: z.string().min(1).describe("Dish ID (e.g., D0001)"),
  quantity: z.number().int().min(1).max(50).default(1),
  notes: z.string().max(255).optional(),
  acknowledge_unknown_allergen: z.boolean().optional().default(false),
  replace_existing_restaurant_cart: z.boolean().optional().default(false),
};

export const CartItemSchema = z.object({
  id: z.string(),
  dish_id: z.string(),
  dish_name: z.string(),
  veg_type: z.string(),
  jain_friendly: z.boolean(),
  spice_level: z.number().int(),
  allergens: z.array(z.string()),
  quantity: z.number().int(),
  unit_price: z.number().int(),
  line_total: z.number().int(),
  safety_status: z.string(),
  cross_contamination_status: z.string(),
  safety_reason: z.string(),
  notes: z.string().nullable().optional(),
});

export const CartOutputShape = {
  tool_version: z.string().optional(),
  cart_id: z.string(),
  restaurant_id: z.string().nullable(),
  restaurant_name: z.string().nullable(),
  restaurant_is_open: z.boolean().nullable(),
  city: z.string(),
  items: z.array(CartItemSchema),
  subtotal: z.number().int(),
  tax_amount: z.number().int().optional(),
  delivery_fee: z.number().int(),
  discount_amount: z.number().int(),
  total_amount: z.number().int(),
  eta_minutes: z.number().int(),
  safety_status: z.string(),
  cross_contamination_status: z.string(),
  safety_warnings: z.array(z.string()),
  requires_high_value_ack: z.boolean(),
  item_count: z.number().int(),
};

export const ViewCartInputShape = {};

export const PreviewOrderInputShape = {
  delivery_address: z.string().max(255).optional(),
  delivery_city: z.string().max(64).optional(),
  promo_code: z.string().max(32).optional(),
  acknowledge_unknown_allergen: z.boolean().optional().default(false),
};

export const PreviewOrderOutputShape = {
  tool_version: z.string().optional(),
  confirmation_id: z.string(),
  cart_id: z.string(),
  restaurant_id: z.string(),
  restaurant_name: z.string(),
  cart_hash: z.string(),
  items: z.array(CartItemSchema),
  subtotal: z.number().int(),
  tax_amount: z.number().int().optional(),
  delivery_fee: z.number().int(),
  discount_amount: z.number().int(),
  total_amount: z.number().int(),
  eta_minutes: z.number().int(),
  delivery_address: z.string(),
  delivery_city: z.string(),
  safety_status: z.string(),
  cross_contamination_status: z.string(),
  requires_high_value_ack: z.boolean(),
  high_value_threshold: z.number().int(),
  expires_at: z.string(),
  disclaimer: z.string(),
};

export const PlaceOrderInputShape = {
  confirmation_id: z.string().min(8).describe("Confirmation ID returned by preview_order"),
  approved: z.boolean().describe("Must be true only after explicit user confirmation"),
  high_value_approved: z.boolean().optional().default(false).describe("Must be true if total exceeds Rs 2000"),
  acknowledge_unknown_allergen: z.boolean().optional().default(false),
  idempotency_key: z.string().min(4).max(128).optional().describe("Optional Idempotency-Key for safe retry execution"),
};

export const OrderItemSchema = z.object({
  dish_id: z.string(),
  dish_name: z.string(),
  veg_type: z.string(),
  jain_friendly: z.boolean(),
  allergens: z.array(z.string()),
  quantity: z.number().int(),
  unit_price: z.number().int(),
  line_total: z.number().int(),
});

export const OrderEventSchema = z.object({
  from_status: z.string().nullable().optional(),
  to_status: z.string(),
  actor: z.string(),
  message: z.string(),
  created_at: z.string(),
});

export const OrderOutputShape = {
  tool_version: z.string().optional(),
  id: z.string(),
  user_id: z.string(),
  restaurant_id: z.string(),
  restaurant_name: z.string(),
  confirmation_id: z.string(),
  orchestration_session_id: z.string().nullable().optional(),
  status: z.string(),
  subtotal: z.number().int(),
  tax_amount: z.number().int().optional(),
  delivery_fee: z.number().int(),
  discount_amount: z.number().int(),
  total_amount: z.number().int(),
  eta_minutes: z.number().int(),
  delivery_address: z.string(),
  delivery_city: z.string(),
  failure_reason: z.string().nullable().optional(),
  placed_at: z.string(),
  updated_at: z.string(),
  items: z.array(OrderItemSchema),
  events: z.array(OrderEventSchema),
};

export const TrackOrderInputShape = {
  order_id: z.string().min(1).describe("Order ID to track"),
};

export const TrackOrderOutputShape = {
  tool_version: z.string().optional(),
  order_id: z.string(),
  restaurant_id: z.string(),
  restaurant_name: z.string(),
  status: z.string(),
  eta_minutes: z.number().int(),
  remaining_minutes: z.number().int(),
  progress_percent: z.number().int(),
  lifecycle_stages: z.array(z.string()),
  failure_reason: z.string().nullable().optional(),
  events: z.array(OrderEventSchema),
};

export const CancelOrderInputShape = {
  order_id: z.string().min(1).describe("Order ID to cancel"),
  reason: z.string().max(255).optional().default("Cancelled via MCP client"),
};
