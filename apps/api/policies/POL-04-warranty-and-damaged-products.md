---
document_id: POL-04
title: Warranty and Damaged Product Claims
owner_team: Quality Assurance
versions:
  - version: 1
    label: "2025.1"
    kind: ORIGINAL
    effective_from: 2025-04-01
    published_on: 2025-03-18
    recorded_at: 2025-03-18T09:00:00Z
    summary: Damage-on-arrival claims, evidence requirements, manufacturing defects and warranty.
---

# POL-04 Warranty and Damaged Product Claims

This policy covers items that arrive damaged and items that turn out to be defective. A claim
is decided on evidence; when evidence is missing or unclear, the claim waits or goes to a
person, and it is never rejected for that reason alone.

## 1. Damaged on arrival

### POL-04-1.1 Reporting transit damage
<!-- clause: {reason: DAMAGED, params: {report_within_hours: 48}} -->
Damage caused in transit must be reported within 48 hours of delivery, with at least one
photograph of the damaged item and one of the outer packaging.

### POL-04-1.2 Refund for supported damage
<!-- clause: {reason: DAMAGED, priority: 70, params: {return_waiver_threshold_amount: "500"}, conflicts_with: [{clause: POL-01-2.3, resolution: UNRESOLVED, note: "A damaged perishable item is covered by this clause (full refund whatever the category) and by POL-01-2.3 (perishables never refundable). Equal priority and equal specificity, so no automated decision is possible and the case must be escalated."}]} -->
A damage claim supported by evidence is refunded in full for the damaged units: their price,
tax and share of any order discount, whatever the product category. The customer does not have
to return a damaged unit whose price is below ₹500.

### POL-04-1.3 Insufficient evidence
<!-- clause: {reason: DAMAGED, params: {evidence_deadline_days: 7}, references: [POL-10-3.1]} -->
If the evidence is missing, unclear, or shows fewer damaged units than claimed, the claim is
marked as needing evidence and the customer is asked for it. Only units supported by evidence
are refunded; the rest are held. If no adequate evidence arrives within 7 days, the claim goes
to human review. A claim is never rejected only because evidence is incomplete.

## 2. Defects and warranty

### POL-04-2.1 Defects reported soon after delivery
<!-- clause: {reason: DEFECTIVE, params: {doa_window_days: 10}} -->
An item that is defective and reported within 10 days of delivery is replaced or refunded in
full, at the customer's choice, after the defect is confirmed.

### POL-04-2.2 Manufacturer warranty
<!-- clause: {reason: DEFECTIVE, params: {warranty_months: 12}} -->
Electronics and appliances carry a 12 months warranty from delivery. A defect reported after
the period in section 2.1 is repaired first; it is replaced, or refunded at a value agreed by a
reviewer, only when repair is not possible.

## 3. Use of automated image analysis

### POL-04-3.1 Image analysis is advisory only
<!-- clause: {references: [POL-10-3.4]} -->
Automated image checks may help a reviewer, for example by spotting a photo reused from another
claim. They never approve or reject a claim. When an automated check disagrees with the
customer's account, the claim goes to a human reviewer; a mismatch is not evidence of fraud.
