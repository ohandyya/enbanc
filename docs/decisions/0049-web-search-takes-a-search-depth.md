---
status: accepted
updated: 2026-11-30
---

# 0049. `web_search` takes a search depth

## Context

`web_search` called Tavily with no `search_depth`, so every search was Tavily's
default, `"basic"`. An `"advanced"` search returns more relevant snippets for
the same `max_results`, at two credits to basic's one. A caller who wanted it
had to write their own tool, which is the wrong reason to leave the default one.

[`0048`](./0048-web-search-reports-what-tavily-charged.md) charges a response
with no `usage` as one credit, "the price of the basic search `web_search`
makes" — a premise that stops holding the moment the depth can change.

## Decision

**The factory takes `search_depth: Literal["basic", "advanced"] = "basic"`**,
keyword-only, beside `max_results`. It is the caller's and not the model's: it is
a lever on spend, and a model choosing it per call could double what a hearing
costs.

**It is always sent**, `"basic"` included, so the request names the search being
paid for rather than leaving it to Tavily's default.

**Any other value is refused when the factory is called**, with a `ValueError`,
before a client is built — the same place a bad `credit_price` is refused. The
`Literal` is not enforced at runtime, and a typo would otherwise end the first
round. Tavily's `"fast"` and `"ultra-fast"` are not offered.

**The no-`usage` fallback is charged by depth**: one credit at `"basic"`, two at
`"advanced"`. It is consulted only when Tavily did not say.

## Consequences

- `evidence.md` and `cost.md` show the wider signature, and `web_search` sends
  `search_depth` on every request.
- The live tier pins both credit counts, so a change to Tavily's price list is
  observed rather than assumed.
- No change for a caller who passes nothing: the request asks for the search it
  already got, and the default charge is the same.
- The tool's name and docstring, which the model sees, are unchanged, so this is
  not a new procedure version.

## Alternatives considered

- **Leave the fallback at one credit.** No table in `enbanc` at all, but an
  advanced search with no `usage` would be charged half its price, which
  understates the spend a budget governs — the failure the fallback exists to
  prevent.
- **A model-facing `search_depth` argument.** Lets the advocate pay for depth
  only where it helps, but hands a spend lever to the participant whose spend
  the budget bounds.
- **Send `search_depth` only when it is not `"basic"`.** Keeps the basic request
  byte-identical to `0.1.2`'s, at the cost of a request that relies on Tavily's
  default to say what it bought.
- **Accept every depth the SDK accepts.** `"fast"` and `"ultra-fast"` have their
  own prices and result shapes that nothing here has observed; they can be added
  when someone needs them.

0048 rejected "counting credits by search depth inside `enbanc`" as a way to
price every call. That still holds: the two-entry table here prices only the
fallback, and Tavily's own figure wins whenever it is given.
