---
status: accepted
updated: 2026-11-30
---

# 0045. Tool cost is reported beside usage, not in it

## Context

[`0044`](./0044-a-tool-call-reports-or-declares-its-cost.md) gives every advocate
tool call a cost. Something has to report it, and there were four places it
could go.

`Hearing` and `ProceedingFailed` already report model spend as
`usage_by_participant` — one `RunUsage` per participant, the stored fact — and
`usage`, its computed sum ([`0014`](./0014-usage-is-broken-down-per-participant.md)).
Usage is on the result rather than the transcript because it is the tribunal's
accounting, not something a participant did
([`0002`](./0002-the-judge-is-a-role.md)).

`RunUsage.cost` already has a field named `cost`, and its `None` has a precise
meaning: the model could not be priced, which is not the same as free. Tool
cost's unknown is the opposite: a tool with no price costs zero.

## Decision

**`Hearing` and `ProceedingFailed` each gain `tool_cost_by_advocate:
dict[VerdictT, Decimal]` and a computed `tool_cost: Decimal`**, its sum — the
same pair, the same rules, as usage:

- An advocate's entry is minted at its first dispatch, at `Decimal("0")`.
  Every advocate appears on a `Hearing`; on a `ProceedingFailed` the figures are
  a floor and a missing key means *never dispatched*.
- Keyed by advocate, not participant: the judge has no tools, so a `"judge"`
  key would be a permanent zero.
- Not in the transcript, for `0002`'s reason.
- On `Hearing` the field defaults to an empty mapping, so a hearing serialized
  by `0.1.x` still validates.

**Both also gain a computed `cost: Decimal`, the total**: every
participant's model cost plus `tool_cost`. A participant whose `cost` is `None`
adds nothing, so the total is what could be priced — a floor, never `None`. It
equals `(usage.cost or Decimal(0)) + tool_cost`, and the breakdown names who is
missing.

## Consequences

- "What did the searches cost, and whose were they?" is one attribute read,
  and is answered in the same shape as the model question beside it.
- "What did this proceeding cost?" is one attribute read too, and the number is
  everything that could be priced.
- `usage.cost` keeps meaning model spend, with its `None` intact.
- `cost` can understate the true spend, and with every model unpriced and no
  priced tool it is `Decimal("0")`, which reads as free. A caller who needs to
  know the figure is complete checks `usage_by_participant` for a `cost` of
  `None` on a participant that made requests.
- There are three cost figures on a `Hearing`. They are all computed from the
  two breakdowns, so none can disagree with another.
- An empty `tool_cost_by_advocate` on a loaded `Hearing` means *not recorded*,
  not *free*. That weakens "every advocate appears" for hearings older than
  this field, and is the price of loading them.
- The transcript holds no cost, so per-call costs are not recoverable from the
  record. The breakdown stops at the advocate.

## Alternatives considered

- **Added into `RunUsage.cost`.** One figure and nothing new on `Hearing`. But
  the field is PydanticAI's and means model spend, and adding a priced search to
  an unpriced model's `None` would produce a number that looks complete and is
  not — the misreading `None` exists to prevent.
- **On each ledger row.** A `Retrieval` is one source, not one call: a call that
  returned three sources would show its price three times, and a failed call
  has no `Retrieval`. It would also put accounting in the record.
- **A per-call cost record in the transcript.** Exact and auditable, but it adds
  a record type for a fact `0002` places outside the record.
- **`tool_cost_by_participant`, keyed like usage.** Symmetric on the page, but
  the key type would admit a `"judge"` that can only ever be zero.
- **No total, left to the caller's one line.** Proposed first, and rejected
  when read from the caller's side: "what did it cost in total?" is the
  question a user asks first, and every caller writing the line would have to
  rediscover that `usage.cost` silently omits a partly-unpriced bench.
- **A total that is `None` when any participant that made a request is
  unpriced.** Proposed and built first: a number there would be the whole
  number. Reversed before merge, because money already spent should be counted
  rather than withheld, and the breakdown already names who is missing.
- **A total that is `None` only when `usage.cost` is.** Simpler to state, but it
  inherits `usage.cost`'s blind spot: one unpriced participant among priced
  ones vanishes from the sum.
