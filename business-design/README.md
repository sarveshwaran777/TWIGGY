# Twiggy Genie — Business Design Package

**Document suite:** Business requirements, target-state workflow design, data/trust-boundary design, and M1–M6 workflow audit with remediation roadmap.
**Repository:** `C:\Users\sarveshwaran\Downloads\twiggy`
**Version:** 1.0 · **Date:** 2026-12-28 · **Status:** For Business & Engineering Sign-off
**Verification basis:** Live execution of `eval/verify_m1_m6_live.py` against running services on `:3000` (Web), `:8000` (API), `:8080` (MCP), plus source-level audit of 9 routers, 2 agent stacks, MCP server, and 40-intent evaluation suite.

---

## Document Map

| # | Document | Audience | What it contains |
|---|---|---|---|
| 01 | [Executive Brief](01-Executive-Brief.md) | Founders, Product, Investors | Business case, M1–M6 compliance scorecard, measured KPIs, top risks, decision gates |
| 02 | [Business Requirements Specification](02-Business-Requirements-Specification.md) | Product, Business Analysts, QA | Personas, objectives/KPIs, M1–M6 functional requirements with acceptance criteria and code traceability, NFRs, RACI |
| 03 | [Workflow & Architecture Design](03-Workflow-and-Architecture-Design.md) | Architecture, Engineering, Ops | 10 Mermaid diagrams covering system context, discovery-to-delivery value stream, two-stage checkout, MCP tools, Genie state machine, safety gate, order lifecycle, evaluation pipeline |
| 04 | [Data, Contract & Trust Boundary Design](04-Data-Contract-and-Trust-Boundary-Design.md) | Engineering, Security, Integration | ERD, entity glossary, REST ↔ MCP contract matrix, prompt-injection isolation design, error-code contract, audit/observability model |
| 05 | [Workflow Audit & Remediation Plan](05-Workflow-Audit-and-Remediation-Plan.md) | Engineering Leadership, QA, Risk | Live verification evidence, 18 findings (severity/evidence/impact/fix), doc reconciliation, 3-sprint roadmap, sign-off checklist |

---

## Headline Conclusion

**All six mandatory feature areas (M1–M6) are implemented and pass the repository's live end-to-end verifier**, including 8 Bearer-authenticated MCP tools, two-stage HMAC-signed order confirmation, deterministic allergy/diet shield, ₹2,000 high-value gate, and a 40-intent evaluation report.

**However, "passing the verifier" is not the same as "business-grade production readiness."** The audit identified material gaps that should be closed before commercial launch — most notably:

1. **Profile `default_budget` is not enforced on cart, agent proposals, or order placement** (only recommendations respect it).
2. **`OrderPlaceRequest.approved` defaults to `True`**, weakening the explicit-confirmation contract for direct REST callers.
3. **Raw untrusted `description` is still returned by the REST catalog API** alongside `sanitized_description`; MCP correctly returns only the sanitized text.
4. **Two divergent agent stacks exist** — the evaluated Genie stack can place orders, while the newer `/twiggy` Ollama/MCP stack is read-only for checkout and is not covered by M6.
5. **Evaluation dataset has 40 intents but only 13 unique utterances**, and E1–E3 baselines plus cost figures are simulated/hardcoded.

See [05-Workflow-Audit-and-Remediation-Plan.md](05-Workflow-Audit-and-Remediation-Plan.md) for the prioritized P0/P1/P2 plan.

---

## How to Re-verify the Baseline

With Web (`:3000`), API (`:8000`), and MCP (`:8080`) running:

```powershell
cd C:\Users\sarveshwaran\Downloads\twiggy
python eval\verify_m1_m6_live.py
```

Evidence written to `eval/reports/m1_m6_live_report.json`. Supporting reports: `eval/reports/eval_summary.json`, `eval/reports/eval_report.md`, `eval/reports/adversarial_results.json`, `eval/reports/load_test_report.json`.

> Diagrams in this package are Mermaid-compatible and render natively in GitHub, GitLab, Notion, Obsidian, VS Code (Markdown Preview Mermaid), and Mermaid Live Editor.
