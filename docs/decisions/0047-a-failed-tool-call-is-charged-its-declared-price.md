---
status: accepted
updated: 2026-11-30
---

# 0047. A failed tool call is charged its declared price

## Context

[`0044`](./0044-a-tool-call-reports-or-declares-its-cost.md) charges a call its
reported cost, else its declared price. A call that fails returns nothing, so it
can report nothing, and the question is whether it is charged at all.

Calls fail in three ways once they reach the tool. A `ModelRetry` — a timeout,
or a tool correcting the model on purpose — is recorded on `Transcript.failures`
and the advocate carries on ([`0022`](./0022-tool-failures-are-recorded.md)).
Any other exception ends the proceeding. And a call can be cancelled where it
stands, when a sibling's failure cancels the round
([`0012`](./0012-a-failure-cancels-the-round.md)).

A call that timed out on the client may still have been served, and billed, by
the system behind it. A call whose arguments fail validation never reaches the
tool: PydanticAI rejects it before the tool is invoked.

## Decision

**Every call that reached the tool is charged its declared price, however it
ended** — `ModelRetry`, any other exception, or cancellation — and zero if
nothing was declared. A reported cost cannot exist for a call that did not
return, so the declared price is the only figure available. A call that never
reached the tool is not charged.

## Consequences

- A budget errs toward overcounting, which is the safe direction for a limit.
  A flaky tool that fails often is visibly expensive rather than free.
- A call cancelled mid-flight is charged in full though it may have cost
  nothing. Accepted: whether the far side billed it is unknowable here.
- A tool that only reports — the default `web_search` among them — charges
  nothing for a failed call unless a price is also declared on it. Declaring
  one beside the report is how a caller gets failed calls charged.
- The charge has to be made on every exit from the call, so it is recorded in
  a `finally`, not after the return.
- On a `ProceedingFailed` the failing call's charge is already in the figures.

## Alternatives considered

- **Failed calls are free.** Simplest, and it understates the spend in exactly
  the case — a provider that is timing out — where calls are being made and
  possibly billed most.
- **Charge `ModelRetry` failures but not cancellations.** Finer, but whether a
  cancelled request was billed is no more knowable than whether a timed-out
  one was, and two rules for one unknown is one too many.
- **Charge failures a separate declared price.** More metadata for a
  distinction few tools would draw.
