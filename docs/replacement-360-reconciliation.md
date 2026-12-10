# Replacement 360 reconciliation

HR opens Performance, selects the existing cycle in Replacement 360 review, and uses Reconcile replacement 360 results below the collection progress.

1. Wait until the replacement collection deadline (including correction extensions) has passed. Complete the manager assessment and self-value comparison first.
2. Select the employee and prepare revised results. This freezes that employee's effective replacement responses, requires at least three, and shows previous versus proposed scores. It does not publish scores or notify anyone. Original and superseded responses are excluded from the calculation but retained.
3. Review the preview, enter a reconciliation note and confirm approval. A pending written dispute must be resolved first. Another HR approver must handle an HR employee's own review.
4. For an unreleased assessment, approval returns it to HR Reviewed for the existing meeting and release process. Existing meeting date restrictions remain in force; this feature does not silently extend the cycle.
5. For previously released results, approval publishes a new result version and sends a fresh acknowledgement request with two scheduled working dates to respond. Existing completed meeting evidence is required. Previous acknowledgement, dispute, compensation handoff, follow-ups and every original review field remain in the archived result version. Existing follow-ups are retained; new policy follow-ups use revision-specific identifiers. No payment records are changed.

The result preview is immutable. A source-assessment change requires a fresh preview against the same frozen responses. Approvals use a database transaction with source-version checks, a full prior-review archive and retry-safe identifiers. Failed transactions leave current results unchanged. Previous result versions are available read-only through the review; normal authorization and score confidentiality apply.

No startup migration activates, reconciles or publishes a live cycle. Deployment alone sends no replacement notices. Original task, response, assessment and draft records are not deleted or backfilled.
