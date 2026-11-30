---
status: accepted
updated: 2026-11-30
---

# 0044. A tool call reports its cost, or the tool declares one

## Context

`enbanc` reports what its models cost, because PydanticAI prices every response
with genai-prices and `RunUsage.cost` carries the result
([`0014`](./0014-usage-is-broken-down-per-participant.md)). It reports nothing
about what its tools cost. A proceeding whose advocates search the web, call a
paid API or run OCR pays for those calls, and neither the result nor the budget
can see it.

The constraint is [`evidence.md`](../design/evidence.md#what-a-tool-is)'s
promise: **a tool is any async function**, with nothing to register, decorate or
subclass. Whatever states a tool's cost cannot become an entry fee, and a tool
that does not take part has to keep working — counted, per the owner's
direction, as free.

Two facts about tool costs pull in different directions. Some are **flat and
known to whoever wires the tool up**: a paid API at a fixed price per request,
an MCP server billed per call, a function the caller did not write and cannot
edit. Others **vary with the call and are known only to the call**: a search
that costs more at a deeper setting, OCR billed per page.

PydanticAI already has a place for each. `Tool(fn, metadata=...)` and
`toolset.with_metadata(...)` attach a mapping to a tool definition, and the
ledgering wrapper sees it as `tool.tool_def.metadata`. A tool may return
`ToolReturn(return_value=..., metadata=...)`, which reaches the wrapper
unprocessed and whose `metadata` PydanticAI keeps away from the model. Both were
confirmed against `pydantic-ai` 2.56.0 before this was written.

## Decision

**Both, with the call's report winning.** A cost is a `Decimal` in USD under the
key `"cost"`:

- **Declared on the tool** — `Tool(fn, metadata={"cost": Decimal("0.02")})`, or
  `toolset.with_metadata(cost=...)` for a toolset such as an MCP server. A price
  per call, set without touching the function.
- **Reported by the call** — `ToolReturn(return_value=..., metadata={"cost": ...})`.
  What this call spent.

A call is charged the reported cost if there is one, else the declared price,
else `Decimal("0")`. The ledgering wrapper does the charging, because every
advocate tool call already passes through it.

**`enbanc` ledgers a `ToolReturn`'s `return_value`** exactly as it ledgers a bare
return. A `ToolReturn` that sets `content` or `tools` raises `TypeError` and the
proceeding fails: each would put something in front of the advocate that the
ledger does not hold ([`0019`](./0019-the-ledger-is-part-of-the-record.md)).

**A cost is a `Decimal`, `int` or `float`, finite and not negative**; a `float`
is converted through its string form, and `bool` is refused. A malformed cost
raises at the call that carries it. `metadata` that is not a mapping, or has no
`"cost"`, is not a price.

## Consequences

- Every tool written for `0.1.x` is unchanged and costs zero. Pricing is opt-in
  and needs no `enbanc` import, so a priced tool is still an ordinary PydanticAI
  tool anywhere else.
- Tools the caller does not own can be priced, including MCP servers, through
  `with_metadata`. Costs that vary per call can be reported exactly.
- There are two paths and a precedence rule to learn. The rule is one sentence
  and the table in [`cost.md`](../design/cost.md#which-one-counts) states it.
- `enbanc` claims the metadata key `"cost"`. A tool whose metadata already uses
  that word for something else is read as priced.
- `ToolReturn` becomes a recognised return shape where it was previously
  stringified into one anonymous source. The tool-result format is unchanged —
  `return_value` goes through it as any return value does — so no procedure
  version is spent. A `ToolReturn` carrying `content`, which `0.1.x` silently
  reduced to text, now ends the proceeding.
- A malformed price is found at the first call, not at construction. Whether
  `Tribunal(...)` should check what it can see is an open question in
  [`cost.md`](../design/cost.md#open-questions).
- `enbanc` believes what a tool reports. The figure is the tool's word.

## Alternatives considered

- **Declared price only.** No change to any tool and one path, but a flat price
  cannot express a cost that depends on the call, and the default tool's own
  cost does: Tavily reports credits per request.
- **Reported cost only.** Exact, but only for tools whose code the caller can
  edit. An MCP server or a third-party function could not be priced at all.
- **A pricing callback on `Tribunal` or `Advocate`**, `price(tool, args, result)
  -> Decimal`. The most flexible, but it adds a public parameter, separates the
  price from the tool it belongs to — against
  [`0020`](./0020-tool-timeouts-ride-on-the-tool.md) — and still cannot see what
  a call spent inside itself.
- **An `enbanc` function a tool calls to charge itself**, through a context
  variable. The tool must import `enbanc`, the effect is invisible from its
  signature, and a cancelled call's charge is ambiguous.
- **Adding to `ctx.usage.cost`** from inside the tool. It needs no new
  vocabulary, but it mixes tool spend into PydanticAI's model figure; see
  [`0045`](./0045-tool-cost-is-reported-beside-usage.md).
- **Unknown means `None`, as it does for models.** Consistent, but nearly every
  tool is unpriced, so the total would be `None` for nearly every proceeding.
  The owner directed that a tool which names no price costs nothing.
