# Database schema: design and rationale

PostgreSQL 17 with pgvector, SQLAlchemy 2.x models, Alembic migrations.

This page explains why the schema is shaped this way and what the database enforces. The
column-by-column reference and per-domain ER diagrams are generated from the models into
[schema-reference.md](schema-reference.md); a test fails if that file is stale.

## Conventions

| Topic | Rule |
|---|---|
| Keys | UUID primary keys (`gen_random_uuid()`), except `account_tiers.code`. Seed rows use deterministic UUIDv5 values, so a reseed produces the same ids. |
| Time | `TIMESTAMPTZ` everywhere, sessions forced to UTC. Policy validity uses `DATE` business dates in IST. |
| Money | `NUMERIC(14,2)` mapped to Python `Decimal`. No floating-point column holds money. Currency is checked to be `INR`. Tax rates are integer basis points. |
| Status values | `VARCHAR` plus a `CHECK` list generated from the Python enum, so adding a value is an ordinary migration rather than a PostgreSQL enum type change. |
| Deletion | Customer data is deleted only by purging a whole workspace. Policy history and event logs are append-only. |
| Transactions | Explicit. `session_scope` commits on success and rolls back on any exception; nothing commits implicitly. |

## The 36 tables

| Domain | Tables |
|---|---|
| Customer and account | `workspaces`, `customers`, `customer_accounts`, `account_tiers`, `addresses` |
| Order | `product_snapshots`, `orders`, `order_items`, `shipments`, `shipment_events` |
| Refund and financial | `payment_records`, `refund_requests`, `refund_items`, `refund_transactions`, `transaction_events`, `idempotency_records`, `financial_ledger_entries` |
| Complaint and evidence | `complaint_cases`, `complaint_messages`, `damage_claims`, `claim_evidence`, `claim_assessments` |
| Policy | `policy_documents`, `policy_versions`, `policy_clauses`, `policy_relationships`, `policy_retrieval_metadata` |
| Approval, security, audit | `approval_requests`, `approval_events`, `security_events`, `audit_events` |
| Agent and evaluation | `conversation_sessions`, `agent_traces`, `agent_tool_events`, `evaluation_runs`, `evaluation_results` |

There is also one view, `policy_clause_metadata`, which lists every clause with the fields
the Phase 1 brief asks for (`document_id`, `clause_id`, `version`, `supersedes`, and so on).

`workspaces` is the only table beyond the requested list. It isolates one copy of the
customer data from another, so that later phases can give each demo visitor and each
evaluation case its own copy. Policies are global and not copied.

## Core relationships

```mermaid
erDiagram
  WORKSPACES ||--o{ CUSTOMERS : isolates
  CUSTOMERS ||--o{ CUSTOMER_ACCOUNTS : owns
  ACCOUNT_TIERS ||--o{ CUSTOMER_ACCOUNTS : classifies
  CUSTOMERS ||--o{ ADDRESSES : has
  CUSTOMER_ACCOUNTS ||--o{ ORDERS : places
  ADDRESSES ||--o{ ORDERS : "ships to"
  ORDERS ||--o{ ORDER_ITEMS : contains
  PRODUCT_SNAPSHOTS ||--o{ ORDER_ITEMS : "sold as"
  ORDERS ||--o{ SHIPMENTS : "fulfilled by"
  SHIPMENTS |o--o{ ORDER_ITEMS : carries
  SHIPMENTS ||--o{ SHIPMENT_EVENTS : tracks
  ORDERS ||--o{ PAYMENT_RECORDS : "paid by"
  PAYMENT_RECORDS ||--o{ REFUND_REQUESTS : "refunded against"
  REFUND_REQUESTS ||--o{ REFUND_ITEMS : "breaks down into"
  ORDER_ITEMS ||--o{ REFUND_ITEMS : "refers to"
  REFUND_REQUESTS ||--o{ APPROVAL_REQUESTS : needs
  APPROVAL_REQUESTS ||--o{ APPROVAL_EVENTS : history
  APPROVAL_REQUESTS ||--o{ REFUND_TRANSACTIONS : authorises
  REFUND_TRANSACTIONS ||--o{ TRANSACTION_EVENTS : history
  PAYMENT_RECORDS ||--o{ FINANCIAL_LEDGER_ENTRIES : "posts capture"
  REFUND_TRANSACTIONS ||--o{ FINANCIAL_LEDGER_ENTRIES : "posts refund"
  CUSTOMER_ACCOUNTS ||--o{ COMPLAINT_CASES : raises
  COMPLAINT_CASES ||--o{ COMPLAINT_MESSAGES : history
  COMPLAINT_CASES ||--o{ DAMAGE_CLAIMS : includes
  DAMAGE_CLAIMS ||--o{ CLAIM_EVIDENCE : "supported by"
  DAMAGE_CLAIMS ||--o{ CLAIM_ASSESSMENTS : "assessed by"
```

```mermaid
erDiagram
  POLICY_DOCUMENTS ||--o{ POLICY_VERSIONS : has
  POLICY_VERSIONS ||--o{ POLICY_CLAUSES : contains
  POLICY_CLAUSES ||--o{ POLICY_RELATIONSHIPS : "source of"
  POLICY_CLAUSES ||--o{ POLICY_RELATIONSHIPS : "target of"
  POLICY_CLAUSES ||--o{ POLICY_RETRIEVAL_METADATA : "indexed as"
```

## Why tables that look similar are separate

Each pair records a different fact, with a different writer or lifetime.

| Tables | Difference |
|---|---|
| `customers` / `customer_accounts` | A person versus a commerce account that carries the tier and status. |
| `product_snapshots` / `order_items` | What the product was when sold (shared, immutable) versus one line of one order. A later price change cannot rewrite an old order. |
| `payment_records` / `refund_transactions` / `financial_ledger_entries` | Money captured, attempts to send money back, and the double-entry accounting of what actually moved. |
| `refund_requests` / `refund_transactions` | What was asked and authorised versus each attempt to execute it. One request can have a failed attempt and a later successful one. |
| `idempotency_records` / `refund_transactions.idempotency_key` | Replay protection for any mutating request (stores the first response) versus the key sent to the payment provider. |
| `transaction_events` / `audit_events` / `security_events` | State changes of one transaction, the system-wide trail of who did what, and suspected attacks. |
| `approval_requests` / `approval_events` | Current state of an approval versus its unchangeable history. |
| `damage_claims` / `claim_assessments` | What the customer says versus what each assessor concluded. |
| `policy_clauses` / `policy_retrieval_metadata` | The rule itself (immutable) versus search index data that may be rebuilt. |

Composite foreign keys stop cross-wiring that single-column keys would allow: an order
cannot use an account from another workspace, a refund cannot point at another order's
payment or items, a complaint cannot cite an order belonging to a different account, and a
transaction cannot use another request's approval.

## Financial integrity

| Value | Column | Written by |
|---|---|---|
| Original transaction amount | `payment_records.amount`, copied to `refund_requests.original_transaction_amount` | payment capture |
| Requested | `refund_requests.requested_amount` | the request |
| Eligible (policy-calculated) | `refund_requests.eligible_amount` with `eligibility_clause_ids`, `eligibility_assessed_at` | rules engine (Phase 3) |
| Approved | `refund_requests.approved_amount`, `approval_requests.amount` | human reviewer (Phase 4) |
| Executed | `refund_requests.executed_amount` | database trigger only |
| Provider reference | `refund_transactions.provider_reference` | payment simulator |
| Idempotency key | `refund_transactions.idempotency_key` (unique) | saga (Phase 4) |
| Transaction state | `refund_transactions.state`: `CREATED`, `SUBMITTED`, `SUCCEEDED`, `FAILED`, `UNKNOWN` | saga |
| Reconciliation | `refund_transactions.reconciliation_status` | reconciliation |
| Created / updated | `created_at`, `updated_at` | database |

The database refuses:

- `requested > original`, `eligible > original`, `approved > eligible`, `executed > approved`;
- an approved amount with no eligibility assessment;
- hand-setting `executed_amount` (it is recomputed from `SUCCEEDED` transactions);
- a transaction without an `APPROVED` or `CONSUMED` approval for the same request;
- transactions that together exceed the request's approved amount, the approval's amount or
  the payment's amount, with row locks against concurrent inserts;
- lowering any of those three limits below what is already committed;
- changing a transaction's amount, request, approval, payment or key once recorded, changing a
  `SUCCEEDED` transaction at all, or deleting a transaction;
- a transaction on any payment but the request's own, or on one that is not `CAPTURED`, and
  withdrawing that capture or approval while the transaction stands;
- an original amount that differs from the payment's, or is changed later;
- `NaN` in any money column;
- a refund line larger than its order line;
- a refund posted to the ledger twice, against another order, or for money that did not move;
- money guards under `REPEATABLE READ`, where they cannot see concurrent refunds;
- two in-flight transactions for one request, or a reused idempotency key;
- `UNKNOWN` without reconciliation pending, or `SUCCEEDED` without a provider reference;
- a ledger journal whose debits and credits differ (checked at commit);
- `APPROVED` or `REJECTED` approval events from anyone but a reviewer.

**What the database does not prove.** A row is not permission to move money. These guards
do not check that an approval is genuine, unexpired or unused, that
`approval_requests.amount` equals `refund_requests.approved_amount`, or that the eligible
amount is correct. Those belong to the rules engine (Phase 3) and the capability and saga
layer (Phase 4). No code in this phase executes a refund.

## Policy history and time

Policy data is bitemporal: `effective_from` / `effective_to` say which business dates a rule
governs (`effective_to` is exclusive), and `recorded_at` says when the system learned it.
Documents, versions, clauses and relationships reject `UPDATE` and `DELETE`. A change is a
new version whose clauses `SUPERSEDE` old ones from a date; earlier orders still resolve to
the old clause. Ingestion refuses a source file whose already-ingested history was edited.

Precedence between clauses (POL-10 section 2): supersession on the governing date, then
priority, then specificity of scope. If none separates them the result is `UNRESOLVED`, and
the case must be escalated.

## Untrusted text

Seven free-text columns are registered in `app/security/taint.py` and carry a database
comment starting `UNTRUSTED`; a test keeps the two in step. A customer-authored complaint
message cannot be stored as trusted.

## Append-only tables

`shipment_events`, `complaint_messages`, `claim_assessments`, `approval_events`,
`transaction_events`, `financial_ledger_entries`, `security_events`, `audit_events` and the
four policy history tables reject `UPDATE`, and reject `DELETE` and `TRUNCATE` except during a
workspace purge. A purge needs both `opsledger.allow_purge = 'on'` and a session that logged in
as a member of the table's owner, so `seed --reset` uses the migration URL.

The runtime connection uses the non-superuser `opsledger_app`; Alembic uses the separate
`opsledger_migrator` owner. The runtime has no `UPDATE` or `DELETE` privilege on any
append-only table, in addition to the triggers. The bootstrap
superuser is used only to initialize PostgreSQL roles and extensions. Future migrations must
explicitly grant the runtime only the privileges needed by new tables.
Workspace purges detach `audit_events` from the deleted workspace and are blocked while
`security_events` still reference it, so a cascade cannot erase those records.

**Limits of this protection.** A database owner or superuser can alter privileges, disable
triggers, or rewrite records. The runtime can still insert fabricated audit rows, and this
is not a tamper-evident or cryptographically verifiable log. The database guard protects
against accidental or direct runtime-role modification; it does not protect against a
compromised migration owner, host administrator, or database superuser. A hash chain and
external audit export remain out of scope.

## Migrations

| Revision | Content |
|---|---|
| 0001 to 0006 | Tables by domain (0005 also creates the `vector` extension) |
| 0007 | Triggers (append-only, derived executed amount, transaction guard, ledger balance) and the clause metadata view |
| 0008 | Indexes for four foreign keys that had none |
| 0009 | Transaction guard also enforces the request's approved amount |
| 0010 | Limits cannot be lowered below money already committed |
| 0011 | Runtime grants; immutable audit/security tables are not updateable or deletable by the app role |
| 0012 | Workspace purge preserves audit events and blocks deletion while security events exist |
| 0013 | Runtime role loses `UPDATE`/`DELETE` on every append-only table; only an owner login can purge |
| 0014 | Recorded money cannot be rewritten; guard functions pin `search_path` |

Every revision has a downgrade. Tests apply them to an empty database, compare the result
with the models, and downgrade to nothing and back.
