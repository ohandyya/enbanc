---
status: accepted
updated: 2026-11-30
---

# 0046. A budget's cost limit counts tool spend

## Context

A `budget` is PydanticAI's `UsageLimits`, scoped by `enbanc` to the whole
proceeding and checked at each round boundary against the sum of every
participant's `RunUsage`
([`0024`](./0024-a-budget-stops-the-proceeding-between-rounds.md)). Its
`cost_limit` therefore governs model spend, because that is all `RunUsage.cost`
holds.

[`0044`](./0044-a-tool-call-reports-or-declares-its-cost.md) and
[`0045`](./0045-tool-cost-is-reported-beside-usage.md) give tool calls a cost
and report it beside usage. The question is whether the one money limit a
caller can set sees it.

## Decision

**Yes. `cost_limit` governs model cost plus tool cost.** At each round boundary
the budget is checked against the usage total with its `cost` replaced by the
model cost — zero when `None` — plus `tool_cost`. When no tool spent anything
the total is unchanged, `None` included.

The unpriceable-model warning reads the model total before tool cost is added,
so priced tools do not hide an unpriced model.

## Consequences

- A caller who sets `$2.00` is held to two dollars of spending, not two dollars
  of tokens with the tools on top.
- A caller who prices no tools sees exactly `0.1.x`'s behaviour.
- With an unpriced model and priced tools, `cost_limit` now enforces the tool
  spend — a floor, where before it enforced nothing.
- The governor stays coarse: tool spend inside a round is not stopped, and a
  proceeding can overshoot by up to a round, as it already could.
- `cost_limit` now means something slightly different from PydanticAI's own
  reading of the same field. Inside `enbanc` the field is already re-scoped to
  the proceeding, so this widens a meaning `enbanc` already owns.

## Alternatives considered

- **Model spend only, as PydanticAI defines it.** Faithful to the type, and it
  leaves the one money limit blind to a cost the caller is paying.
- **A separate `tool_cost_limit` parameter.** Precise, but it is a new public
  parameter for a limit few callers want split, and two limits that each pass
  still let the sum exceed what the caller meant.
- **Stopping mid-round on tool spend.** A tool call cannot be refused without
  failing an advocate, and `0024` already chose whole rounds over a mid-round
  halt.
