---
document_id: POL-05
title: Regional Exceptions
owner_team: Logistics
versions:
  - version: 1
    label: "2025.1"
    kind: ORIGINAL
    effective_from: 2025-06-01
    published_on: 2025-05-22
    recorded_at: 2025-05-22T10:00:00Z
    summary: Region classes and the exceptions that apply to remote delivery regions.
---

# POL-05 Regional Exceptions

Some delivery regions are slower and costlier to serve. This policy adjusts the general rules
for them. A clause here is region-specific, so under POL-10 section 2.4 it takes precedence over
a general clause of equal priority.

## 1. Region classes

### POL-05-1.1 Region classes
<!-- clause: {} -->
Every delivery address belongs to one region class. IN-METRO covers the metropolitan areas of
Delhi NCR, Mumbai, Bengaluru, Chennai, Kolkata and Hyderabad. IN-REMOTE covers the north-eastern
states, Jammu and Kashmir, Ladakh, the Andaman and Nicobar Islands and Lakshadweep. All other
addresses are IN-STANDARD.

## 2. Remote regions

### POL-05-2.1 Delivery promise and lateness in remote regions
<!-- clause: {region: IN-REMOTE, reason: DELAYED_DELIVERY, params: {remote_sla_business_days: 10, late_threshold_days: 5}, conflicts_with: [{clause: POL-02-2.1, resolution: SPECIFICITY, note: "POL-02-2.1 pays late compensation after 2 days; this clause sets 5 days for IN-REMOTE. Equal priority; this clause is region-scoped and therefore more specific."}]} -->
For IN-REMOTE addresses the promised delivery date may be up to 10 business days after
dispatch, and late-delivery compensation under POL-02 is owed only when delivery is more than 5
calendar days after the promised date.

### POL-05-2.2 Longer return window in remote regions
<!-- clause: {region: IN-REMOTE, reason: CHANGE_OF_MIND, params: {return_window_extension_days: 7}, references: [POL-01-2.1]} -->
For IN-REMOTE deliveries, 7 days are added to whichever change-of-mind return window applies
under POL-01 or POL-06, because reverse pickups are scheduled less often.

### POL-05-2.3 Self-shipped returns
<!-- clause: {region: IN-REMOTE, params: {self_ship_reimbursement_cap_amount: "150"}} -->
Where reverse pickup is not available, the customer may send the return by post. The return
postage is reimbursed with the refund, up to ₹150, against a postal receipt.
