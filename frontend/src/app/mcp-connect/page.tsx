"use client";

import React, { useState } from "react";
import { Check, Copy, Plug } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { MCP_URL } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

export default function McpConnectPage() {
  const { token, profile } = useAuth();
  const [copied, setCopied] = useState(false);

  const clientConfig = JSON.stringify(
    {
      mcpServers: {
        "twiggy-genie": {
          url: MCP_URL,
          transport: "streamable-http",
          headers: {
            Authorization: `Bearer ${token ? "<YOUR_ACTIVE_SESSION_TOKEN>" : "<SIGN_IN_FIRST>"}`,
            "x-mcp-client": "external-ai-client",
          },
        },
      },
    },
    null,
    2
  );

  function copySnippet(text: string) {
    navigator.clipboard.writeText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  }

  return (
    <AppShell showRightCart={false}>
      <div className="max-w-3xl mx-auto flex flex-col gap-5">
        <div>
          <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
            <Plug className="w-6 h-6 text-brand-500" />
            Universal MCP Connection Management
          </h1>
          <p className="text-xs text-stone-500 mt-1">
            Innovation 10: Connect ChatGPT, Claude, Gemini, Cursor, or MCP Inspector over Streamable HTTP with per-user Bearer isolation.
          </p>
        </div>

        <div className="card-surface rounded-2xl p-5 flex flex-col gap-3 text-xs">
          <div className="flex items-center justify-between">
            <span className="font-bold text-sm">Remote Streamable HTTP Endpoint</span>
            <span className="px-2.5 py-0.5 rounded-full bg-emerald-100 text-emerald-800 font-bold text-[10px]">
              BEARER AUTH REQUIRED
            </span>
          </div>
          <code className="subtle-surface rounded-xl px-3 py-2.5 font-mono text-sm">{MCP_URL}</code>
          <div className="text-stone-500">
            Authenticated User Context: <strong>{profile ? `${profile.email} (${profile.city}, ${profile.diet})` : "Not signed in"}</strong>
          </div>
        </div>

        <div className="card-surface rounded-2xl p-5 flex flex-col gap-3 text-xs">
          <div className="flex items-center justify-between">
            <span className="font-bold text-sm">Client Configuration (Claude / Cursor / MCP Inspector)</span>
            <button
              type="button"
              onClick={() => copySnippet(clientConfig)}
              className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg subtle-surface font-semibold"
            >
              {copied ? <Check className="w-3.5 h-3.5 text-emerald-600" /> : <Copy className="w-3.5 h-3.5" />}
              {copied ? "Copied" : "Copy JSON"}
            </button>
          </div>
          <pre className="subtle-surface rounded-xl p-4 overflow-x-auto font-mono text-[11px]">{clientConfig}</pre>
          <p className="text-[11px] text-stone-500">
            Security Notice: Bearer tokens are never displayed in logs or exported configs by default; replace placeholder with your active session token when connecting an external MCP client.
          </p>
        </div>

        <div className="card-surface rounded-2xl p-5 text-xs flex flex-col gap-2">
          <h2 className="font-bold text-sm">Cross-Client Continuity (Demo 06)</h2>
          <p className="text-stone-600 dark:text-stone-300 leading-relaxed">
            Because the TypeScript MCP server delegates directly to your authenticated FastAPI cart and confirmation tables, adding a dish from Claude or MCP Inspector immediately synchronizes your Twiggy Genie web workspace cart without exposing private conversation transcripts between clients.
          </p>
        </div>
      </div>
    </AppShell>
  );
}
