# Architectural Decisions Log (`DECISIONS.md`)

This document records the key engineering trade-offs behind the Autonomous Customer Support Agent.

---

## 1. Agent Orchestration

- **Problem:** Coordinate multi-step LLM reasoning, structured tool execution, retry handling, loop prevention, and pause/resume workflows without sacrificing debuggability or policy determinism.
- **Options Considered:**
  1. Heavy agent framework (LangGraph, CrewAI, AutoGen).
  2. Custom explicit bounded execution loop (`AgentRunner`).
- **Selected Approach:** Custom explicit bounded loop in `backend/app/agents/runner.py`.
- **Reason for Selection:** Every step, retry, tool validation failure, approval pause, and state checkpoint is transparent, minimal, strictly typed, and persists cleanly to PostgreSQL/SQLite without framework state-serialization friction or version churn.
- **Trade-offs:** Requires writing retry, loop-guard, and state serialization code directly (~350 lines).
- **Alternatives Rejected:** LangGraph / AutoGen — added abstraction layers and dependencies that obscure financial transaction boundaries and pause/resume SQL locking for a well-scoped single-agent workflow.

---

## 2. LLM Provider Abstraction

- **Problem:** Support free-tier cloud providers (Gemini, Groq), local execution (Ollama), and deterministic zero-API-key testing (`fake`) without coupling business logic to any vendor SDK.
- **Options Considered:**
  1. Vendor-specific SDKs (`google-genai`, `groq`, etc.).
  2. Thin `LLMProvider` ABC backed by `httpx` REST calls + `FakeLLMProvider`.
- **Selected Approach:** Abstract `LLMProvider` interface (`backend/app/agents/llm/base.py`) with `GeminiProvider`, `GroqProvider`, `OllamaProvider`, and `FakeLLMProvider` using `httpx`.
- **Reason for Selection:** Zero SDK version conflicts, uniform error classification (`LLMRateLimitError`, `LLMTimeoutError`, `LLMTransientError`, `LLMMalformedResponseError`), straightforward mocking with `httpx.MockTransport`, and one-env-var switching (`LLM_PROVIDER`).
- **Trade-offs:** Must maintain small JSON schema normalization helpers (e.g., stripping `additionalProperties`/`$defs` for Gemini function declarations).
- **Alternatives Rejected:** Vendor SDKs — heavy transitive dependency trees and inconsistent exception hierarchies.

---

## 3. Database Choice

- **Problem:** Support production ACID transactions, row-level locking, and partial unique indexes while staying effortless to run locally and inside isolated pytest/evaluation databases.
- **Options Considered:**
  1. PostgreSQL only.
  2. SQLite only.
  3. PostgreSQL primary (Docker Compose) + SQLite optional local/test mode via SQLAlchemy 2.0 portable models.
- **Selected Approach:** PostgreSQL 16 as primary DB in Docker Compose + SQLite with WAL mode and `BEGIN IMMEDIATE` write locks for local development, unit tests, and evals.
- **Reason for Selection:** Delivers full Postgres concurrency semantics in production and fast, zero-setup reproducible tests locally.
- **Trade-offs:** Must carefully normalize naive/aware datetimes (`ensure_utc`) and maintain dual `sqlite_where`/`postgresql_where` expressions on partial unique indexes.
- **Alternatives Rejected:** NoSQL/document stores — unsuitable for relational foreign keys, decimal ledgers, and ACID refund constraints.

---

## 4. Persistent Workflow Execution

- **Problem:** Human approval waits can last minutes, hours, or survive container restarts/redeployments.
- **Options Considered:**
  1. In-memory `asyncio.Future` / Python dict holding paused runs.
  2. Background task queue (Celery/Redis) storing serialized coroutines.
  3. Database-persisted `agent_runs.conversation_state` (JSON) + `approval_requests` table.
- **Selected Approach:** Persist full sanitized message history, tool-call counters, and `pending_approval_id` directly inside `agent_runs` and resume synchronously via `ApprovalWorkflow`.
- **Reason for Selection:** Zero extra infrastructure (no Redis/Celery required for free single-command Compose startup), 100% recoverable after process crashes or restarts (verified by engine-disposal restart tests).
- **Trade-offs:** Larger JSON column footprint per agent run; synchronous continuation during reviewer click adds LLM call latency to the approve HTTP request (acceptable for ops dashboard; async worker can be layered on later).
- **Alternatives Rejected:** In-memory state — violates durability requirement and loses pending approvals on restart.

---

## 5. Idempotency Strategy

- **Problem:** Network retries, repeated LLM tool calls, or double-clicked approval buttons must never create duplicate refunds.
- **Options Considered:**
  1. Application-level check-before-insert only.
  2. Unique `idempotency_key` + partial unique index on active/completed refunds per order.
- **Selected Approach:** Dual DB-level constraints (`refunds.idempotency_key UNIQUE` + `uq_refunds_active_order_id` partial unique index) paired with deterministic key generation (`refund:<ticket_id>:<order_number>`) and replay detection returning `IDEMPOTENT_REPLAY`.
- **Reason for Selection:** Application checks alone fail under concurrency; DB constraints guarantee correctness even across multiple backend instances.
- **Trade-offs:** Reusing the same key with a different order or amount explicitly fails with `IDEMPOTENCY_KEY_CONFLICT`.
- **Alternatives Rejected:** App-only deduplication — vulnerable to TOCTOU races.

---

## 6. Concurrency Control

- **Problem:** Two simultaneous tickets targeting the same order can race through eligibility checks.
- **Options Considered:**
  1. Optimistic retries without locking.
  2. Row-level pessimistic locking (`SELECT ... FOR UPDATE` on Postgres, `BEGIN IMMEDIATE` + `WAL` + `busy_timeout=30000` on SQLite) backed by the partial unique index and `IntegrityError` fallback.
- **Selected Approach:** Pessimistic locking inside `issue_refund` and `ApprovalWorkflow` plus the partial unique index safety net.
- **Reason for Selection:** Guarantees strictly one refund created under simultaneous multi-threaded/multi-worker execution (verified by dual-ticket concurrent tests).
- **Trade-offs:** Serializes concurrent writes on SQLite briefly; PostgreSQL locks only the single target `orders` / `approval_requests` row.
- **Alternatives Rejected:** Python `threading.Lock` — fails completely across multiple OS processes or containers.

---

## 7. Refund Policy Enforcement

- **Problem:** Prevent prompt injection, LLM hallucinations, or duplicated endpoint logic from issuing unauthorized refunds.
- **Options Considered:**
  1. Prompt-based policy instructions only.
  2. Scattered checks inside tool handlers and approval routes.
  3. Centralized `RefundPolicyService` (`backend/app/policies/refund_policy.py`).
- **Selected Approach:** Single centralized `RefundPolicyService` invoked by both `issue_refund` and `ApprovalWorkflow`.
- **Reason for Selection:** Guarantees deterministic enforcement of customer ownership (checked first to prevent info leakage), fraud blocks (enforced even on approved calls), 30-day actual delivery window, max 1 refund/order, payment capture, and \$100 auto-approval threshold. `approval_verified` is never exposed in any LLM tool schema (`extra="forbid"`).
- **Trade-offs:** Policy changes require updating backend code/config rather than editing prompts (intentional safety property).
- **Alternatives Rejected:** Prompt-only guardrails — trivially bypassed by adversarial user inputs.

---

## 8. Human Approval Design

- **Problem:** Reviewers must approve, edit, or reject refunds > \$100 with full ticket/order context and protection against stale state.
- **Options Considered:**
  1. Blindly execute whatever refund payload was queued when created.
  2. Revalidate `RefundPolicyService` atomically at decision time, commit financial record first, then resume LLM reply generation.
- **Selected Approach:** Full policy revalidation at approval time + separate financial commit before post-approval LLM reply + immutable `original_payload` snapshot when edited.
- **Reason for Selection:** If an order becomes fraud-flagged or refunded while waiting in the queue, approval is blocked automatically (`422` + customer notification). Committing the refund before resuming the LLM ensures a transient LLM outage never triggers a second refund.
- **Trade-offs:** Slightly more state transitions (`APPROVED` vs `EDITED_APPROVED` vs `REJECTED`).
- **Alternatives Rejected:** Fake UI-only approval flags — violates auditability and safety.

---

## 9. Evaluation Methodology

- **Problem:** Verify accuracy, safety, performance, and resilience deterministically without flaky paid API calls, while also supporting real free-tier model comparisons.
- **Options Considered:**
  1. Manual spot-checking only.
  2. Live-LLM-only tests (flaky, rate-limited, non-reproducible).
  3. Dual-mode automated evaluation runner (`python -m evals.run`) with 36 structured cases (16 operational, 12 adversarial, 8 resilience) supporting both `fake` scripted mode and real providers (`--compare gemini,groq`).
- **Selected Approach:** Isolated temporary SQLite database per case, strict quantitative safety counters (policy violations, unauthorized data leaks, duplicate refunds, prompt-injection wins), performance percentiles (`p95`), and honest skipping when live API keys are absent.
- **Reason for Selection:** Deterministic safety tests run in ~6 seconds in CI with zero external dependencies, catching real regressions (for example, the evaluation suite caught `FakeLLMProvider` parsing `$100` from ticket subjects instead of message bodies during development!).
- **Trade-offs:** Heuristic/scripted fake mode verifies backend guardrails and orchestration rather than live LLM natural-language reasoning quality; real free-tier runs should be performed once API keys are configured.
- **Alternatives Rejected:** Fabricated comparison tables — violates engineering integrity.
