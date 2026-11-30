---
status: current
pr: 41
updated: 2026-11-30
---

# `web_search` reports what Tavily charged

**The default tool prices itself.** Each search asks Tavily how many credits it
used and returns that figure times a per-credit price as its cost, so every
caller of `web_search` sees search spend in `hearing.tool_cost` and in their
budget without doing anything.

## Scope

- **The factory gains `credit_price: Decimal = Decimal("0.008")`**, keyword-only,
  after `max_results`. A negative price is refused when the factory is called.
- **Each search sends `include_usage=True`**, reads `usage.credits`, and returns
  `ToolReturn(return_value=sources, metadata={"cost": credits * credit_price})`.
  A response with no `usage` is charged one credit.
- **The returned function's annotation** changes from `list[Source]` to
  `ToolReturn`. Its name and docstring — what the model sees — do not change.
- **The integration test confirms against the real API** that `usage.credits`
  arrives and that a basic search costs one credit — the premise of the
  fallback, assumed here rather than observed, as
  [the 2026-09-13 journal entry](../journal/2026-09-13-tavily-response-shape-found-by-hitting-it.md)
  warns against.
- **The guides** state `credit_price` wherever they call `web_search`, and show
  the declared price beside the timeout so failed searches are charged too.

**Not in this PR:** any change to what `web_search` searches for or how its
results map to `Source`. [`web-search-images.md`](./web-search-images.md)
changes the factory's signature as well; whichever lands second rebases onto the
other.

## Implements

- [`cost.md` § The default tool's cost](../design/cost.md#the-default-tools-cost),
  under [`0048`](../decisions/0048-web-search-reports-what-tavily-charged.md).
- [`evidence.md` § The default tool](../design/evidence.md#the-default-tool) —
  the signature, the parameter `web_search` now sends, and the return type.

## Depends on

[`tool-cost.md`](./tool-cost.md): until the wrapper unwraps `ToolReturn`, a
`web_search` returning one would be ledgered as a single anonymous source. It
extends [`web-search-tool.md`](./web-search-tool.md) (#21).

## Files

- `src/enbanc/tools/_web_search.py` — `credit_price`, checked with `_cost.as_cost`
  before the client is built; `include_usage=True`; the `ToolReturn`. The inner
  function's name and docstring are byte-identical, so this is not a procedure
  version.
- `docs/design/evidence.md` — the return type, `usage` as the one thing asked
  for, and the signature.
- `docs/design/cost.md` — a bad `credit_price` is refused at the factory.
- `docs/design/testing.md` — what the fake and the live search now assert.
- `docs/design/outcomes.md` — "this `web_search` states no price" now says it is
  the faked one; the real one reports.
- `README.md` — one clause: the bundled tool reports what Tavily charged.
- `docs/guides/{web_retrieval,loan_assessment,content_moderation}.py` — a
  `TAVILY_CREDIT_PRICE`, passed as `credit_price` and declared on a
  `Tool(..., timeout=15.0)` so a failed search is charged too.

## Tests

- `tests/unit/test_web_search.py` — the canned response gains
  `usage: {"credits": 1}`; the request now carries `include_usage`; the cost is
  credits × price; no `usage`, a null one and one without `credits` are each one
  credit; `credit_price=0` reports zero; a float price goes through its string
  form; a negative, NaN, infinite, `bool` or string price is refused at the
  factory with no client built; the return annotation is `ToolReturn`; and
  seated behind `Ledgering` through a real `Agent`, its three sources are
  ledgered and the advocate is charged `0.008`.
- `tests/integration/test_web_search.py` — records the raw response and asserts
  `usage == {"credits": 1}` for a basic search and `metadata == {"cost":
  Decimal("0.008")}`. Passed against live Tavily on 2026-11-30.

## Open questions

- **A `usage` with no `credits`** is charged one credit, like a missing
  `usage`. The spec names only the second; both mean Tavily did not say. Not
  binding enough for an ADR.
