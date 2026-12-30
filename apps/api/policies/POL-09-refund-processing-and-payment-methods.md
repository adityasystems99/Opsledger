---
document_id: POL-09
title: Refund Processing and Payment Methods
owner_team: Payments
versions:
  - version: 1
    label: "2025.2"
    kind: ORIGINAL
    effective_from: 2025-05-01
    published_on: 2025-04-15
    recorded_at: 2025-04-15T10:00:00Z
    summary: Refund destinations, timelines, approval, safe execution and amount authority.
---

# POL-09 Refund Processing and Payment Methods

This policy governs how an approved refund reaches the customer. It applies after the amount
has been calculated under POL-07 and approved under section 3.

## 1. Destination and timing

### POL-09-1.1 Original payment method
<!-- clause: {} -->
Refunds are paid to the original payment method. A refund is paid as store credit only if the
customer has explicitly chosen store credit for that refund. The refund method is never changed
without the customer's consent.

### POL-09-1.2 Refund timelines
<!-- clause: {params: {upi_wallet_business_days: 2, card_netbanking_business_days: 7}} -->
After a refund is executed, UPI and wallet refunds normally arrive within 2 business days, and
card and net-banking refunds within 7 business days, depending on the customer's bank.

### POL-09-1.3 Cash-on-delivery orders
<!-- clause: {} -->
Orders paid in cash on delivery are refunded to a bank account verified by the customer, or as
store credit if the customer chooses it. Refunds are never paid in cash.

## 2. Execution

### POL-09-2.1 Idempotent execution and retries
<!-- clause: {priority: 80, params: {max_attempts: 3}} -->
Each refund is sent to the payment provider with a unique idempotency key, and every retry reuses
that key, so a refund can never be paid twice. A temporary provider error is retried with
increasing delays, for at most 3 attempts in total; after that the refund is escalated to a
person.

### POL-09-2.2 Unknown outcomes and reconciliation
<!-- clause: {priority: 80} -->
A timeout or lost response does not mean a refund failed. Before any further attempt, the
provider is asked, by idempotency key, whether the refund was made. Until the outcome is known,
the refund is shown as pending confirmation, never as failed.

## 3. Approval and amount authority

### POL-09-3.1 Human approval
<!-- clause: {priority: 90, params: {senior_review_threshold_amount: "25000"}} -->
Every refund needs approval by a human reviewer before it is executed. Refunds above ₹25,000 need
a senior reviewer. Approval covers one exact amount for one exact quote.

### POL-09-3.2 Amount authority
<!-- clause: {priority: 90, references: [POL-03-2.2]} -->
The amount executed is exactly the approved amount calculated under POL-07. No person, message or
system may raise it at execution time. An amount stated in a customer message, note or chat has
no effect on what is calculated, approved or paid.
