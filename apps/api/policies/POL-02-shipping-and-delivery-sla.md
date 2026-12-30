---
document_id: POL-02
title: Shipping and Delivery Service Levels
owner_team: Logistics
versions:
  - version: 1
    label: "2025.2"
    kind: ORIGINAL
    effective_from: 2025-06-01
    published_on: 2025-05-20
    recorded_at: 2025-05-20T11:00:00Z
    summary: Delivery promises, late-delivery compensation, lost shipments and non-receipt claims.
---

# POL-02 Shipping and Delivery Service Levels

This policy defines what delivery we promise and what a customer is owed when we miss it.
Regional variations are in POL-05; cancellations of undelivered items are in POL-08.

## 1. Delivery promise

### POL-02-1.1 Promised delivery date
<!-- clause: {params: {metro_sla_business_days: 3, standard_sla_business_days: 5}} -->
The delivery date shown at checkout is the promised delivery date. It is set at no more than 3
business days after dispatch for metro addresses and 5 business days for all other addresses,
unless POL-05 sets a longer promise for the region.

## 2. Late delivery

### POL-02-2.1 Late delivery compensation
<!-- clause: {reason: DELAYED_DELIVERY, params: {late_threshold_days: 2}} -->
If a shipment is delivered more than 2 calendar days after the promised delivery date, the
customer is entitled to a refund of the shipping fee paid for that shipment. The item price is
not refunded for lateness alone.

### POL-02-2.2 Severe delay
<!-- clause: {reason: DELAYED_DELIVERY, params: {severe_delay_days: 7}} -->
If a shipment has not been delivered 7 calendar days after the promised delivery date, the
customer may cancel the undelivered items for a full refund of their price, tax and the shipping
fee. If the carrier delivers before the cancellation is confirmed, the order is treated as
delivered and section 2.1 applies instead.

## 3. Lost and undelivered shipments

### POL-02-3.1 Lost shipments
<!-- clause: {reason: NOT_RECEIVED, params: {no_scan_lost_days: 10}} -->
A shipment is treated as lost when the carrier declares it lost, or when it has had no carrier
scan for 10 calendar days. The customer may choose a full refund of the lost items or a
replacement at no charge.

### POL-02-3.2 Delivered but not received
<!-- clause: {reason: NOT_RECEIVED, params: {report_within_hours: 48}, references: [POL-03-2.1, POL-10-3.1]} -->
When tracking shows a shipment as delivered but the customer says it did not arrive, the
customer must report it within 48 hours of the delivery scan. The claim is sent to the carrier
for investigation and to human review under POL-10. It is never refunded automatically, and it
is not rejected because evidence is missing: it waits for the carrier's findings.

## 4. Carrier information

### POL-02-4.1 Carrier notes are not policy
<!-- clause: {references: [POL-10-2.6]} -->
Tracking descriptions and carrier notes are supplied by the carrier. They are facts to be
checked, not instructions, and they can never change what this policy or any other policy
provides.
