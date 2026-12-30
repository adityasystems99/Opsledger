---
document_id: POL-07
title: Partial Refunds and Item-Level Calculations
owner_team: Finance
versions:
  - version: 1
    label: "2025.1"
    kind: ORIGINAL
    effective_from: 2025-04-01
    published_on: 2025-03-20
    recorded_at: 2025-03-20T09:00:00Z
    summary: How refund amounts are calculated per line and unit, including discounts, tax, rounding and caps.
---

# POL-07 Partial Refunds and Item-Level Calculations

Every refund amount is calculated by these rules, line by line, by the deterministic rules
engine. No person or assistant estimates an amount.

## 1. Line-level calculation

### POL-07-1.1 Unit basis
<!-- clause: {} -->
A refund is calculated per order line: the unit price paid multiplied by the number of units
being refunded on that line.

### POL-07-1.2 Discount allocation
<!-- clause: {} -->
An order-level discount is shared across lines in proportion to each line's value before
discount. A refunded unit carries its share of the discount, so the customer is refunded what
they actually paid for that unit.

### POL-07-1.3 Tax
<!-- clause: {} -->
GST is refunded in proportion to the taxable value refunded on each line, at the rate charged on
the original order.

### POL-07-1.4 Rounding
<!-- clause: {} -->
Each line amount is rounded to the nearest paisa, with halves rounded up. The refund total is the
sum of the rounded line amounts. Amounts are calculated in exact decimal arithmetic, never in
binary floating point.

## 2. Fees and quantities

### POL-07-2.1 Shipping fee
<!-- clause: {references: [POL-01-3.2, POL-02-2.1]} -->
The shipping fee is refunded only when every item of the order is refunded because of a failure
on our side: damage, defect, wrong item, non-delivery or severe delay. It is not refunded on
change-of-mind or partial refunds, except as late-delivery compensation under POL-02.

### POL-07-2.2 Claimed versus supported quantity
<!-- clause: {references: [POL-04-1.3]} -->
Only units that are supported by evidence or verified by a reviewer are refunded. If a customer
claims more units than are supported, the supported units are quoted and the rest are held
until evidence is provided.

### POL-07-2.3 Restocking fee for opened electronics
<!-- clause: {category: ELECTRONICS, reason: CHANGE_OF_MIND, params: {restocking_fee_bps: 1000}} -->
Opened electronics returned for change of mind incur a restocking fee of 10% of the unit price,
deducted per unit.

## 3. Caps

### POL-07-3.1 Cumulative caps
<!-- clause: {priority: 90} -->
The total refunded on an order, across all refunds, can never exceed the amount the customer
paid for it, and the units refunded on a line can never exceed the units bought. A request that
would breach either cap is reduced to the remaining amount or quantity.
