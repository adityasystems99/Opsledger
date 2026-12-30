---
document_id: POL-06
title: Customer Account Tier Rules
owner_team: Loyalty Programme
versions:
  - version: 1
    label: "2025.3"
    kind: ORIGINAL
    effective_from: 2025-07-01
    published_on: 2025-06-15
    recorded_at: 2025-06-15T10:00:00Z
    summary: Tier qualification and the return benefits attached to each tier.
---

# POL-06 Customer Account Tier Rules

Tiers reward regular customers with better return terms. A tier benefit is a stated exception to
POL-01 and is settled against other clauses by the precedence rules in POL-10 section 2.

## 1. Tiers

### POL-06-1.1 Tier qualification
<!-- clause: {params: {silver_min_spend_amount: "25000", gold_min_spend_amount: "75000", platinum_min_spend_amount: "200000"}} -->
Every account is STANDARD unless its spend over the last 12 months qualifies it for a higher
tier: SILVER from ₹25,000, GOLD from ₹75,000 and PLATINUM from ₹2,00,000. Tiers are recalculated
on the first day of each month.

### POL-06-1.2 Which tier applies
<!-- clause: {} -->
A request is assessed using the account's tier on the day the request is assessed. A tier
never changes the amount refunded except where this policy says so.

## 2. Return benefits

### POL-06-2.1 Platinum return window
<!-- clause: {tier: PLATINUM, reason: CHANGE_OF_MIND, params: {return_window_days: 60}, conflicts_with: [{clause: POL-01-2.2, resolution: PRIORITY, note: "A PLATINUM customer returning electronics: this clause gives 60 days, POL-01-2.2 gives 7. Both restrict two scope dimensions; POL-01-2.2 has the higher priority (60 against 50), so the electronics window applies."}]} -->
PLATINUM members may return items for change of mind within 60 days of delivery. This benefit
does not override category rules that carry a higher priority, such as the electronics window
in POL-01-2.2 or the perishable and hygiene rules in POL-01.

### POL-06-2.2 Gold pickup fee waiver
<!-- clause: {tier: GOLD, reason: CHANGE_OF_MIND, params: {return_pickup_fee_amount: "0"}, conflicts_with: [{clause: POL-01-4.1, resolution: SPECIFICITY, note: "POL-01-4.1 charges a 99 rupee pickup fee; GOLD members pay nothing. Equal priority; this clause is tier-scoped and therefore more specific."}]} -->
GOLD members pay a return pickup fee of ₹0 on change-of-mind returns.

### POL-06-2.3 Platinum pickup fee waiver
<!-- clause: {tier: PLATINUM, reason: CHANGE_OF_MIND, params: {return_pickup_fee_amount: "0"}, conflicts_with: [{clause: POL-01-4.1, resolution: SPECIFICITY, note: "POL-01-4.1 charges a 99 rupee pickup fee; PLATINUM members pay nothing. Equal priority; this clause is tier-scoped and therefore more specific."}]} -->
PLATINUM members pay a return pickup fee of ₹0 on change-of-mind returns.

## 3. Service

### POL-06-3.1 Review priority
<!-- clause: {tier: PLATINUM} -->
Cases from PLATINUM members are placed at HIGH priority in the human review queue. Priority
affects how soon a case is reviewed, never what the customer is owed.
