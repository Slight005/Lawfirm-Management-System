# Database design
Domain models use UUID keys, created_at, updated_at, and firm foreign keys. Money: Decimal(14,2), KES.
Reference codes: CL-, LEAD-, MT-, INV-, RCPT-, EXP- followed by year and sequence.
Built: Firm; User (role, firm, phone, avatar); ProspectiveClient (status and retained conversion link); Client (identity, KRA PIN, contact, address, optional same-firm portal user).
Client and prospective-client queries are firm-scoped through `for_user(user)`. ReferenceSequence serializes yearly reference allocation.
Planned: ConflictCheck, Matter, MatterAssignment, CourtHearing, CourtDeadline, Appointment, Task, Document, DocumentVersion (immutable),
Invoice, ManualPayment, Expense, MessageThread, Message, Notification, ResearchDocument, AiAssistantQuery, AuditLog (append-only).
