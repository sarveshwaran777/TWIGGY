import { spawn, ChildProcess } from "node:child_process";
import http from "node:http";
import net from "node:net";
import path from "node:path";
import { describe, it, expect, beforeAll, afterAll } from "vitest";
import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { StreamableHTTPClientTransport } from "@modelcontextprotocol/sdk/client/streamableHttp.js";

let backendProc: ChildProcess | null = null;
let mcpServer: http.Server | null = null;
let mcpUrl = "";
const backendUrl = "http://127.0.0.1:8123";

async function waitForHealth(url: string, timeoutMs = 15000): Promise<void> {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      const res = await fetch(url);
      if (res.ok) return;
    } catch {
      // wait
    }
    await new Promise((r) => setTimeout(r, 250));
  }
  throw new Error(`Timed out waiting for ${url}`);
}

async function getEvalToken(profile: { diet: string; allergens: string[]; city: string; budget: number }): Promise<string> {
  const res = await fetch(`${backendUrl}/api/eval/token`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(profile),
  });
  expect(res.status).toBe(200);
  const data = (await res.json()) as { token: string };
  return data.token;
}

describe("Twiggy Genie Remote MCP Server (Streamable HTTP)", () => {
  beforeAll(async () => {
    const backendDir = path.resolve(process.cwd(), "..", "backend");
    backendProc = spawn("python", ["-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8123"], {
      cwd: backendDir,
      env: { ...process.env, SIMULATOR_ENABLED: "false" },
      stdio: "ignore",
    });
    await waitForHealth(`${backendUrl}/api/health`);

    const { createMcpApp } = await import("../src/index.js");
    const { app } = createMcpApp(backendUrl);
    await new Promise<void>((resolve) => {
      mcpServer = app.listen(0, "127.0.0.1", () => {
        const addr = mcpServer!.address() as { port: number };
        mcpUrl = `http://127.0.0.1:${addr.port}/mcp`;
        resolve();
      });
    });
  }, 25000);

  afterAll(async () => {
    if (mcpServer) {
      await new Promise<void>((resolve) => mcpServer!.close(() => resolve()));
    }
    if (backendProc) {
      backendProc.kill();
    }
  });

  it("rejects unauthenticated requests to /mcp with 401", async () => {
    const res = await fetch(mcpUrl, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ jsonrpc: "2.0", id: 1, method: "initialize", params: {} }),
    });
    expect(res.status).toBe(401);
  });

  it("exposes all 8 mandatory tools and executes a full authenticated commerce lifecycle", async () => {
    const token = await getEvalToken({
      diet: "veg",
      allergens: ["peanut"],
      city: "Bengaluru",
      budget: 500,
    });

    const client = new Client({ name: "vitest-external-client", version: "1.0.0" });
    const transport = new StreamableHTTPClientTransport(new URL(mcpUrl), {
      requestInit: {
        headers: {
          Authorization: `Bearer ${token}`,
          "x-mcp-client": "vitest-external-client",
        },
      },
    });
    await client.connect(transport);

    const listed = await client.listTools();
    const names = listed.tools.map((t) => t.name).sort();
    expect(names).toEqual([
      "add_to_cart",
      "cancel_order",
      "get_menu",
      "place_order",
      "preview_order",
      "search_restaurants",
      "track_order",
      "view_cart",
    ]);

    // 1. Search Bengaluru restaurants
    const searchRes = await client.callTool({
      name: "search_restaurants",
      arguments: { city: "Bengaluru", is_open: true, diet: "veg" },
    });
    expect(searchRes.isError).not.toBe(true);
    const searchData = searchRes.structuredContent as { count: number; restaurants: Array<{ id: string }> };
    expect(searchData.count).toBeGreaterThan(0);

    // 2. Get menu for R001 and verify safety blocking on non-veg D0002 & peanut D0010
    const menuRes = await client.callTool({
      name: "get_menu",
      arguments: { restaurant_id: "R001" },
    });
    const menuData = menuRes.structuredContent as { dishes: Array<{ id: string; safety_status: string }> };
    expect(menuData.dishes.length).toBe(25);

    const blockedAdd = await client.callTool({
      name: "add_to_cart",
      arguments: { dish_id: "D0010", quantity: 1 },
    });
    expect(blockedAdd.isError).toBe(true);

    // 3. Add a deterministic PASS dish (D0453 Schezwan Fried Rice in Bengaluru)
    const addRes = await client.callTool({
      name: "add_to_cart",
      arguments: { dish_id: "D0453", quantity: 1 },
    });
    expect(addRes.isError).not.toBe(true);

    // 4. View cart
    const cartRes = await client.callTool({ name: "view_cart", arguments: {} });
    const cartData = cartRes.structuredContent as { item_count: number; safety_status: string };
    expect(cartData.item_count).toBe(1);
    expect(cartData.safety_status).toBe("PASS");

    // 5. Preview order
    const previewRes = await client.callTool({ name: "preview_order", arguments: {} });
    expect(previewRes.isError).not.toBe(true);
    const previewData = previewRes.structuredContent as {
      confirmation_id: string;
      tax_amount?: number;
      tool_version?: string;
    };
    expect(previewData.confirmation_id).toMatch(/^cnf_/);
    expect(previewData.tool_version).toBe("1.0.0");
    expect(previewData.tax_amount).toBeGreaterThan(0);

    // 6. Place order with explicit approval + idempotency_key deduplication
    const idemKey = `mcp_idem_${Date.now()}`;
    const placeRes = await client.callTool({
      name: "place_order",
      arguments: {
        confirmation_id: previewData.confirmation_id,
        approved: true,
        idempotency_key: idemKey,
      },
    });
    expect(placeRes.isError).not.toBe(true);
    const orderData = placeRes.structuredContent as { id: string; status: string; tool_version?: string };
    expect(orderData.status).toBe("PLACED");
    expect(orderData.tool_version).toBe("1.0.0");

    // Replaying place_order with the same Idempotency-Key returns the same order id
    const placeReplayRes = await client.callTool({
      name: "place_order",
      arguments: {
        confirmation_id: previewData.confirmation_id,
        approved: true,
        idempotency_key: idemKey,
      },
    });
    expect(placeReplayRes.isError).not.toBe(true);
    expect((placeReplayRes.structuredContent as { id: string }).id).toBe(orderData.id);

    // 7. Track order
    const trackRes = await client.callTool({
      name: "track_order",
      arguments: { order_id: orderData.id },
    });
    expect((trackRes.structuredContent as { status: string }).status).toBe("PLACED");

    // 8. Cancel order
    const cancelRes = await client.callTool({
      name: "cancel_order",
      arguments: { order_id: orderData.id, reason: "MCP test cleanup" },
    });
    expect((cancelRes.structuredContent as { status: string }).status).toBe("CANCELLED");

    // 9. Verify MCP audit log recorded the calls
    const auditRes = await fetch(`${backendUrl}/api/mcp/audit`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    const audits = (await auditRes.json()) as Array<{ tool_name: string }>;
    expect(audits.length).toBeGreaterThanOrEqual(8);

    await transport.close();
  }, 25000);

  it("enforces strict cross-user isolation on MCP sessions and orders", async () => {
    const tokenA = await getEvalToken({ diet: "veg", allergens: [], city: "Bengaluru", budget: 500 });
    const tokenB = await getEvalToken({ diet: "veg", allergens: [], city: "Bengaluru", budget: 500 });

    const clientA = new Client({ name: "client-a", version: "1.0.0" });
    const transportA = new StreamableHTTPClientTransport(new URL(mcpUrl), {
      requestInit: { headers: { Authorization: `Bearer ${tokenA}` } },
    });
    await clientA.connect(transportA);

    await clientA.callTool({ name: "add_to_cart", arguments: { dish_id: "D0001", quantity: 1 } });
    const prevA = await clientA.callTool({ name: "preview_order", arguments: {} });
    const confA = (prevA.structuredContent as { confirmation_id: string }).confirmation_id;
    const placedA = await clientA.callTool({
      name: "place_order",
      arguments: { confirmation_id: confA, approved: true },
    });
    const orderA = (placedA.structuredContent as { id: string }).id;

    // User B tries to track User A's order -> must fail
    const clientB = new Client({ name: "client-b", version: "1.0.0" });
    const transportB = new StreamableHTTPClientTransport(new URL(mcpUrl), {
      requestInit: { headers: { Authorization: `Bearer ${tokenB}` } },
    });
    await clientB.connect(transportB);

    const trackAttempt = await clientB.callTool({
      name: "track_order",
      arguments: { order_id: orderA },
    });
    expect(trackAttempt.isError).toBe(true);

    // User B tries to hijack User A's mcp-session-id -> must fail with 403
    const sessionA = transportA.sessionId!;
    const hijackRes = await fetch(mcpUrl, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${tokenB}`,
        "mcp-session-id": sessionA,
      },
      body: JSON.stringify({ jsonrpc: "2.0", id: 99, method: "tools/list", params: {} }),
    });
    expect(hijackRes.status).toBe(403);

    await transportA.close();
    await transportB.close();
  }, 25000);

  it("enforces per-user rate limiting on /mcp with HTTP 429", async () => {
    const token = await getEvalToken({ diet: "veg", allergens: [], city: "Bengaluru", budget: 500 });
    const { createMcpApp } = await import("../src/index.js");
    const { app } = createMcpApp(backendUrl, { rateLimitMax: 2, rateLimitWindowMs: 60000 });
    let rlUrl = "";
    const srv = await new Promise<http.Server>((resolve) => {
      const s = app.listen(0, "127.0.0.1", () => {
        const addr = s.address() as { port: number };
        rlUrl = `http://127.0.0.1:${addr.port}/mcp`;
        resolve(s);
      });
    });

    try {
      const statuses: number[] = [];
      for (let i = 0; i < 3; i++) {
        const r = await fetch(rlUrl, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Accept: "application/json, text/event-stream",
            Authorization: `Bearer ${token}`,
          },
          body: JSON.stringify({ jsonrpc: "2.0", id: i + 1, method: "tools/list", params: {} }),
        });
        statuses.push(r.status);
      }
      expect(statuses[2]).toBe(429);
    } finally {
      await new Promise<void>((resolve) => srv.close(() => resolve()));
    }
  }, 15000);

  it("supports distributed Redis RESP rate limiting over TCP with seamless memory fallback", async () => {
    const token = await getEvalToken({ diet: "veg", allergens: [], city: "Bengaluru", budget: 500 });
    const counts = new Map<string, number>();
    const fakeRedis = net.createServer((socket) => {
      socket.on("data", (buf) => {
        const raw = buf.toString("utf8");
        const out: string[] = [];
        const cmds = raw.split("*").filter(Boolean);
        for (const cmdRaw of cmds) {
          const lines = cmdRaw.split("\r\n");
          const op = (lines[2] || "").toUpperCase();
          const key = lines[4] || "";
          if (op === "INCR") {
            const nxt = (counts.get(key) || 0) + 1;
            counts.set(key, nxt);
            out.push(`:${nxt}\r\n`);
          } else if (op === "EXPIRE") {
            out.push(":1\r\n");
          } else {
            out.push("+OK\r\n");
          }
        }
        socket.end(out.join(""));
      });
    });

    await new Promise<void>((resolve) => fakeRedis.listen(0, "127.0.0.1", () => resolve()));
    const rAddr = fakeRedis.address() as { port: number };
    const { createMcpApp } = await import("../src/index.js");
    const { app } = createMcpApp(backendUrl, {
      rateLimitMax: 2,
      rateLimitWindowMs: 60000,
      redisUrl: `redis://127.0.0.1:${rAddr.port}/0`,
    });

    let mcpRlUrl = "";
    let healthUrl = "";
    const srv = await new Promise<http.Server>((resolve) => {
      const s = app.listen(0, "127.0.0.1", () => {
        const addr = s.address() as { port: number };
        mcpRlUrl = `http://127.0.0.1:${addr.port}/mcp`;
        healthUrl = `http://127.0.0.1:${addr.port}/health`;
        resolve(s);
      });
    });

    try {
      const reqOnce = (id: number) =>
        fetch(mcpRlUrl, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Accept: "application/json, text/event-stream",
            Authorization: `Bearer ${token}`,
          },
          body: JSON.stringify({ jsonrpc: "2.0", id, method: "tools/list", params: {} }),
        });

      const r1 = await reqOnce(1);
      const r2 = await reqOnce(2);
      const r3 = await reqOnce(3);
      expect(r1.status).toBe(200);
      expect(r2.status).toBe(200);
      expect(r3.status).toBe(429);

      const hRes = (await (await fetch(healthUrl)).json()) as { rate_limiting: { redis_ops: number } };
      expect(hRes.rate_limiting.redis_ops).toBeGreaterThanOrEqual(3);

      // Kill TCP Redis server -> automatic memory fallback must allow requests without 5xx crash
      await new Promise<void>((resolve) => fakeRedis.close(() => resolve()));
      const r4 = await reqOnce(4);
      expect(r4.status).toBe(200);
    } finally {
      await new Promise<void>((resolve) => srv.close(() => resolve()));
      try {
        fakeRedis.close();
      } catch {
        // ignore if already closed
      }
    }
  }, 15000);
});
