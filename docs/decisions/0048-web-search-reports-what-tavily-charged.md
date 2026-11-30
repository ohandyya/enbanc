---
status: accepted
updated: 2026-11-30
---

# 0048. `web_search` reports what Tavily charged

## Context

`web_search` is the one tool `enbanc` ships, and it is meant to be an example of
the mechanism rather than an exception to it
([`evidence.md`](../design/evidence.md#the-default-tool)). Once
[`0044`](./0044-a-tool-call-reports-or-declares-its-cost.md) lets a tool state
its cost, the default tool either does so or teaches that tools don't.

Tavily bills in credits. A basic search costs one, deeper searches cost more,
and the dollar price of a credit depends on the caller's plan. The SDK's
`search()` accepts `include_usage=True`, which adds a top-level `usage` object
saying how many credits the request used; it does not change the results.

## Decision

**`web_search` reports its cost per call, from Tavily's own figure.** The factory
becomes `web_search(api_key, *, max_results=5, credit_price=Decimal("0.008"))`.
Each search sends `include_usage=True` and returns
`ToolReturn(return_value=sources, metadata={"cost": credits * credit_price})`.
A response with no `usage` is charged one credit, the price of the basic search
`web_search` makes.

**`Decimal("0.008")` is the default** — the price per credit this decision
assumes, and not a figure `enbanc` checks against Tavily. A caller on another
plan passes their own; `credit_price=Decimal(0)` reports nothing.

## Consequences

- Every caller of `web_search` gets tool cost in `hearing.tool_cost`, and in
  `cost_limit` ([`0046`](./0046-a-budget-counts-tool-spend.md)), without doing
  anything. A budget that held under `0.1.x` can now be reached sooner.
- The figure is right for the default plan and wrong by the plan's ratio for
  anyone else until they pass `credit_price`.
- The returned function's type changes from `list[Source]` to `ToolReturn`.
  Inside a proceeding nothing differs; a caller who called it directly reads
  `.return_value`.
- `web_search` now sends one parameter beyond `query` and `max_results`.
  `evidence.md`'s statement that it sends nothing else is amended.
- A failed search reports nothing and is charged nothing unless a price is
  declared on its `Tool` as well
  ([`0047`](./0047-a-failed-tool-call-is-charged-its-declared-price.md)).

## Alternatives considered

- **A declared price on the tool, no report.** No change to the return type,
  but it charges the basic price for every call, so any change to the search
  depth would silently misstate the spend.
- **No default price, off unless the caller passes one.** Nothing changes for
  `0.1.x` callers, but the default tool would show that cost tracking is
  something you switch on, and the common caller would never see it.
- **Counting credits by search depth inside `enbanc`.** No extra parameter
  sent, but it duplicates Tavily's price list in the library and goes stale
  when Tavily changes it.
