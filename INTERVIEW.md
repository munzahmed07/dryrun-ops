# DryRun Ops • Interview guide

**How would you explain the architecture?** The browser submits a request to FastAPI. LangGraph coordinates interpretation, a read-only MCP lookup and an impact assessment. The server persists the exact batch. A reviewer can authorize that snapshot in a separate SQL transaction. The model never receives a database write function.

**What does the LLM contribute?** It produces a structured candidate and an advisory explanation. A deterministic policy verifies the operation, duration and category. This intentionally narrows the language the system accepts. The rules path permits reproducible offline demos. A schema alone cannot prove that the model interpreted the user correctly.

**Why not hold a transaction open while waiting for approval?** Humans can take hours. The workflow saves versions and closes the connection. Approval verifies that each saved record still matches. The conditional claim prevents two reviewers applying the same preview. Separate identical previews still run into row version checks.

**What happens if a write fails halfway through?** Status, all affected records and audit updates share a transaction. A stale row aborts the entire batch. A lost response after commit can be reconciled by reading the stored status. Rollback after approval is a new compensating transaction that advances each version again.

**What is the most useful test to discuss?** test_competing_approvals starts two competing requests. One must succeed and the other must return 409. test_stale_atomic modifies a later record so earlier writes must be rolled back.

**Why a database checkpoint instead of a LangGraph interrupt?** The graph finishes after preview. A separate API endpoint owns the decision. That makes transaction boundaries explicit but requires custom draft, expiry and transition handling. No generic conversation memory is claimed.

**Scaling limit?** Directory reads return the whole demo dataset. For large tenants add server-side paging and tenant filters, short queued batches, separate identities and reconciliation for any external side effects.
