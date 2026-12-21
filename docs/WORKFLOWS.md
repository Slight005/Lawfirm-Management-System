# Lifecycle
Client inquiry is recorded as a prospective client with a firm-scoped reference and status. A permitted staff member can convert it once into a client in a transaction; the original lead and conversion timestamp remain available as history. Duplicate identity, KRA PIN, phone, and email matches within a firm are warnings and do not silently block intake.

Inquiry > Registration > Conflict check > Consultation > Assessment > Engagement approval > Opening > Assignment > Documents > Court scheduling > Tasks > Progress > Invoicing > Payment recording > Resolution > Closure

Gates: Managing Partner decides flagged conflicts (CLEAR or CONFLICT_CONFIRMED) and approves engagement before OPEN.
Manual payments update the invoice (PARTIALLY_PAID or PAID) inside transaction.atomic().
