import net from "node:net";
import { URL } from "node:url";

export interface RateLimitDecision {
  allowed: boolean;
  remaining: number;
  retryAfterSec: number;
  backend: "redis" | "memory_fallback";
}

function encodeRespCommand(args: (string | number)[]): Buffer {
  const parts: string[] = [`*${args.length}\r\n`];
  for (const a of args) {
    const s = String(a);
    parts.push(`$${Buffer.byteLength(s, "utf8")}\r\n${s}\r\n`);
  }
  return Buffer.from(parts.join(""), "utf8");
}

function sendRespOverTcp(redisUrl: string, commands: (string | number)[][], timeoutMs = 500): Promise<(string | number | null)[]> {
  return new Promise((resolve, reject) => {
    let parsed: URL;
    try {
      parsed = new URL(redisUrl);
    } catch (e) {
      reject(e);
      return;
    }
    const host = parsed.hostname || "127.0.0.1";
    const port = Number(parsed.port || 6379);
    const socket = net.createConnection({ host, port });
    const chunks: Buffer[] = [];
    let settled = false;

    const timer = setTimeout(() => {
      if (!settled) {
        settled = true;
        socket.destroy();
        reject(new Error(`Redis TCP timeout (${timeoutMs}ms)`));
      }
    }, timeoutMs);

    socket.on("error", (err) => {
      if (!settled) {
        settled = true;
        clearTimeout(timer);
        reject(err);
      }
    });

    socket.on("connect", () => {
      const payload = Buffer.concat(commands.map(encodeRespCommand));
      socket.end(payload);
    });

    socket.on("data", (d) => chunks.push(d));

    socket.on("end", () => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      const raw = Buffer.concat(chunks).toString("utf8");
      const lines = raw.split("\r\n");
      const results: (string | number | null)[] = [];
      let i = 0;
      while (i < lines.length && results.length < commands.length) {
        const line = lines[i++];
        if (!line) continue;
        const prefix = line[0];
        if (prefix === "+") results.push(line.slice(1));
        else if (prefix === ":") results.push(Number(line.slice(1)));
        else if (prefix === "$") {
          const len = Number(line.slice(1));
          if (len === -1) results.push(null);
          else results.push(lines[i++] ?? "");
        } else if (prefix === "-") {
          reject(new Error(line.slice(1)));
          return;
        }
      }
      resolve(results);
    });
  });
}

export class McpRateLimiter {
  private readonly maxReq: number;
  private readonly windowMs: number;
  private readonly redisUrl: string;
  private readonly memoryBuckets = new Map<string, number[]>();
  public redisOps = 0;
  public fallbackOps = 0;
  public redisErrors = 0;

  constructor(options: { maxReq: number; windowMs: number; redisUrl?: string }) {
    this.maxReq = options.maxReq;
    this.windowMs = options.windowMs;
    this.redisUrl = (options.redisUrl ?? process.env.MCP_REDIS_URL ?? process.env.REDIS_URL ?? "").trim();
  }

  mode(): string {
    return this.redisUrl ? "redis_with_memory_fallback" : "in_memory";
  }

  async check(userId: string): Promise<RateLimitDecision> {
    const windowSec = Math.max(1, Math.ceil(this.windowMs / 1000));
    if (this.redisUrl) {
      const slot = Math.floor(Date.now() / this.windowMs);
      const key = `mcp_rl:${userId}:${slot}`;
      try {
        const res = await sendRespOverTcp(this.redisUrl, [
          ["INCR", key],
          ["EXPIRE", key, windowSec],
        ]);
        this.redisOps += 1;
        const count = Number(res[0] ?? 1);
        if (count > this.maxReq) {
          const retryAfterSec = Math.max(1, windowSec - (Math.floor(Date.now() / 1000) % windowSec));
          return { allowed: false, remaining: 0, retryAfterSec, backend: "redis" };
        }
        return { allowed: true, remaining: Math.max(0, this.maxReq - count), retryAfterSec: 0, backend: "redis" };
      } catch {
        this.redisErrors += 1;
      }
    }

    this.fallbackOps += 1;
    const now = Date.now();
    const cutoff = now - this.windowMs;
    const recent = (this.memoryBuckets.get(userId) || []).filter((ts) => ts >= cutoff);
    if (recent.length >= this.maxReq) {
      this.memoryBuckets.set(userId, recent);
      const retryAfterSec = Math.max(1, Math.ceil((recent[0] + this.windowMs - now) / 1000));
      return { allowed: false, remaining: 0, retryAfterSec, backend: "memory_fallback" };
    }
    recent.push(now);
    this.memoryBuckets.set(userId, recent);
    return { allowed: true, remaining: Math.max(0, this.maxReq - recent.length), retryAfterSec: 0, backend: "memory_fallback" };
  }
}
