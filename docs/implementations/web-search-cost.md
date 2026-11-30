---
status: draft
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

*Filled in when this PR starts.*

## Tests

*Filled in when this PR starts.*

## Open questions

*Filled in when this PR starts.*
