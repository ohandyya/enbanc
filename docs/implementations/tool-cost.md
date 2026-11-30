---
status: current
pr: 40
updated: 2026-11-30
---

# Tool cost, counted and reported

**Every advocate tool call is charged, and a proceeding reports what its tools
cost beside what its models cost.** A tool states its price by declaring one on
its `Tool` or toolset, or by reporting one from the call in a `ToolReturn`; a
tool that does neither costs nothing. The ledgering wrapper charges each call,
`Hearing` and `ProceedingFailed` report the figures per advocate, and a
budget's `cost_limit` counts them. Model cost needs no new work — PydanticAI
already prices it with genai-prices and `enbanc` already reports it — so this
PR's share of it is moving the usage prose into [`cost.md`](../design/cost.md).

## Scope

- **Charging, in `Ledgering.call_tool`.** Read the declared price from
  `tool.tool_def.metadata`, the reported cost from a returned `ToolReturn`'s
  `metadata`, and charge exactly one of them — or zero — per
  [`cost.md` § Which one counts](../design/cost.md#which-one-counts). The
  charge is made in a `finally`, so a `ModelRetry`, any other exception and a
  cancellation are all charged the declared price.
- **Unwrapping `ToolReturn`.** `return_value` is ledgered as a bare return is.
  `content` or `tools` raises `TypeError`.
- **Validating a cost**, per [§ What a cost must be](../design/cost.md#what-a-cost-must-be).
- **Accumulating per advocate.** One figure per advocate, minted at first
  dispatch at `Decimal("0")` beside its `RunUsage`, owned by the proceeding and
  shared by reference with the wrapper — the wrapper is rebuilt every run
  ([`execution.md`](../design/execution.md#a-wrapper-toolset-is-rebuilt-for-every-run)),
  so the accumulator cannot be a value field on it.
- **Reporting.** `Hearing.tool_cost_by_advocate` (defaulting to `{}` so a
  `0.1.x` hearing still loads), computed `tool_cost`, and the computed total
  `cost: Decimal` per [`cost.md` § The total](../design/cost.md#the-total);
  the same three on `ProceedingFailed`.
- **The budget.** `_budget_spent` checks a total whose `cost` includes tool
  spend, with the unpriceable-model warning read before it is added.
- **Two new `execution.md` findings about `pydantic-ai`**, each pinned in
  `tests/contract/`: a `Tool`'s or a toolset's `metadata` reaches a
  `WrapperToolset` as `tool.tool_def.metadata`, and a returned `ToolReturn`
  reaches it unprocessed, `metadata` included. Both were confirmed by a scratch
  probe against 2.56.0 while planning.
- **Docs.** `cost.md` becomes `current`; `api.md` § Usage shrinks to the
  signatures and links to it.

**Not in this PR:** `web_search` reporting its own cost — that is
[`web-search-cost.md`](./web-search-cost.md). Nor the open question in
`cost.md` on checking declared prices at construction; it is settled here only
if building the charge shows which answer is cheaper.

## Implements

- [`cost.md`](../design/cost.md) — every section but *The default tool's cost*,
  under [`0044`](../decisions/0044-a-tool-call-reports-or-declares-its-cost.md),
  [`0045`](../decisions/0045-tool-cost-is-reported-beside-usage.md),
  [`0046`](../decisions/0046-a-budget-counts-tool-spend.md) and
  [`0047`](../decisions/0047-a-failed-tool-call-is-charged-its-declared-price.md).
- [`api.md`](../design/api.md) — § The result and § When something goes wrong
  gain the two new fields; § Usage moves to `cost.md`.
- [`evidence.md`](../design/evidence.md) — § Adding your own tool gains how a
  tool states its cost; § How a source becomes an exhibit gains `ToolReturn`.
- [`execution.md`](../design/execution.md) — § What `call_tool` does, § Usage,
  § The budget check, and the two new findings.
- [`outcomes.md`](../design/outcomes.md) — every worked `Hearing` and
  `ProceedingFailed` gains `tool_cost_by_advocate`, and its mirror in
  `tests/unit/outcomes/` with it
  ([`0032`](../decisions/0032-a-design-doc-is-mirrored-by-tests.md)).
- [`../glossary.md`](../glossary.md) — *Budget* now covers tool spend; a
  *Tool cost* entry.

## Depends on

Nothing open. It changes work that has merged:
[`ledgering-toolset.md`](./ledgering-toolset.md) (#25),
[`proceeding-core.md`](./proceeding-core.md) (#26) and
[`round-loop.md`](./round-loop.md) (#28).

## Files

- `src/enbanc/_cost.py` — **new**, named for `cost.md`: `as_cost` (what a cost must
  be), `cost_in` (a cost read out of `metadata`, or `None`), `tool_cost_of` and
  `total_cost` (the total: what could be priced, an unpriced participant adding
  nothing). Imports nothing from `enbanc`, so both `_hearing` and `_errors` can.
- `src/enbanc/_ledgering.py` — `Ledgering.tool_costs`, the proceeding's dict;
  `call_tool` reads the declared price first, unwraps a `ToolReturn` with
  `_unwrapped`, and charges in a `finally`.
- `src/enbanc/_proceeding.py` — `_Orchestrator.tool_cost_by_advocate`, minted
  with usage in `_dispatched`, handed to every `Ledgering`, `Hearing` and
  `ProceedingFailed`; `_budget_spent` adds tool cost after the warning.
- `src/enbanc/_hearing.py` — `tool_cost_by_advocate` (defaulting to `{}`), and
  computed `tool_cost` and `cost`.
- `src/enbanc/_errors.py` — `ProceedingFailed(tool_cost_by_advocate=...)`,
  optional so an existing constructor call still works; `tool_cost` and `cost`.
- Docs: `cost.md` → `current`; `api.md`, `evidence.md`, `execution.md`,
  `outcomes.md`, `packaging.md`, `glossary.md` and `README.md` as listed in
  *Implements*.

## Tests

- `tests/unit/test_tool_cost.py` — **new**. Through a real `Agent` over
  `Ledgering(CombinedToolset(...))`: every row of *Which one counts*, each failure
  mode (timeout, `ModelRetry`, raising, cancelled, invalid arguments),
  `ToolReturn` unwrapping and its `TypeError`, every *What a cost must be* case,
  and accumulation across runs and advocates. Through a proceeding: the per-
  advocate breakdown, `cost` priced and unpriced, and a `ProceedingFailed`.
- `tests/unit/test_hearing.py` — the total's unpriced-participant rule and its zero-request
  case, the round trip, and a `0.1.x` hearing still loading.
- `tests/unit/test_errors.py` — the new fields, and the kwarg's default.
- `tests/unit/test_budget.py` — a budget counting tool spend, and the warning
  firing once with priced tools and an unpriced model.
- `tests/unit/outcomes/test_01`–`04` — the tool-cost fields `outcomes.md` now
  shows.
- `tests/contract/test_a_tools_metadata_reaches_the_wrapper.py` and
  `tests/contract/test_a_tool_return_reaches_the_wrapper_unprocessed.py` — **new**,
  the two findings.
- `test_ledgering.py` and `test_citation_validation.py` pass the new
  `tool_costs` field.

## Open questions

None. `cost.md`'s open question — whether a declared price is checked at
construction — stays open: this PR checks it at the call, which is the rule a
reported cost needs anyway, and building it did not show the fifth
`ConfigurationError` case to be cheaper.
