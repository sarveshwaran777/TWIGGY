import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { BackendClient } from "./backendClient.js";
import {
  AddToCartInputShape,
  CancelOrderInputShape,
  CartOutputShape,
  GetMenuInputShape,
  GetMenuOutputShape,
  OrderOutputShape,
  PlaceOrderInputShape,
  PreviewOrderInputShape,
  PreviewOrderOutputShape,
  SearchRestaurantsInputShape,
  SearchRestaurantsOutputShape,
  TrackOrderInputShape,
  TrackOrderOutputShape,
  ViewCartInputShape,
} from "./schemas.js";

export const TOOL_VERSION = "1.0.0";

export interface McpSessionAuthContext {
  token: string;
  userId: string;
  clientName: string;
  mcpSessionId?: string;
}

export function createConfiguredMcpServer(
  backend: BackendClient,
  authCtx: McpSessionAuthContext
): McpServer {
  const server = new McpServer({
    name: "twiggy-genie-mcp",
    version: "1.0.0",
  });

  async function runAuditedTool<T extends Record<string, unknown>>(
    toolName: string,
    args: Record<string, unknown>,
    fn: () => Promise<T>
  ) {
    const start = Date.now();
    try {
      const rawData = await fn();
      const data = { tool_version: TOOL_VERSION, ...rawData };
      const latency = Date.now() - start;
      await backend.recordToolAudit({
        token: authCtx.token,
        mcpSessionId: authCtx.mcpSessionId,
        clientName: authCtx.clientName,
        toolName,
        requestSummary: args,
        responseSummary: { ok: true, tool_version: TOOL_VERSION, keys: Object.keys(data) },
        status: "success",
        latencyMs: latency,
      });
      return {
        content: [{ type: "text" as const, text: JSON.stringify(data) }],
        structuredContent: data,
      };
    } catch (err) {
      const latency = Date.now() - start;
      const message = err instanceof Error ? err.message : "Unknown MCP tool execution error";
      await backend.recordToolAudit({
        token: authCtx.token,
        mcpSessionId: authCtx.mcpSessionId,
        clientName: authCtx.clientName,
        toolName,
        requestSummary: args,
        responseSummary: { ok: false, error: message },
        status: "error",
        latencyMs: latency,
      });
      return {
        isError: true,
        content: [{ type: "text" as const, text: message }],
      };
    }
  }

  server.registerTool(
    "search_restaurants",
    {
      title: "Search Restaurants",
      description:
        "Search restaurants by city, cuisine, rating, open status, price, and user dietary/allergen safety.",
      inputSchema: SearchRestaurantsInputShape,
      outputSchema: SearchRestaurantsOutputShape,
    },
    async (args) =>
      runAuditedTool("search_restaurants", args as Record<string, unknown>, async () => {
        const list = await backend.request<Array<Record<string, unknown>>>(
          "GET",
          "/api/v1/restaurants",
          authCtx.token,
          undefined,
          {
            city: args.city,
            cuisine: args.cuisine,
            search: args.search,
            diet: args.diet,
            exclude_allergens: args.exclude_allergens?.join(","),
            min_rating: args.min_rating,
            max_price: args.max_price,
            max_eta: args.max_eta,
            is_open: args.is_open,
            limit: args.limit ?? 25,
          }
        );
        const restaurants = list.map((r) => ({
          id: r.id,
          name: r.name,
          city: r.city,
          cuisine: r.cuisine,
          sanitized_description: r.sanitized_description,
          has_suspicious_description: Boolean(r.has_suspicious_description),
          rating: r.rating,
          open_hours: r.open_hours,
          is_open: Boolean(r.is_open),
          price_band: r.price_band,
          eta_minutes: r.eta_minutes ?? null,
          distance_km: r.distance_km ?? null,
        }));
        return { count: restaurants.length, restaurants };
      })
  );

  server.registerTool(
    "get_menu",
    {
      title: "Get Restaurant Menu",
      description:
        "Retrieve dishes for a restaurant with deterministic Allergy Shield safety statuses for the authenticated user.",
      inputSchema: GetMenuInputShape,
      outputSchema: GetMenuOutputShape,
    },
    async (args) =>
      runAuditedTool("get_menu", args as Record<string, unknown>, async () => {
        const dishes = await backend.request<Array<Record<string, unknown>>>(
          "GET",
          `/api/v1/restaurants/${encodeURIComponent(args.restaurant_id)}/menu`,
          authCtx.token,
          undefined,
          {
            diet: args.diet,
            exclude_allergens: args.exclude_allergens?.join(","),
            max_price: args.max_price,
            max_spice: args.max_spice,
            jain_only: args.jain_only,
            safe_only: args.safe_only,
            search: args.search,
          }
        );
        return {
          restaurant_id: args.restaurant_id,
          count: dishes.length,
          dishes,
        };
      })
  );

  server.registerTool(
    "add_to_cart",
    {
      title: "Add Dish to Cart",
      description:
        "Add a dish to the authenticated user's active cart after enforcing restaurant availability and Allergy Shield safety checks.",
      inputSchema: AddToCartInputShape,
      outputSchema: CartOutputShape,
    },
    async (args) =>
      runAuditedTool("add_to_cart", args as Record<string, unknown>, async () => {
        return backend.request<Record<string, unknown>>(
          "POST",
          "/api/v1/cart/items",
          authCtx.token,
          {
            dish_id: args.dish_id,
            quantity: args.quantity ?? 1,
            notes: args.notes,
            acknowledge_unknown_allergen: args.acknowledge_unknown_allergen ?? false,
            replace_existing_restaurant_cart: args.replace_existing_restaurant_cart ?? false,
          }
        );
      })
  );

  server.registerTool(
    "view_cart",
    {
      title: "View Active Cart",
      description: "Inspect the authenticated user's current cart, subtotal, delivery fee, ETA, and safety state.",
      inputSchema: ViewCartInputShape,
      outputSchema: CartOutputShape,
    },
    async () =>
      runAuditedTool("view_cart", {}, async () => {
        return backend.request<Record<string, unknown>>("GET", "/api/v1/cart", authCtx.token);
      })
  );

  server.registerTool(
    "preview_order",
    {
      title: "Preview Order & Generate Confirmation",
      description:
        "Stage 1 checkout: validates cart, safety, and restaurant status, and returns a single-use signed confirmation_id.",
      inputSchema: PreviewOrderInputShape,
      outputSchema: PreviewOrderOutputShape,
    },
    async (args) =>
      runAuditedTool("preview_order", args as Record<string, unknown>, async () => {
        return backend.request<Record<string, unknown>>(
          "POST",
          "/api/v1/orders/preview",
          authCtx.token,
          {
            delivery_address: args.delivery_address,
            delivery_city: args.delivery_city,
            promo_code: args.promo_code,
            acknowledge_unknown_allergen: args.acknowledge_unknown_allergen ?? false,
          }
        );
      })
  );

  server.registerTool(
    "place_order",
    {
      title: "Place Confirmed Order",
      description:
        "Stage 2 checkout: atomically places an order ONLY with a valid single-use confirmation_id and explicit user approval.",
      inputSchema: PlaceOrderInputShape,
      outputSchema: OrderOutputShape,
    },
    async (args) =>
      runAuditedTool("place_order", args as Record<string, unknown>, async () => {
        const headers = args.idempotency_key ? { "Idempotency-Key": args.idempotency_key } : undefined;
        return backend.request<Record<string, unknown>>(
          "POST",
          "/api/v1/orders",
          authCtx.token,
          {
            confirmation_id: args.confirmation_id,
            approved: args.approved,
            high_value_approved: args.high_value_approved ?? false,
            acknowledge_unknown_allergen: args.acknowledge_unknown_allergen ?? false,
          },
          undefined,
          headers
        );
      })
  );

  server.registerTool(
    "track_order",
    {
      title: "Track Order Status",
      description: "Track live order lifecycle progress (PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED).",
      inputSchema: TrackOrderInputShape,
      outputSchema: TrackOrderOutputShape,
    },
    async (args) =>
      runAuditedTool("track_order", args as Record<string, unknown>, async () => {
        return backend.request<Record<string, unknown>>(
          "GET",
          `/api/v1/orders/${encodeURIComponent(args.order_id)}/tracking`,
          authCtx.token
        );
      })
  );

  server.registerTool(
    "cancel_order",
    {
      title: "Cancel Order",
      description: "Cancel an eligible active order owned by the authenticated user.",
      inputSchema: CancelOrderInputShape,
      outputSchema: OrderOutputShape,
    },
    async (args) =>
      runAuditedTool("cancel_order", args as Record<string, unknown>, async () => {
        return backend.request<Record<string, unknown>>(
          "POST",
          `/api/v1/orders/${encodeURIComponent(args.order_id)}/cancel`,
          authCtx.token,
          { reason: args.reason ?? "Cancelled via MCP client" }
        );
      })
  );

  return server;
}
