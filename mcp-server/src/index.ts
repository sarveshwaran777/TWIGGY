import { randomUUID } from "node:crypto";
import cors from "cors";
import express, { Request, Response } from "express";
import { StreamableHTTPServerTransport } from "@modelcontextprotocol/sdk/server/streamableHttp.js";
import { isInitializeRequest } from "@modelcontextprotocol/sdk/types.js";
import { BackendApiError, BackendClient, BackendProfile } from "./backendClient.js";
import { McpRateLimiter } from "./rateLimiter.js";
import { createConfiguredMcpServer, McpSessionAuthContext, TOOL_VERSION } from "./tools.js";

interface SessionEntry {
  transport: StreamableHTTPServerTransport;
  userId: string;
  authCtx: McpSessionAuthContext;
}

export interface McpAppOptions {
  rateLimitMax?: number;
  rateLimitWindowMs?: number;
  redisUrl?: string;
}

export function createMcpApp(backendBaseUrl?: string, options: McpAppOptions = {}) {
  const app = express();
  const backend = new BackendClient(backendBaseUrl);
  const sessions = new Map<string, SessionEntry>();
  const rateLimitMax = options.rateLimitMax ?? Number(process.env.MCP_RATE_LIMIT_MAX || 120);
  const rateLimitWindowMs = options.rateLimitWindowMs ?? Number(process.env.MCP_RATE_LIMIT_WINDOW_MS || 60000);
  const rateLimiter = new McpRateLimiter({
    maxReq: rateLimitMax,
    windowMs: rateLimitWindowMs,
    redisUrl: options.redisUrl,
  });

  app.use(
    cors({
      origin: "*",
      exposedHeaders: ["mcp-session-id"],
      allowedHeaders: ["Content-Type", "Authorization", "mcp-session-id", "x-mcp-client", "Idempotency-Key"],
    })
  );
  app.use(express.json({ limit: "1mb" }));

  app.get("/health", (_req: Request, res: Response) => {
    res.json({
      status: "ok",
      service: "twiggy-genie-mcp-server",
      tool_version: TOOL_VERSION,
      transport: "streamable-http",
      endpoint: "/mcp",
      active_sessions: sessions.size,
      rate_limiting: {
        mode: rateLimiter.mode(),
        max_per_window: rateLimitMax,
        window_ms: rateLimitWindowMs,
        redis_ops: rateLimiter.redisOps,
        fallback_ops: rateLimiter.fallbackOps,
        redis_errors: rateLimiter.redisErrors,
      },
      tools: [
        "search_restaurants",
        "get_menu",
        "add_to_cart",
        "view_cart",
        "preview_order",
        "place_order",
        "track_order",
        "cancel_order",
      ],
    });
  });

  async function authenticateBearer(
    req: Request,
    res: Response
  ): Promise<{ token: string; profile: BackendProfile } | null> {
    const authHeader = req.headers.authorization;
    if (!authHeader || !authHeader.toLowerCase().startsWith("bearer ")) {
      res.status(401).json({
        jsonrpc: "2.0",
        error: { code: -32001, message: "Missing Bearer authentication header" },
        id: null,
      });
      return null;
    }
    const token = authHeader.slice(7).trim();
    if (!token) {
      res.status(401).json({
        jsonrpc: "2.0",
        error: { code: -32001, message: "Empty Bearer token" },
        id: null,
      });
      return null;
    }
    try {
      const profile = await backend.validateToken(token);
      return { token, profile };
    } catch (err) {
      const status = err instanceof BackendApiError ? err.statusCode : 401;
      res.status(status === 401 ? 401 : 502).json({
        jsonrpc: "2.0",
        error: {
          code: -32001,
          message: err instanceof Error ? err.message : "Authentication failed",
        },
        id: null,
      });
      return null;
    }
  }

  app.post("/mcp", async (req: Request, res: Response) => {
    const auth = await authenticateBearer(req, res);
    if (!auth) return;

    const rl = await rateLimiter.check(auth.profile.user_id);
    if (!rl.allowed) {
      res.setHeader("Retry-After", String(rl.retryAfterSec));
      res.status(429).json({
        jsonrpc: "2.0",
        error: { code: -32029, message: "MCP rate limit exceeded. Please retry later." },
        id: null,
      });
      return;
    }

    const sessionIdHeader = req.headers["mcp-session-id"];
    const sessionId = typeof sessionIdHeader === "string" ? sessionIdHeader : undefined;
    const clientName =
      typeof req.headers["x-mcp-client"] === "string"
        ? req.headers["x-mcp-client"]
        : "external-mcp-client";

    if (sessionId) {
      const existing = sessions.get(sessionId);
      if (!existing) {
        res.status(404).json({
          jsonrpc: "2.0",
          error: { code: -32004, message: "Unknown MCP session ID" },
          id: null,
        });
        return;
      }
      if (existing.userId !== auth.profile.user_id) {
        res.status(403).json({
          jsonrpc: "2.0",
          error: { code: -32003, message: "Forbidden: MCP session belongs to a different user" },
          id: null,
        });
        return;
      }
      existing.authCtx.token = auth.token;
      await existing.transport.handleRequest(req, res, req.body);
      return;
    }

    if (isInitializeRequest(req.body)) {
      const authCtx: McpSessionAuthContext = {
        token: auth.token,
        userId: auth.profile.user_id,
        clientName,
      };
      const transport = new StreamableHTTPServerTransport({
        sessionIdGenerator: () => randomUUID(),
        onsessioninitialized: (sid) => {
          authCtx.mcpSessionId = sid;
          sessions.set(sid, { transport, userId: auth.profile.user_id, authCtx });
        },
      });
      transport.onclose = () => {
        if (transport.sessionId) {
          sessions.delete(transport.sessionId);
        }
      };
      const mcpServer = createConfiguredMcpServer(backend, authCtx);
      await mcpServer.connect(transport);
      await transport.handleRequest(req, res, req.body);
      return;
    }

    // Stateless fallback for direct JSON-RPC calls without prior session initialization
    const authCtx: McpSessionAuthContext = {
      token: auth.token,
      userId: auth.profile.user_id,
      clientName,
    };
    const statelessTransport = new StreamableHTTPServerTransport({
      sessionIdGenerator: undefined,
    });
    const mcpServer = createConfiguredMcpServer(backend, authCtx);
    await mcpServer.connect(statelessTransport);
    await statelessTransport.handleRequest(req, res, req.body);
    await statelessTransport.close();
  });

  app.get("/mcp", async (req: Request, res: Response) => {
    const auth = await authenticateBearer(req, res);
    if (!auth) return;

    const sessionId = req.headers["mcp-session-id"];
    if (typeof sessionId !== "string" || !sessions.has(sessionId)) {
      res.status(400).json({ error: "Valid mcp-session-id header required for GET SSE stream" });
      return;
    }
    const entry = sessions.get(sessionId)!;
    if (entry.userId !== auth.profile.user_id) {
      res.status(403).json({ error: "Forbidden: MCP session belongs to a different user" });
      return;
    }
    await entry.transport.handleRequest(req, res);
  });

  app.delete("/mcp", async (req: Request, res: Response) => {
    const auth = await authenticateBearer(req, res);
    if (!auth) return;

    const sessionId = req.headers["mcp-session-id"];
    if (typeof sessionId !== "string" || !sessions.has(sessionId)) {
      res.status(404).json({ error: "Unknown MCP session ID" });
      return;
    }
    const entry = sessions.get(sessionId)!;
    if (entry.userId !== auth.profile.user_id) {
      res.status(403).json({ error: "Forbidden: MCP session belongs to a different user" });
      return;
    }
    await entry.transport.handleRequest(req, res);
    sessions.delete(sessionId);
  });

  return { app, sessions };
}

const isMain = process.argv[1] && process.argv[1].endsWith("index.ts") || process.argv[1]?.endsWith("index.js");
if (isMain) {
  const port = Number(process.env.PORT || process.env.MCP_PORT || 8080);
  const host = process.env.MCP_HOST || "0.0.0.0";
  const { app } = createMcpApp();
  app.listen(port, host, () => {
    console.log(JSON.stringify({ service: "twiggy-genie-mcp-server", status: "listening", host, port, endpoint: "/mcp" }));
  });
}
