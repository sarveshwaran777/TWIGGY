export interface BackendProfile {
  user_id: string;
  email: string;
  full_name: string;
  city: string;
  diet: string;
  allergens: string[];
  default_budget: number;
}

export class BackendApiError extends Error {
  statusCode: number;
  constructor(statusCode: number, message: string) {
    super(message);
    this.statusCode = statusCode;
  }
}

export interface RequestOptions {
  body?: unknown;
  query?: Record<string, string | number | boolean | undefined>;
  headers?: Record<string, string>;
  timeoutMs?: number;
  maxRetries?: number;
}

export class BackendClient {
  private readonly baseUrl: string;
  private readonly defaultTimeoutMs: number;

  constructor(baseUrl?: string, timeoutMs?: number) {
    const raw = (baseUrl || process.env.BACKEND_URL || "http://127.0.0.1:8000").trim().replace(/\/+$/, "");
    this.baseUrl = /^https?:\/\//i.test(raw) ? raw : `http://${raw}`;
    this.defaultTimeoutMs = timeoutMs ?? Number(process.env.BACKEND_TIMEOUT_MS || 8000);
  }

  async request<T>(
    method: "GET" | "POST" | "PATCH" | "DELETE",
    path: string,
    token: string,
    bodyOrOptions?: unknown,
    legacyQuery?: Record<string, string | number | boolean | undefined>,
    extraHeaders?: Record<string, string>
  ): Promise<T> {
    const url = new URL(`${this.baseUrl}${path}`);
    if (legacyQuery) {
      for (const [k, v] of Object.entries(legacyQuery)) {
        if (v !== undefined && v !== null && v !== "") {
          url.searchParams.set(k, String(v));
        }
      }
    }

    const canRetry = method === "GET" || Boolean(extraHeaders && extraHeaders["Idempotency-Key"]);
    const maxAttempts = canRetry ? 3 : 1;
    let lastError: unknown = null;

    for (let attempt = 1; attempt <= maxAttempts; attempt++) {
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), this.defaultTimeoutMs);
      try {
        const res = await fetch(url.toString(), {
          method,
          signal: controller.signal,
          headers: {
            Authorization: `Bearer ${token}`,
            "Content-Type": "application/json",
            ...(extraHeaders || {}),
          },
          body: bodyOrOptions !== undefined ? JSON.stringify(bodyOrOptions) : undefined,
        });

        const text = await res.text();
        let parsed: unknown = null;
        try {
          parsed = text ? JSON.parse(text) : null;
        } catch {
          parsed = text;
        }

        if (!res.ok) {
          const detail =
            parsed && typeof parsed === "object" && "detail" in parsed
              ? String((parsed as { detail: unknown }).detail)
              : `Backend error ${res.status}`;
          const err = new BackendApiError(res.status, detail);
          if (canRetry && [502, 503, 504].includes(res.status) && attempt < maxAttempts) {
            lastError = err;
            await new Promise((r) => setTimeout(r, 120 * attempt));
            continue;
          }
          throw err;
        }

        return parsed as T;
      } catch (err) {
        if (err instanceof BackendApiError) {
          throw err;
        }
        lastError = err;
        if (canRetry && attempt < maxAttempts) {
          await new Promise((r) => setTimeout(r, 120 * attempt));
          continue;
        }
        const msg = err instanceof Error && err.name === "AbortError"
          ? `Backend request timeout after ${this.defaultTimeoutMs}ms`
          : err instanceof Error
          ? err.message
          : "Network request to commerce backend failed";
        throw new BackendApiError(504, msg);
      } finally {
        clearTimeout(timer);
      }
    }

    throw lastError instanceof Error ? lastError : new BackendApiError(502, "Backend request failed");
  }

  async validateToken(token: string): Promise<BackendProfile> {
    return this.request<BackendProfile>("GET", "/api/v1/profile", token);
  }

  async recordToolAudit(params: {
    token: string;
    mcpSessionId?: string;
    clientName: string;
    toolName: string;
    requestSummary: Record<string, unknown>;
    responseSummary: Record<string, unknown>;
    status: "success" | "error";
    latencyMs: number;
  }): Promise<void> {
    try {
      await this.request("POST", "/api/v1/mcp/audit", params.token, {
        mcp_session_id: params.mcpSessionId || null,
        client_name: params.clientName,
        tool_name: params.toolName,
        request_summary: params.requestSummary,
        response_summary: params.responseSummary,
        status: params.status,
        latency_ms: params.latencyMs,
      });
    } catch {
      // Never crash tool execution if audit recording fails transiently
    }
  }
}
