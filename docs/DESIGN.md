# Wallet consultation billing design

This proposal covers the six-page Django Wallet-Based Per-Minute Session Billing assignment. The PDF defines the business requirements. The pasted request adds the stack, concurrency, API, testing, and delivery requirements. The choices below are proposed for approval before implementation.

## Requirement traceability

| Source | Requirement | Planned implementation and verification |
| --- | --- | --- |
| PDF §1 | Wallet per user, balance lookup, mock credit, billing debit, nonnegative balance | Wallet created atomically with USER registration. A PostgreSQL check protects balance. Ledger tests reconcile every credit and debit. |
| PDF §1 | At least five times the minute rate to start | Compare the locked balance with five times the stored rate. Test one paisa below the threshold and exact equality. |
| PDF §2 | Recharge initiation and mock callback with pending, success, and failed statuses | Unique server-generated reference, protected callback, terminal outcomes, stored amount, and atomic credit. Test invalid amounts, failed callbacks, duplicate success, and concurrent success. |
| PDF §3 | Assign, accept, start, and end in order | Central transition table and role checks. Test invalid transitions, unrelated actors, and both manual ending roles. The optional cancellation and failure paths are omitted. |
| PDF §3 | At most one in-progress session per user and a fixed started rate | Serialize starts on the wallet and enforce a PostgreSQL partial unique constraint. Keep the persisted rate out of update payloads and test competing starts and rate immutability. |
| PDF §4 | Per-minute periodic charging with no duplicate charges | Synchronous settlement, minute ordinals, and a unique constraint. Test retries, concurrent ticks, delayed catch-up, partial minutes, and completed sessions. |
| PDF §5 | Stop when balance cannot pay for the next minute | Complete with SYSTEM and INSUFFICIENT_BALANCE. Persist the effective end, actual duration, billed minutes, and total. Test residual funds, exact depletion, and a delayed unaffordable tick. |
| PDF §6 | Six mandatory tests | Starting balance failure, two-minute happy path, exhausted funds, invalid transition, duplicate successful callback, and duplicate billing. |
| PDF §8 and pasted request | Git repository, setup, tests, diagrams, decisions, and AI disclosure | Include migrations, pinned dependencies, Docker/Compose, environment example, Ruff, README, ER and state diagrams, and API examples. Verify the setup and disclose the actual AI assistance. |
| Pasted request §§2–10 | Stack, authentication, API docs, transaction and authorization guarantees | Python 3.12, Django, DRF, PostgreSQL, Simple JWT, pytest/pytest-django, and drf-spectacular. Cover permissions, rollback, session-end contention, and ledger integrity in PostgreSQL. |

## Application structure

| Django app | Responsibility |
| --- | --- |
| Users | Custom user, public USER registration, JWT, and operator provisioning of PROVIDER accounts. |
| Wallets | Balance, recharge lifecycle, and append-only ledger writes used by recharge and billing. |
| Consultations | Session persistence, visibility and actor permissions, state machine, assignment, start, and completion. |
| Billing | Minute records, deterministic settlement, and a synchronous internal trigger. Manual end and scheduled ticks share settlement. |

Views handle HTTP and delegate to services. Serializers validate request shapes and represent results. Services enforce authorization-sensitive invariants and raise typed business errors. The consultation state machine validates all transitions, including automatic completion. Structured logs for committed recharge outcomes, transitions, and billing results are emitted after commit using identifiers and amounts. Passwords, JWTs, and internal credentials stay out of logs.

## Database schema

All money is INR in two-decimal DecimalFields. IDs exposed by the API are opaque where practical. Timestamps are timezone-aware. Financial and session history uses protected foreign keys. Explicit choices and database checks enforce valid status and amount ranges. PostgreSQL supplies transactional locking and partial uniqueness.

| Model | Fields and constraints |
| --- | --- |
| User | Django custom user based on AbstractUser with USER or PROVIDER role. Unique username. Django staff permissions are independent from role. |
| Wallet | One-to-one USER, balance default 0, created and updated timestamps. Check balance ≥ 0. Choose money precision and input bounds together so a recharge exceeding the representable wallet maximum fails atomically. |
| RechargeTransaction | User FK, positive amount, unique UUID reference, PENDING/SUCCESS/FAILED status, creation and resolution timestamps. Terminal outcomes have a resolution timestamp. |
| ConsultationSession | Owner FK, optional provider FK, state, immutable rate set at creation, timestamps, ending actor type and optional actor FK, ending reason, talk duration as a DurationField, billed minutes, and total charged. Check valid combinations of status, provider and lifecycle fields, positive rate, nonnegative totals and duration, and end ≥ start. Partial unique on owner where state is IN_PROGRESS. Index in-progress IDs for tick discovery and provider/state for provider lookup. |
| BillingRecord | Session FK, positive minute ordinal, positive charged amount, and creation timestamp. Unique on (session, minute ordinal). The ordinal and session start identify the covered interval. |
| WalletTransaction | Wallet FK, CREDIT/DEBIT, positive amount, resulting balance, optional unique recharge FK, optional unique billing record FK, and creation timestamp. Check nonnegative resulting balance, credit tied to recharge, and debit tied to billing. Index wallet and ledger ID for history order. |

Session counters and wallet balances are transactionally maintained summaries. Audit checks reconcile the session against its minute records and each wallet against its ledger. Ledger rows are written by services and expose no update/delete API.

## Session lifecycle and authority

```mermaid
stateDiagram-v2
    [*] --> UNASSIGNED
    UNASSIGNED --> ASSIGNED: Owner assigns a provider
    ASSIGNED --> ACCEPTED_BY_PROVIDER: Assigned provider accepts
    ACCEPTED_BY_PROVIDER --> IN_PROGRESS: Owner starts
    IN_PROGRESS --> COMPLETED: Owner or assigned provider ends
    IN_PROGRESS --> COMPLETED: System ends for insufficient balance
```

For this mock assignment, the owner selects an active PROVIDER and supplies the rate on creation. A production deployment would need an authoritative pricing source. There is no rate editing API. The assigned provider gains read access at assignment. Other principals receive 404 for sessions outside their visibility. A visible session action by the wrong actor receives 403. An authorized actor attempting a transition from the wrong state receives 400.

## API contract

Routes use `/api/v1`. JSON money values are decimal strings, timestamps are ISO 8601 UTC, and talk duration is represented as a duration string. User-facing routes default to JWT authentication. Validation and business errors use a stable `code`, human-readable `detail`, and optional field errors.

| Method and route | Actor and input | Success |
| --- | --- | --- |
| POST /auth/register/ | Public. Username and password. Role assigned by server. | 201, user ID, username, role |
| POST /auth/token/ | Public. Username and password. | 200, access and refresh |
| POST /auth/token/refresh/ | Public. Refresh token. | 200, new access |
| GET /wallet/ | USER. | 200, balance and currency |
| POST /wallet/recharges/ | USER. Amount. | 201, reference, amount, status |
| POST /internal/recharge-callback/ | Dedicated mock callback credential. Reference and SUCCESS or FAILED. | 200, reference and final status |
| POST /consultations/ | USER. Rate per minute. | 201, session |
| GET /consultations/{id}/ | Owner or assigned provider. | 200, session |
| POST /consultations/{id}/assign/ | Owner. Provider ID. | 200, session |
| POST /consultations/{id}/accept/ | Assigned provider. | 200, session |
| POST /consultations/{id}/start/ | Owner. | 200, session |
| POST /consultations/{id}/end/ | Owner or assigned provider. | 200, settled session |
| POST /internal/consultations/{id}/bill/ | Dedicated billing credential. No timestamps accepted. | 200, session and newly billed minutes. Completed sessions return zero newly billed minutes. |

The session response includes ID, owner and provider IDs, state, rate, start and end timestamps, ending actor and reason, talk duration, billed minutes, and total charged. Insufficient start funds and an existing active session return 400 with distinct codes. An unknown recharge returns 404. A repeated callback with the same terminal outcome returns 200 without a second effect. A conflicting terminal outcome returns 409. Unknown billing session IDs return 404. OpenAPI describes JWT and the separate internal credentials.

Internal credentials come from independent environment settings, are compared in constant time, and grant access only to their respective endpoints. Missing credentials disable the relevant endpoint. Use TLS when deployed beyond local development. A synchronous management command discovers in-progress IDs and processes each in its own short transaction, allowing periodic scheduling without additional services. Concurrent discovery is safe because settlement rechecks state under lock.

## Transaction and locking strategy

- Registration creates the USER and wallet in one transaction. Recharge initiation stores a pending row and generates the reference server-side.
- A callback locks the recharge first, rechecks terminal state, then locks the wallet for a successful credit. It writes the balance, credit ledger entry and SUCCESS status in one transaction. A failed callback records FAILED under the recharge lock.
- Assign and accept lock only the session. Start, end and billing lock the session first and then the owner's wallet. A stable session owner lets services resolve the wallet without acquiring a user lock. Each operation acquires at most one wallet and never takes a session or recharge lock after it.
- Start checks the locked balance and looks for another in-progress session after acquiring the wallet lock. The partial unique constraint backs up that check. Translate only the named uniqueness violation into the active-session business error, outside the failed atomic block or after rolling back a savepoint.
- Billing and end read the server clock after acquiring the locks and run the same catch-up algorithm. All resulting debits, minute records, ledger rows, and session changes commit together. A waiting tick rechecks completion and returns without charging. A waiting manual end against an already completed session returns the invalid-transition error.
- Billing batches are scoped to one session. Write one audit row and one ledger entry per paid minute, with the running post-debit balance. Use batched inserts if needed and preserve a single transaction for settlement.

## Billing policy proposed for approval

The PDF specifies a three-minute example and termination when the next minute is unaffordable. It leaves partial-minute rounding, collection timing, and the effect of delayed ticks open.

- Charge at the end of each complete minute measured from the persisted start. Partial minutes are free. Capture one timezone-aware cutoff per operation after locking. Compute elapsed time with timedelta arithmetic and integer division by 60 seconds. If the clock moves backward, clamp the cutoff to the last paid boundary, or to the start if no minutes have been paid.
- Let due minutes be the full minutes through the cutoff minus billed minutes. Pay the affordable prefix in order. If any due minute cannot be paid, complete as SYSTEM / INSUFFICIENT_BALANCE at the end of the last paid minute. The unpaid minute and any later time are outside the recorded consultation.
- On a periodic tick, also test whether there is enough balance to enter the next minute after settling all due minutes. If funds are below the rate, complete as SYSTEM at the last paid boundary, even when the tick observes a partial next minute. Exact depletion therefore ends the session at the boundary just paid. A tick at the same cutoff cannot charge another minute.
- On a manual end, settle the complete minutes first. If all due minutes can be paid, record the manual actor and cutoff, even if the remaining wallet could not fund a future minute. If an already-due minute is unaffordable, the system ending takes precedence. Competing operations follow session lock order.
- Actual talk duration is effective end minus start. Billed duration is billed minutes × 60 seconds. A delayed exhaustion can backdate the effective end to the funded boundary. Persist a separate completion processing timestamp so the audit trail shows when that decision was written. With no media integration, effective duration is derived from the session timeline. Prompt enforcement depends on trigger cadence. A recharge committed before a delayed tick can fund its backlog because settlement uses the locked current wallet balance.

| Rate | Starting balance | Event | Result |
| --- | --- | --- | --- |
| ₹50 | ₹250 | User ends at 59.999 seconds | Zero charge, balance ₹250, actual duration 59.999 seconds |
| ₹50 | ₹250 | Tick at 2:35, retry at 2:35 | Two minutes charged once, balance ₹150, session remains active |
| ₹50 | ₹250 | First tick at 3:00 | Three minutes charged, balance ₹100 |
| ₹50 | ₹290 | First tick at 7:20 | Five minutes charged, balance ₹40, system end effective at 5:00 |
| ₹50 | ₹250 | Tick at 5:00 | Five minutes charged, balance zero, system end at 5:00 |
| ₹50 | ₹250 | Provider ends at 4:59 | Four minutes charged, balance ₹50, actual duration 4:59 |
| ₹50 | ₹250 | Provider ends at 5:45 before a tick | Five minutes charged, balance zero, provider end at 5:45 because the partial minute is free |

A wallet with ₹40 against a ₹50 next minute is left untouched at termination. In the normal flow that residual can arise after paid minutes because the start gate requires at least ₹250.
