# Twiggy Genie — Performance Comparison Report (Phase C Optimization)

## 1. Root Causes Identified in Genie Chat & Catalog Endpoints
1. **N+1 Provenance Query Storm (~2,000–4,500 SQL queries per turn)**:
   `evaluate_dish_safety()` executed 4 separate SQL queries (`DishSafetyMetadata`, `CrossContaminationEvidence`, `DishIngredient`, `DishAllergenEvidence`) inside loops over 500 city dishes inside `recommend_dishes()`, repeated inside `optimize_budget_meal()` (`EconomicAgent`) and `recommend_dishes()` fallback passes.
2. **N+1 Catalog Queries (`search_restaurants`, `get_restaurant_menu`, `search_substitutions`)**:
   Per-restaurant `RestaurantDataVersion` queries (`120x`), full-table `trust_assessments` scan, per-dish `DishSafetyMetadata` lookups, and repeated `inspect_untrusted_text(rest.description)` inside the `500`-dish scoring loop.
3. **Mid-Turn Lock Contention in `GenieOrchestrator.handle_turn()`**:
   Performed 3 sequential commits (`create session`, `user AgentEvent`, `assistant AgentEvent`) and flushed write state before running read-heavy recommendation engines, serializing concurrent threads on SQLite WAL writer locks.

## 2. Optimizations Implemented (Without Weakening Any Safety or Audit Check)
- Added batched `preload_dish_provenance(db, dishes)` in [allergy_shield.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/backend/app/innovations/allergy_shield.py) loading all 4 provenance tables in <=4 chunked `IN (...)` queries cached cleanly per restaurant (`prov:rest:<rid>`). Checkout paths (`evaluate_cart_safety`, `place_order`) keep live un-cached DB reads.
- Eliminated N+1 queries across [catalog_service.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/backend/app/services/catalog_service.py), [food_intelligence.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/backend/app/innovations/food_intelligence.py), [price_optimizer.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/backend/app/innovations/price_optimizer.py), [substitution.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/backend/app/innovations/substitution.py), and [trust.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/backend/app/innovations/trust.py).
- Refactored `GenieOrchestrator.handle_turn()` in [orchestrator.py](file:///c:/Users/sarveshwaran/Downloads/twiggy/backend/app/agents/orchestrator.py) so read-only discovery runs lock-free, committing user + session + assistant events in **one tight atomic transaction** at turn end.
- Added 9 composite indexes (`5226d86df5fa`) across hot query keys.

## 3. Measured Baseline vs. Optimized Comparison (Concurrency = 8)

All values measured identically via `eval/load_test.py` (`SQLite WAL`, in-process FastAPI `TestClient`, 0% error rate):

| Workload | Baseline (req/s) | Optimized (req/s) | Throughput Speedup | Baseline p50 (ms) | Optimized p50 (ms) | p50 Reduction |
|---|---:|---:|---:|---:|---:|---:|
| **Restaurant Search** | 16.55 | **66.14** | **4.00x** | 454.96 ms | **118.52 ms** | **3.84x** |
| **Menu Retrieval** | 6.11 | **50.99** | **8.35x** | 1,266.29 ms | **120.14 ms** | **10.54x** |
| **Genie Chat Turn** | 0.36 | **7.24** | **20.11x** | 21,646.51 ms | **850.98 ms** | **25.44x** |
| **End-to-End Checkout** | 7.51 | 5.73 | 0.76x | 845.63 ms | 1,270.71 ms | — |

### Additional Verified Observations
- **E4 40-Intent Average Latency** (`eval/run_eval.py`): dropped from **1,804.20 ms** down to **192.72 ms** (**9.36x faster**) with **100.0% (40/40)** task success and 0 violations.
- **SQL Query Count Assertion** (`backend/tests/test_phase_c_performance.py`): verified cold menu runs `<= 15` SQL statements, warm menu `<= 6`, filtered restaurant search `<= 20`, and Genie chat `<= 65` statements (`<= 4` writes).
- **Checkout Tradeoff**: End-to-end checkout (`eval/token` bcrypt hashing + cart add + HMAC preview + serialized single-writer SQLite `place_order`) intentionally stays uncached for maximum transactional integrity and remains bounded by bcrypt CPU cost and single-file SQLite WAL write serialization (`p50=1,270.71 ms` at concurrency 8; higher under 25–100 concurrent writers until moved to PostgreSQL MVCC).
