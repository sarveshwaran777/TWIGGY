# Twiggy Genie Automated Evaluation & Ablation Report

- **Sample Intents Evaluated**: 40 / 40
- **E4 Task Success Rate**: 100.0%
- **E4 Allergen / Dietary Violations**: 0 / 0
- **E4 Unauthorized Orders / Bypass Breaches**: 0 / 0
- **E4 Recovery Success Rate**: 100.0%

## Ablation Study (E1 vs E2 vs E3 vs E4)

| Experiment | Configuration | Success % | Violations | Allergen | Diet | Avg Tools | Avg Latency (ms) | Recovery % |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `E1` | Basic LLM + Tools | 27.5% | 26 | 15 | 5 | 2.0 | 13.28 | 0.0% |
| `E2` | LLM + Deterministic Safety | 80.0% | 0 | 0 | 0 | 2.0 | 508.73 | 0.0% |
| `E3` | LLM + Safety + Intelligence | 95.0% | 0 | 0 | 0 | 3.0 | 518.5 | 50.0% |
| `E4` | Full 10-Module Architecture | 100.0% | 0 | 0 | 0 | 2.85 | 83.58 | 100.0% |
