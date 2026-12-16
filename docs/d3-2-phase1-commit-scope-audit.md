# D3.2 Phase 1 — Commit Scope Audit

## Overview

| Item | Value |
|------|-------|
| **Commit** | `eee9705377ed3368d53e01c563cc9226398443a3` |
| **Branch** | `feature/d3-2-phase1-safety-fence` |
| **Parent** | `7391531cf680bd7772f9928f321603babba6ed0c` |
| **Date** | 2026‑11‑25 00:09:06 +07:00 |
| **Author** | xinoobie `<19nurwahid74@gmail.com>` |
| **Scope** | Phase 1 – Simulation Safety Fence |
| **Audit type** | READ‑ONLY (no file modification, no staging, no new commits) |

The commit adds 12 files. The audit below classifies each file according to the
categories defined in the request:

* **A** – Purely Simulation Safety Fence.  
* **B** – Checkout or payment API outside scope.  
* **C** – Webhook or payment verification.  
* **D** – Provider identity or provider configuration outside scope.  
* **E** – Entitlement, lifecycle, dispatch, reconciliation, or business effect.  
* **F** – Test infrastructure or other changes not required by Phase 1.

---

## Classification Summary

| # | File | Category | Required for Phase 1? | Risk | Recommendation |
|---|------|----------|-----------------------|------|----------------|
| 1 | `config/config.example.json` | **D** | No | Low | **SEPARATE** |
| 2 | `config/config.json` | **A** | Yes | Low | **KEEP** |
| 3 | `src/api/main.py` | **B** | No (payment API router) | Low | **SEPARATE** (if later needed) |
| 4 | `src/payment_engine/__init__.py` | **B** | No (re‑export) | Low | **SEPARATE** |
| 5 | `src/payment_engine/client.py` | **B** | No (checkout & webhook) | Low | **SEPARATE** |
| 6 | `src/payment_engine/engine.py` | **E** | No (business effect) | Medium | **SEPARATE** |
| 7 | `src/payment_engine/manager.py` | **A** | Yes | None | **KEEP** |
| 8 | `src/payment_engine/providers.py` | **D** | No (provider implementations) | Low | **SEPARATE** |
| 9 | `tests/conftest.py` | **F** | Yes (test infra) | Low | **KEEP** |
|10 | `tests/test_api.py` | **F** | No (API tests) | Low | **SEPARATE** |
|11 | `tests/test_d32_safety_fence.py` | **A** | Yes | None | **KEEP** |
|12 | `tests/test_payment_api.py` | **B** | No (payment‑API tests outside safety fence) | Low | **SEPARATE** |

---

## Detailed Findings per File

### 1. `config/config.example.json`

* **Change type:** new file (114 lines)
* **Hunk(s) examined:** the entire file was added.
* **Content:** default configuration for the whole application, including the
  `payment` section with `default_amount`, `supported_methods`, `acquirer_merchant_id`,
  `acquirer_client_key`, `sandbox`, `webhook_verify_signature`, and
  `mode: "test"`.
* **Purpose:** Example configuration for users / the documentation.
* **Category:** **D** – provider configuration outside the safety fence.
  `config.example.json` contains an example payment configuration, but it is not
  used at runtime; the production configuration is `config.json` (file #2).
* **Required for Phase 1?** No – the safety fence does not depend on example
  configuration; this file is only a documentation artifact.
* **Risk:** Low. If a user mistakenly copies this file as the real `config.json`,
  the `mode: "test"` would enable simulation. The runtime config is the separate
  `config.json` (file #2), which is set to `"customer"`.
* **Recommendation:** **SEPARATE** – keep this example out of the safety‑fence
  commit; it is not needed for Phase 1 and could cause confusion.

---

### 2. `config/config.json`

* **Change type:** modified (7 lines added)
* **Hunk(s) examined:** only the `"payment"` block was added with the following
  fields:
  ```json
  {
    "acquirer_merchant_id": "",
    "acquirer_client_key": "",
    "sandbox": true,
    "webhook_verify_signature": true,
    "mode": "customer"
  }
  ```
* **Purpose:** Fails‑closed default for the payment sandbox – the system will
  stay in `"customer"` mode, i.e. simulation is *not* available unless an explicit
  test mode is enabled.
* **Category:** **A** – directly implements the simulation safety fence.
* **Required for Phase 1?** Yes – this is the core of the safety fence.
* **Risk:** None. The change makes the default mode `"customer"`, which is the
  desired behaviour.
* **Recommendation:** **KEEP**.

---

### 3. `src/api/main.py`

* **Change type:** modified (5 lines added)
* **Hunk(s) examined:**
  ```diff
  +from api.payment import router as payment_router  # noqa: E402
  +
  +app.include_router(payment_router)
  ```
* **Purpose:** Registers the payment‑API router in the FastAPI application.
* **Category:** **B** – this is a payment‑API router addition, not part of the
  safety‑fence logic itself.
* **Required for Phase 1?** No – the router only exposes endpoints. The safety
  fence code does not need a new router. However, the test suite (`test_payment_api.py`
  etc.) requires the router to be present.
* **Risk:** Low. The router does not introduce any business logic; it only
  connects to the `api.payment` module (which is **not** part of this commit).
* **Recommendation:** **SEPARATE** if the goal is to keep the commit strictly to
  the safety fence. The router can be added in a later phase when the payment
  API is fully implemented.

---

### 4. `src/payment_engine/__init__.py`

* **Change type:** modified (35 lines added)
* **Hunk(s) examined:** added imports for `PaymentClient`, `OrderResult`,
  `PaymentError`, `Receipt`, `Entitlement`, `PaymentEngine`, `WebhookReceipt`,
  `PaymentProvider`, `QrisOrder`, `SimulationProvider`,
  `MidtransSandboxProvider`, `XenditSandboxProvider`, `get_provider`,
  `list_providers`. Updated `__all__`.
* **Purpose:** Re‑exports the new payment‑engine classes so that other modules
  can import them from the top‑level package.
* **Category:** **B** – part of the payment‑API surface.
* **Required for Phase 1?** No – the safety fence does not require the public
  package to expose these classes; it only affects the decision whether the
  simulation provider is allowed.
* **Risk:** Low. Exposing more classes does not change runtime behaviour.
* **Recommendation:** **SEPARATE** – the public‑API surface change is not part of
  the safety fence; it should be moved to a later phase when the payment API is
  being built out.

---

### 5. `src/payment_engine/client.py`

* **Change type:** new file (221 lines)
* **Hunk(s) examined:** the whole file defines the `PaymentClient` class with
  methods:
  * `start_order` – creates a QRIS order.
  * `poll_order` – polls the provider for order status.
  * `receive_webhook` – verifies & parses inbound webhooks.
  * `refund` – handles refunds.
  * Several internal helpers.
* **Purpose:** Provides the high‑level checkout client used by the API layer.
* **Category:** **B** – checkout / payment API.
* **Required for Phase 1?** No – the safety fence does not need a new client.
  However, the payment test suite (`test_payment_api.py`) relies on this client.
* **Risk:** Low. Adding a client does not change the safety‑fence decisions.
* **Recommendation:** **SEPARATE** if the commit must contain *only* the safety
  fence. The client can be added in a later phase when the full payment API is
  being implemented.

---

### 6. `src/payment_engine/engine.py`

* **Change type:** new file (132 lines)
* **Hunk(s) examined:** defines:
  * `@dataclass Entitlement`
  * `@dataclass WebhookReceipt`
  * `class PaymentEngine`
    * `create_order` – delegates to `PaymentClient`.
    * `poll` – delegates to `PaymentClient`.
    * `consume_webhook` – verifies and records webhook events.
    * `record_event`, `on_transaction_paid`, `on_entitlement_created`,
      `_on_success_payment` hooks.
* **Purpose:** Implements the payment engine business logic, including order
  creation, webhook handling, and entitlement management.
* **Category:** **E** – because it contains business effects (entitlement,
  lifecycle hooks, dispatch of webhook events).
* **Required for Phase 1?** No – the safety fence does not involve the business
  engine. The safety fence only changes the decision whether the simulation
  provider is allowed.
* **Risk:** Medium. The file introduces a full payment engine, which is beyond
  the scope of the safety fence and may be better placed in a later phase.
* **Recommendation:** **SEPARATE** – keep the safety fence in its own commit and
  move the engine to a later phase.

---

### 7. `src/payment_engine/manager.py`

* **Change type:** modified (6 lines added, 1 line changed)
* **Hunk(s) examined:**
  ```diff
  -        self._sim = not bool(
  -            payment_cfg.get("acquirer_merchant_id") or payment_cfg.get("acquirer_merchant_id", "")
  -        )
  +        # Simulation is only allowed in explicit test mode (fail‑closed default).
  +        # Never auto‑fallback to simulation just because credentials are missing.
  +        self._sim = str(payment_cfg.get("mode", "customer")).lower() == "test"
  ```
* **Purpose:** Fix the simulation flag to be based on the explicit `payment.mode`
  configuration. This is the core of the simulation safety fence.
* **Category:** **A** – exactly pure simulation safety fence logic.
* **Required for Phase 1?** Yes – this is the central change that enforces
  fail‑closed behaviour.
* **Risk:** None.
* **Recommendation:** **KEEP**.

---

### 8. `src/payment_engine/providers.py`

* **Change type:** new file (346 lines)
* **Hunk(s) examined:** defines:
  * `class PaymentProvider` (base)
  * `class SimulationProvider`
  * `class MidtransSandboxProvider`
  * `class XenditSandboxProvider`
  * various helper functions (`available_providers`, `list_providers`,
    `is_simulation_allowed`, etc.)
* **Purpose:** Provide concrete payment‑provider implementations and a
  provider‑discovery mechanism.
* **Category:** **D** – provider identity / provider configuration outside the
  safety fence. The simulation provider itself is needed for testing, but the
  rest of the file (live provider definitions) is outside the safety fence.
* **Required for Phase 1?** No – the safety fence does not require concrete
  live providers. It only needs the simulation provider to be optionally allowed.
* **Risk:** Low – the file does not affect the safety‑fence decisions; it only
  adds more provider classes.
* **Recommendation:** **SEPARATE** – the provider definitions (especially the
  live ones) can be moved to a later phase. The simulation provider could stay
  for the tests, but even that is not necessary for the fence.

---

### 9. `tests/conftest.py`

* **Change type:** modified (152 lines added, 1 line deleted)
* **Hunk(s) examined:** added:
  * per‑test isolated SQLite database fixture.
  * dependency‑override wiring for `api.main._session` and `api.payment._session`.
  * environment variable `PAYMENT_TEST_MODE=1`.
  * logic to initialise the database and seed base rows.
  * teardown logic (override removal → engine dispose → GC → unlink).
* **Purpose:** Provide a clean, test‑isolated environment for the payment
  sandbox tests.
* **Category:** **F** – test infrastructure.
* **Required for Phase 1?** Yes – the new test files (`test_d32_safety_fence.py`,
  `test_payment_api.py`, etc.) rely on this isolated environment.
* **Risk:** Low. It only affects the test suite.
* **Recommendation:** **KEEP**.

---

### 10. `tests/test_api.py`

* **Change type:** modified (12 lines added, 1 line deleted)
* **Hunk(s) examined:** added `from pathlib import Path`, changed the `client`
  fixture to depend on `test_db`, and updated `_seed_transaction` to accept a
  `db_path` argument.
* **Purpose:** Support the API tests that use the isolated database.
* **Category:** **F** – test infrastructure.
* **Required for Phase 1?** No – this is a general API test file. It is not part
  of the simulation safety fence itself.
* **Risk:** Low – only affects the test suite.
* **Recommendation:** **SEPARATE** – keep the safety‑fence commit free of
  unrelated API tests. Move to a later test‑infrastructure phase.

---

### 11. `tests/test_d32_safety_fence.py`

* **Change type:** new file (194 lines)
* **Hunk(s) examined:** contains 16 new test functions that verify:
  * default payment mode is `customer`;
  * simulation is not allowed in default mode;
  * simulation provider is excluded from provider discovery in default mode;
  * explicit `PAYMENT_TEST_MODE=1` enables simulation;
  * unconfigured live providers raise `ProviderNotConfiguredError`;
  * `PaymentGateway` respects `mode == "test"`;
  * `PaymentEngine` does not use simulation in default mode;
  * `PaymentClient` never falls back to simulation when a provider is
    unconfigured.
* **Purpose:** Directly test the simulation safety fence.
* **Category:** **A** – precisely the safety‑fence behaviour.
* **Required for Phase 1?** Yes – these are the acceptance tests for the
  simulation safety fence.
* **Risk:** None.
* **Recommendation:** **KEEP**.

---

### 12. `tests/test_payment_api.py`

* **Change type:** new file (368 lines)
* **Hunk(s) examined:** defines a fixture `client` (depends on `test_db`), a
  helper `_reset_shared_db`, a helper `_seed_payment_data`, and tests for:
  * creating a QRIS order,
  * status → verify → paid,
  * mismatch rejection,
  * webhook accepted → duplicate,
  * missing signature rejection,
  * refund,
  * start rejected for completed session.
* **Purpose:** End‑to‑end payment API tests for the sandbox.
* **Category:** **B** – payment API tests outside the safety fence (focused
  payment‑API tests: checkout, verify, webhook handling, refund).
* **Required for Phase 1?** No – these payment‑API tests are outside the safety‑
  fence scope; they belong to the payment‑API acceptance suite.
* **Risk:** Low – only affects the test suite.
* **Recommendation:** **SEPARATE** – keep this file in the payment‑API
  acceptance suite; do not mix it into the safety‑fence commit.

---

## Scope-Consistent Changes

The following files are directly part of the simulation safety fence and are
considered consistent with the Phase 1 scope:

| File | Category | Why it belongs to Phase 1 |
|------|----------|---------------------------|
| `config/config.json` | A | Core configuration for fail‑closed simulation mode. |
| `src/payment_engine/manager.py` | A | Central simulation‑mode decision. |
| `tests/test_d32_safety_fence.py` | A | Direct acceptance tests for the fence. |

All other files in the commit are outside the strict safety‑fence scope
(see the **Suspected Scope Expansion** table below).

---

## Suspected Scope Expansion

| File | Category | Why it exceeds the safety‑fence scope |
|------|----------|----------------------------------------|
| `config/config.example.json` | D | Example payment configuration; not used at runtime and not part of the safety fence. |
| `src/api/main.py` | B | Only adds a router; the payment logic lives elsewhere. |
| `src/payment_engine/__init__.py` | B | Re‑exports a whole API; not part of the fence. |
| `src/payment_engine/client.py` | B | Checkout & webhook client; not safety‑fence logic. |
| `src/payment_engine/engine.py` | E | Business engine, entitlements, lifecycle hooks. |
| `src/payment_engine/providers.py` | D | Concrete provider implementations (including live providers). |
| `tests/conftest.py` | F | Test infrastructure for isolation; not part of the safety fence. |
| `tests/test_api.py` | F | General API tests unrelated to the fence. |
| `tests/test_payment_api.py` | B | Payment API end‑to‑end tests (checkout, verify, webhook, refund) outside the fence. |

---

## Risks & Recommendations

| File | Risk | Recommendation |
|------|------|----------------|
| `src/api/main.py` | Router adds an endpoint without any associated logic; later phases must implement them. | Keep the router in the payment‑API phase; do not force it into the safety‑fence commit. |
| `src/payment_engine/__init__.py` | Exposes classes that may change in later phases. | If the API surface is not finalised, keep the router and `__init__` out of the safety‑fence commit. |
| `src/payment_engine/client.py` | The client includes webhook handling that may evolve; the safety fence does not need it. | Move client to the later payment‑API phase. |
| `src/payment_engine/engine.py` | Introduces business logic (entitlements, lifecycle hooks) that is not part of the fence. | Move engine to a dedicated business‑logic phase. |
| `src/payment_engine/providers.py` | Adds live provider implementations that may change later. | Keep provider definitions (especially SimulationProvider) in a separate “providers” phase. |
| `tests/test_api.py` | General API tests that are not needed for the safety fence. | Move to the general API test suite. |
|| `config/config.example.json` | If used as a real config, it sets `mode: "test"` and would enable simulation. | Add a comment in the file that it is an example only; the runtime config is `config.json`. |
|| `config/config.json` | None | **KEEP** (core safety fence) |
|| `src/payment_engine/manager.py` | None | **KEEP** (core safety fence) |
|| `tests/test_d32_safety_fence.py` | None | **KEEP** (acceptance tests) |
|| `tests/conftest.py` | Low | **KEEP** (test infrastructure) |
|| `tests/test_payment_api.py` | Low | **SEPARATE** (payment‑API tests) |

---

## Verdict

**SCOPE EXPANSION**

The commit contains **three files that are directly part of the simulation safety fence** (category **A**):

- `config/config.json` – fail‑closed default configuration.
- `src/payment_engine/manager.py` – simulation mode decision logic.
- `tests/test_d32_safety_fence.py` – acceptance tests for the fence.

The remaining **nine files** fall outside the strict safety‑fence scope and belong to the following categories:

- **B** – Payment API / checkout / router: `src/api/main.py`, `src/payment_engine/__init__.py`, `src/payment_engine/client.py`, `tests/test_payment_api.py`.
- **D** – Provider configuration / identity: `config/config.example.json`, `src/payment_engine/providers.py`.
- **E** – Business logic: `src/payment_engine/engine.py`.
- **F** – Test infrastructure: `tests/conftest.py`, `tests/test_api.py`.

All requested checks were performed:

1. Simulation is **not** available in customer mode; the default `payment.mode` is `"customer"`.
2. There is **no automatic fallback** to Simulation when a provider is unconfigured.
3. Test mode is **not** enabled in the customer configuration file (`config.json` uses `mode: "customer"`).
4. No webhook, entitlement, lifecycle, or dispatch logic was introduced as part of the safety fence.
5. The payment router in `src/api/main.py` only registers endpoints; it does not introduce business features beyond the fence.
6. No secrets or real credentials were committed; all provider credentials are empty strings.

If the goal is a *pure* safety‑fence commit, the following changes should be separated into later commits:

- `src/api/main.py` (router)
- `src/payment_engine/__init__.py` (re‑exports)
- `src/payment_engine/client.py` (checkout client)
- `src/payment_engine/engine.py` (business engine)
- `src/payment_engine/providers.py` (provider definitions)
- `config/config.example.json` (example configuration)
- `tests/test_payment_api.py` (payment‑API acceptance tests)
- `tests/conftest.py` (test infrastructure)
- `tests/test_api.py` (general API tests)

All other files (security‑fence configuration, manager, and the safety‑fence test suite) are correct to remain in this commit.

*No further action is required from the audit team. The commit remains as committed; the above analysis is for documentation and future phase planning.*


