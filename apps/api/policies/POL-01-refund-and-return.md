---
document_id: POL-01
title: Refund and Return Policy
owner_team: Customer Operations
versions:
  - version: 1
    label: "2025.1"
    kind: ORIGINAL
    effective_from: 2025-04-01
    published_on: 2025-03-15
    recorded_at: 2025-03-15T10:00:00Z
    summary: Initial publication of return windows, item conditions and refund basis.
  - version: 2
    label: "Festive Season 2026"
    kind: REVISION
    effective_from: 2026-10-15
    effective_to: 2026-11-16
    published_on: 2026-10-01
    recorded_at: 2026-10-01T09:30:00Z
    summary: Temporary 45-day standard return window for orders placed from 15 October to 15 November 2026 inclusive.
  - version: 3
    label: "Addendum A (2026-12-01)"
    kind: ADDENDUM
    effective_from: 2026-12-01
    published_on: 2026-11-20
    recorded_at: 2026-11-20T08:00:00Z
    summary: Shortens the standard return window in section 2.1 to 15 days for orders placed on or after 1 December 2026. Every other section of version 1 stays in force.
---

# POL-01 Refund and Return Policy

This policy sets out when a delivered item may be returned and what is refunded. Amounts are
calculated under POL-07, refunds are paid under POL-09, and conflicts between policies are
settled by the precedence rules in POL-10 section 2.

## 1. Scope

### POL-01-1.1 Scope of this policy
<!-- clause: {} -->
This policy applies to every order placed on the OpsLedger demo storefront and delivered to an
address in India. A clause that names a product category, region, account tier or refund reason
applies only to that case. Where no specific clause applies, the general clauses of this policy
govern.

## 2. Return windows

### POL-01-2.1 Standard return window
<!-- clause: {reason: CHANGE_OF_MIND, params: {return_window_days: 30}} -->
A customer who no longer wants an item may return it within 30 days of the delivery date shown
in the carrier's tracking record. The window is counted in calendar days and ends at 23:59 India
Standard Time on the last day.

### POL-01-2.2 Electronics return window
<!-- clause: {category: ELECTRONICS, reason: CHANGE_OF_MIND, priority: 60, params: {return_window_days: 7}} -->
Electronics may be returned for change of mind only within 7 days of delivery, with all
accessories, manuals and original packaging. This shorter window protects resale value and
applies in place of the standard window in section 2.1.

### POL-01-2.3 Perishable goods
<!-- clause: {category: PERISHABLE, priority: 70, params: {returnable: false}} -->
Perishable goods, including fresh food, flowers and chilled items, cannot be returned and are
not refundable once delivered, for food-safety reasons. This applies whatever the reason given
for the request.

### POL-01-2.4 Personal care and hygiene products
<!-- clause: {category: PERSONAL_CARE, reason: CHANGE_OF_MIND, priority: 60, params: {return_window_days: 10}} -->
Personal care products may be returned for change of mind within 10 days of delivery, and only
if the manufacturer's seal is unbroken. Opened personal care products cannot be returned for
change of mind.

## 3. Condition and refund basis

### POL-01-3.1 Condition of returned items
<!-- clause: {reason: CHANGE_OF_MIND} -->
A change-of-mind return must be unused, in its original packaging and with all tags attached.
An item that fails this inspection is sent back to the customer and no refund is made.

### POL-01-3.2 What a return refunds
<!-- clause: {} -->
An accepted return refunds the price paid for the returned units, including the tax charged on
them and net of their share of any order discount, calculated under POL-07. The original
shipping fee is not refunded for change-of-mind returns.

## 4. Return logistics

### POL-01-4.1 Return pickup fee
<!-- clause: {reason: CHANGE_OF_MIND, params: {return_pickup_fee_amount: "99"}} -->
A reverse-pickup fee of ₹99 is deducted from change-of-mind refunds. Returns caused by damage,
defects, wrong items or delivery failures carry no pickup fee. Account tier benefits in POL-06
may waive this fee.

## F1. Festive Season 2026 (version 2, time-limited)

### POL-01-F1.1 Festive season return window
<!-- clause: {version: 2, reason: CHANGE_OF_MIND, supersedes: [POL-01-2.1], params: {return_window_days: 45}} -->
For orders placed from 15 October 2026 to 15 November 2026 inclusive, the standard change-of-mind
return window in section 2.1 is 45 days from delivery. Orders placed outside these dates are not
affected. Category-specific windows in sections 2.2 to 2.4 are unchanged.

## A1. Addendum A, effective 1 December 2026 (version 3)

### POL-01-A1.1 Standard return window from 1 December 2026
<!-- clause: {version: 3, reason: CHANGE_OF_MIND, supersedes: [POL-01-2.1], params: {return_window_days: 15}} -->
For orders placed on or after 1 December 2026, the standard change-of-mind return window in
section 2.1 is 15 days from delivery. Orders placed before 1 December 2026 keep the window that
applied on their order date. This addendum changes section 2.1 only: sections 1.1 and 2.2 to
4.1 remain in force unchanged.
