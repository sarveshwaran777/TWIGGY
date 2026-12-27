# Twiggy Genie — Environment Variables Reference

Never commit real `.env` files containing secrets. Use [.env.example](.env.example), [.env.staging.example](.env.staging.example), or [.env.production.example](.env.production.example) as templates.

| Variable | Default / Example | Purpose |
|---|---|---|
| `APP_ENV` | `development` (`staging` \| `production`) | Controls fail-closed startup guard (`validate_runtime_secrets()`) |
| `APP_VERSION` | `2.0.0` | Reported in health & telemetry responses |
| `DATABASE_URL` | `sqlite:///./twiggy_genie.db` | SQLAlchemy DB URI (`postgresql+psycopg://...` for Postgres) |
| `REDIS_URL` | *(empty)* | Optional Redis URI for caching/pub-sub; falls back cleanly to in-process stores |
| `JWT_SECRET` | *(dev placeholder — MUST replace in prod)* | HS256 signing key for Bearer JWTs |
| `JWT_EXPIRE_MINUTES` | `1440` | Token expiry window |
| `CONFIRMATION_HMAC_SECRET` | *(dev placeholder — MUST replace in prod)* | HMAC-SHA256 key binding confirmation IDs to `(user_id, cart_hash)` |
| `CONFIRMATION_TTL_SECONDS` | `600` | Single-use checkout confirmation expiration |
| `HIGH_VALUE_ORDER_THRESHOLD` | `2000` | Extra confirmation threshold in INR |
| `TAX_RATE_PERCENT` | `5.0` | GST tax calculation applied transparently across carts & previews |
| `PAYMENT_PROVIDER` | `local_sandbox` | Default payment adapter (`local_sandbox` \| `stripe_test` \| `razorpay_test`) |
| `LOCAL_WEBHOOK_SECRET` | *(dev placeholder)* | HMAC secret verifying sandbox webhooks (`X-Twiggy-Signature`) |
| `STRIPE_API_KEY` / `STRIPE_WEBHOOK_SECRET` | *(empty)* | Optional Stripe test mode credentials |
| `RAZORPAY_KEY_ID` / `RAZORPAY_KEY_SECRET` / `RAZORPAY_WEBHOOK_SECRET` | *(empty)* | Optional Razorpay test mode credentials |
| `LLM_PROVIDER` | `auto` | `auto` uses OpenAI/Gemini when keyed, deterministic local engine otherwise |
| `OPENAI_API_KEY` / `GEMINI_API_KEY` | *(empty)* | Optional LLM provider keys |
| `RATE_LIMIT_ENABLED` / `RATE_LIMIT_PER_MINUTE` / `AUTH_RATE_LIMIT_PER_MINUTE` | `true` / `120` / `30` | Sliding-window API rate limits |
| `AUDIT_RETENTION_DAYS` | `90` | Governance retention period for operational/safety audit logs |
| `SIMULATOR_ENABLED` / `SIMULATOR_TICK_SECONDS` | `true` / `4.0` | Background order progression simulator toggle & tick interval |
| `MCP_PORT` / `MCP_HOST` / `BACKEND_TIMEOUT_MS` | `8080` / `0.0.0.0` / `8000` | Remote MCP server listener & backend request timeout |
| `MCP_RATE_LIMIT_MAX` / `MCP_RATE_LIMIT_WINDOW_MS` | `120` / `60000` | Per-user MCP JSON-RPC request quota |
| `NEXT_PUBLIC_API_URL` / `NEXT_PUBLIC_MCP_URL` | `http://127.0.0.1:8000` / `http://127.0.0.1:8080/mcp` | Frontend API and MCP endpoints |
