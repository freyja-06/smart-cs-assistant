# Backend ticket implementation report

Status: NEEDS_CONTEXT / incomplete. Base commit c1d4ffa.

The manual lifecycle slice is present, but the AI confirmation and internal callback are not implemented. An experimental implementation was discarded because it did not meet the required security and concurrency guarantees. The added confirmation test is intentionally failing and documents the next step; it currently assumes the intended constructor dependencies and must be adapted to the final transactional design. Do not deploy the existing legacy confirm endpoint as it does not bind a proposal.

Required next steps:
- Transactionally insert a unique confirmation bound to an assistant message with a valid create_ticket action and owned conversation; use an immutable canonical payload and handle unique-violation races.
- Dispatch confirmation ID to AI with TICKET_DISPATCH_SECRET outside the DB transaction. Do not directly create a ticket from confirm.
- Implement a separate internal controller at /internal/tickets/execute with constant-time callback secret validation, strict DTO validation, no JWT customer access, and transactional row locking for confirmation/ticket creation.
- Add migration for confirmation table, foreign-key retention and chat internal logs. Store internal logs server-side only.
- Update relay to assign assistant message UUID before emitting suggestion and persist it before done; validate actions and logs; no logs on SSE/history.
- Update legacy confirm tests and add integration tests for concurrent callbacks/retries and conversation deletion.

No production DB was used. Targeted confirmation tests were green only against discarded prototype, not against committed code. Full verification pending.
