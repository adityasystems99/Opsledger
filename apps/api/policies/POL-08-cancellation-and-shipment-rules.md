---
document_id: POL-08
title: Cancellation and Shipment Rules
owner_team: Fulfilment
versions:
  - version: 1
    label: "2025.1"
    kind: ORIGINAL
    effective_from: 2025-04-01
    published_on: 2025-03-22
    recorded_at: 2025-03-22T10:00:00Z
    summary: Cancelling before and after dispatch, partial shipments, and the order of cancellation and refund.
---

# POL-08 Cancellation and Shipment Rules

This policy covers cancelling items that have not been delivered and how a cancellation and its
refund are carried out together.

## 1. Customer cancellations

### POL-08-1.1 Before dispatch
<!-- clause: {reason: CANCELLATION} -->
Items that have not been dispatched may be cancelled free of charge. The cancelled items are
refunded in full, including their tax, and the shipping fee is refunded if every item of the
order is cancelled.

### POL-08-1.2 After dispatch
<!-- clause: {reason: CANCELLATION, references: [POL-01-2.1]} -->
Dispatched items cannot be cancelled. The customer may refuse the delivery or return the item
under POL-01. We may ask the carrier to intercept a shipment, but interception is not
guaranteed.

### POL-08-1.3 Perishable cancellations
<!-- clause: {category: PERISHABLE, reason: CANCELLATION, params: {perishable_cancel_window_hours: 2}} -->
Perishable items can be cancelled only within 2 hours of the order being placed, because they
are prepared for dispatch soon after.

### POL-08-1.4 Partially shipped orders
<!-- clause: {reason: CANCELLATION} -->
On a partially shipped order, the items not yet dispatched may be cancelled individually under
section 1.1. Items already dispatched follow section 1.2.

## 2. Carrying out a cancellation with a refund

### POL-08-2.1 Cancel first, then refund
<!-- clause: {priority: 80, references: [POL-09-2.2]} -->
When a refund depends on cancelling a shipment, the cancellation is confirmed with the carrier
before the refund is requested. A confirmed cancellation is never reversed. If the refund
request then fails or its outcome is unknown, the refund is completed or escalated; the
cancellation stays in place.

### POL-08-2.2 Unknown refund outcome after cancellation
<!-- clause: {priority: 80, references: [POL-09-2.2]} -->
If a refund request times out after a cancellation, the refund is never reported to the customer
as failed. The case is held for reconciliation under POL-09 and the customer is told that the
refund is being confirmed.

## 3. Cancellations by us

### POL-08-3.1 Stock or fulfilment failures
<!-- clause: {reason: CANCELLATION, params: {auto_refund_business_days: 2}} -->
If we cancel items because we cannot fulfil them, the affected items are refunded in full within
2 business days without the customer having to ask.
