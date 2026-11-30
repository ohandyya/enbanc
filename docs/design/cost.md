---
status: draft
updated: 2026-11-30
---

# Cost

What a proceeding spent, and on what. A proceeding spends money in two places:
the **models** its participants call, and the **tools** its advocates call. This
document owns both — how each is priced, where the figures are reported, and how
a budget governs them together. The types are specified in [`api.md`](./api.md);
the tools themselves are in [`evidence.md`](./evidence.md); terms are defined in
[`../glossary.md`](../glossary.md).

> **Draft.** The model half describes the system as it is: until
> [`../implementations/tool-cost.md`](../implementations/tool-cost.md) merges,
> [`api.md` § Usage](./api.md#usage) is its current home and this document
> repeats it. The tool half is planned and not built. That PR moves the usage
> prose here, leaves `api.md` the signatures, and makes this document
> `current`.

## Why this document exists

A caller choosing between a strong judge and cheap advocates, or between two
search providers, is making a cost decision, and needs the number to make it.
`enbanc` has always reported what its models cost, because PydanticAI prices
every response. It has reported nothing about its tools, and for a proceeding
whose advocates search the web or run OCR on every call, the tools can be a
real share of the bill — one the caller paid and the record cannot show.

**The constraint that shapes everything below is that a tool is anything.**
[`evidence.md`](./evidence.md#what-a-tool-is) promises that a plain async
function is a tool, with nothing to register, decorate or subclass, and that
promise is not reopened here. So tool cost is **opt-in and costs nothing to
ignore**: a tool that says nothing about its price is counted as free, and every
tool written for `0.1.x` keeps working unchanged.

## Two kinds of spend

| | Models | Tools |
|---|---|---|
| Who prices it | PydanticAI, through [genai-prices](https://github.com/pydantic/genai-prices) | The tool, or whoever wires it up |
| Unit | USD, `Decimal` | USD, `Decimal` |
| Unknown means | `None` — unpriceable, not free | `0` — a tool that names no price is free |
| Reported as | `hearing.usage.cost`, `hearing.usage_by_participant` | `hearing.tool_cost`, `hearing.tool_cost_by_advocate` |
| Who incurs it | the judge and every advocate | advocates only — the judge has no tools |
| Governed by | `budget.cost_limit` | `budget.cost_limit`, the same one |

**Each is reported on its own, and `hearing.cost` is their total.** The two
differ in what "unknown" means, so the total has to say what an unpriced model
does to it — see [The total](#the-total).

## Reading the cost

Three questions, three attributes. All three are on a `Hearing`, and on a
`ProceedingFailed` with the same meaning, as a floor.

### What did the models cost?

```python
hearing.usage.cost                              # Decimal('0.1832') — judge plus advocates
hearing.usage_by_participant["judge"].cost      # Decimal('0.0911') — one participant's share
hearing.usage.input_tokens                      # 61402 — and the other token counts
```

`hearing.usage` is PydanticAI's `RunUsage`, summed over every participant: the
tokens, the requests, and `cost` in USD. **`cost` is `None` when no model could
be priced**, and a total that silently omits an unpriced participant when only
some could — the breakdown is where that shows. See
[What models cost](#what-models-cost).

### What did the tools cost?

```python
hearing.tool_cost                               # Decimal('0.064') — every advocate's tool calls
hearing.tool_cost_by_advocate[LoanDecision.DENY]   # Decimal('0.04') — one advocate's share
```

**`tool_cost` is a `Decimal`, never `None`**: a tool that states no price counts
as zero. See [What tools cost](#what-tools-cost) and
[Where tool cost is reported](#where-tool-cost-is-reported).

### What did the proceeding cost in total?

```python
hearing.cost                                    # Decimal('0.2472') — models plus tools, or None
```

**`hearing.cost` is everything the proceeding spent**: every participant's model
cost plus every advocate's tool cost. **It is `None` when any participant's
model could not be priced**, because then the true total is not known. See
[The total](#the-total).

## What models cost

`hearing.usage` is `pydantic_ai.usage.RunUsage`, summed across the judge and
every advocate. `enbanc` defines no usage type of its own, for the same reason
it does not parse model strings: PydanticAI already has one that works.

```python
hearing.usage.requests            # LLM API calls
hearing.usage.tool_calls          # successful advocate tool calls
hearing.usage.input_tokens
hearing.usage.output_tokens
hearing.usage.cache_read_tokens
hearing.usage.cost                # Decimal | None, USD, best-effort
hearing.usage.details             # provider extras
```

**`enbanc` prices nothing itself.** PydanticAI prices every model response with
genai-prices and accumulates the result into `RunUsage.cost`; `enbanc` passes
one `RunUsage` per participant into every run that participant makes
([`execution.md`](./execution.md#usage-accumulates-into-an-object-the-caller-owns))
and reports what came back.

Two of these fields are easy to read wrong:

- **Token buckets are inclusive, not disjoint.** `input_tokens` already contains
  `cache_read_tokens`, `cache_write_tokens`, and `input_audio_tokens`. Adding
  them together double-counts.
- **`cost is None` means unpriceable, not free.** PydanticAI keeps "the provider
  could not be priced" distinguishable from a genuine zero, and a proceeding
  that reports `None` has not established that it was cheap.

**Prices are a snapshot taken when PydanticAI was installed.** genai-prices
ships its price table inside the package, so a model released after the install
comes back `cost=None` until the table is refreshed. PydanticAI's
`pydantic_ai.prices.update_in_background()` fetches a current one. **`enbanc`
never calls it**: it reaches the network, which
[`packaging.md`](./packaging.md#what-import-enbanc-may-do) forbids at import,
and which a proceeding should not do on a host the caller has not named — the
only third parties a proceeding contacts are the provider and the tools the
caller passed. A caller who wants current prices calls it once at startup.

`RunUsage` is a stdlib dataclass rather than a `BaseModel`, but it ships
`__get_pydantic_core_schema__`, so it embeds in `Hearing` and serializes with
the rest of it.

### Per participant

`hearing.usage_by_participant` is the same spend, split by who incurred it: one
entry per advocate, one for the judge under the key `"judge"`.

```python
hearing.usage_by_participant
# {<LoanDecision.APPROVE: 'approve'>: RunUsage(requests=3, input_tokens=14820, ...),
#  <LoanDecision.DENY: 'deny'>:       RunUsage(requests=4, input_tokens=18960, ...),
#  <LoanDecision.REFER: 'refer ...'>: RunUsage(requests=2, input_tokens=7310, ...),
#  'judge':                           RunUsage(requests=2, input_tokens=20312, ...)}

hearing.usage_by_participant["judge"].cost      # what adjudication cost alone
```

**It exists because the model is per agent.** `Judge` and `Advocate` each take a
`model` overriding the tribunal's, and nothing about the aggregate says whether
a strong judge over cheap advocates paid off. The split is the only place that
fact can be read, and it is one the transcript does not carry.

**The breakdown is the stored fact; `usage` is its sum**, computed rather than
accumulated beside it, so there is no second place for the two to disagree.
**Every participant appears on a `Hearing`**, and no key is a zero placeholder.
**Each value is that participant's whole proceeding, not one round.** **An
unpriced participant is visible here and invisible in the total**: adding
`RunUsage`s treats a `None` cost as zero, so the total looks complete while the
breakdown names the participant with `cost=None`. **`"judge"` is reserved**, and
`Tribunal(...)` raises `ConfigurationError` for a verdict whose value is
`"judge"`. See [`0014`](../decisions/0014-usage-is-broken-down-per-participant.md)
and [`0028`](../decisions/0028-usage-accumulates-per-participant.md).

## What tools cost

**A tool's cost is a `Decimal` in USD, and there are two ways to state it**: the
tool declares a price per call, or each call reports what it cost. Both use
PydanticAI's own vocabulary — a `metadata` mapping with the key `"cost"` — so
neither needs an `enbanc` import, and a tool written this way is still an
ordinary PydanticAI tool anywhere else. See
[`0044`](../decisions/0044-a-tool-call-reports-or-declares-its-cost.md).

### A tool that says nothing costs nothing

```python
Advocate(tools=[dti_for])        # no price anywhere: every call costs Decimal("0")
```

This is the default, and it is what every tool written for `0.1.x` gets. It is
also the one place tool cost and model cost deliberately part ways: an unpriced
model is `None`, an unpriced tool is zero. A function the caller wrote and
declined to price is overwhelmingly a local computation or a system the caller
already pays for by the month, and treating every such call as *unknown* would
make `tool_cost` unknown for nearly every proceeding — a figure nobody could use.

### Declaring a price on the tool

```python
from decimal import Decimal
from pydantic_ai import Tool

Advocate(
    tools=[
        Tool(find_filings, metadata={"cost": Decimal("0.02")}),    # per call
        Tool(web_search(api_key=...), timeout=15.0,
             metadata={"cost": Decimal("0.008")}),                 # see below
    ],
    toolsets=[MCPServerStdio(...).with_metadata(cost=Decimal("0.01"))],
)
```

**The price rides on the tool**, the same object a timeout and a retry budget
already ride on ([`0020`](../decisions/0020-tool-timeouts-ride-on-the-tool.md)):
the number belongs to the system behind the tool, not to the tribunal or the
advocate. `Tool(fn, metadata=...)` prices one function;
`toolset.with_metadata(cost=...)` prices every tool in a toolset, which is how
an MCP server — never a `Tool` — gets a price.

**It is for tools you wire up but did not write**: the price is set without
touching the function. What it cannot express is a cost that varies with the
call — a search that costs more at a deeper setting, OCR charged per page.

### Reporting a cost from the call

```python
from pydantic_ai import ToolReturn

async def find_filings(applicant: str) -> ToolReturn:
    """Fetch and OCR an applicant's filings."""
    sources, pages = await _fetch_and_ocr(applicant)
    return ToolReturn(return_value=sources, metadata={"cost": pages * PER_PAGE})
```

**The call knows what it spent, so the call says so.** A tool returns
PydanticAI's `ToolReturn`, with what it found as `return_value` and its cost
under `metadata["cost"]`. PydanticAI keeps `metadata` out of the model's
context, so a cost never reaches the advocate.

**`enbanc` ledgers `return_value` exactly as it ledgers a bare return** — a
`Source`, a list of them, or anything else, which becomes one anonymous source
([`evidence.md`](./evidence.md#how-a-source-becomes-an-exhibit)). A tool that
returns `ToolReturn` gives up nothing that returning the value directly would
have given it.

**A `ToolReturn` that sets `content` or `tools` ends the proceeding.** `content`
is extra material PydanticAI shows the model beside the tool result, and `tools`
reveals deferred tools to it. Either would put something in front of the
advocate that the ledger does not hold, and the ledger is the record of what the
advocate's tools gave it ([`0019`](../decisions/0019-the-ledger-is-part-of-the-record.md)).
Dropping them silently would change what a tool does without a word, so the
call raises `TypeError` instead, which surfaces as `ProceedingFailed` like any
other raising tool.

### Which one counts

Every call that reaches a tool is charged **exactly once**, by the first row
that applies:

| The call | It is charged |
|---|---|
| returned a `ToolReturn` whose `metadata` has `"cost"` | the reported cost |
| returned anything else, or a `ToolReturn` with no `"cost"` | the tool's declared price |
| raised — a timeout, a deliberate `ModelRetry`, any other exception | the tool's declared price |
| was cancelled where it stood | the tool's declared price |
| — and no price was declared | `Decimal("0")` |

**The call's own report wins** because it is the more specific fact: a declared
price is an estimate made once, a report is what this call spent. A tool can
carry both, and should when it can fail — the declared price is what its failed
calls are charged.

**A failed call is charged.** A search that timed out on the client may well
have been served, and billed, on the other side, and a budget that undercounts
is the failure that hurts. So the declared price applies to every call that
reached the tool, however it ended: a `ModelRetry` that the advocate adapts
around, an exception that ends the proceeding, a call cancelled because a
sibling failed. A call that reported nothing — because it never returned — can
only be charged what was declared. See
[`0047`](../decisions/0047-a-failed-tool-call-is-charged-its-declared-price.md).

**A call that never reached the tool is not charged.** PydanticAI validates a
call's arguments before the tool is invoked; a call whose arguments fail
validation becomes a retry prompt without the tool running, and nothing was
spent.

### What a cost must be

A cost — declared or reported — is a `Decimal`, an `int`, or a `float`, finite
and not negative. A `float` is converted through its string form, so
`0.008` becomes `Decimal("0.008")`, not the binary approximation. A `bool` is
not a cost, though Python counts it as an `int`.

**A malformed cost raises `TypeError` or `ValueError` at the call that carries
it, and the proceeding fails.** Counting it as zero would understate the spend
a budget governs, silently; that is worse than a loud failure on the first call.

**`metadata` that is not a mapping, or a mapping with no `"cost"` key, is not a
price** — it is someone else's metadata, and `enbanc` reads only its own key.
The cost of claiming a common word: a tool whose metadata already uses `"cost"`
for something else will be read as priced.

### Where it is counted

**In the ledgering wrapper**, the one method every advocate tool call passes
through ([`execution.md`](./execution.md#piece-2--the-ledgering-toolset)) — so a
plain function, a `Tool`, and a toolset are charged by the same code. The
declared price is read from the tool definition the wrapper is handed, the
reported cost from the value the tool returned. Nothing about pricing reaches
the model: the tool result the advocate reads is unchanged.

**It is not a prompting change.** The tool-result format, the turn templates and
`Transcript.render()` are untouched, so no procedure version is spent
([`prompting.md`](./prompting.md#procedure-versions)).

## Where tool cost is reported

```python
hearing.tool_cost_by_advocate
# {<LoanDecision.APPROVE: 'approve'>: Decimal('0.024'),
#  <LoanDecision.DENY: 'deny'>:       Decimal('0.04'),
#  <LoanDecision.REFER: 'refer ...'>: Decimal('0')}

hearing.tool_cost                     # Decimal('0.064'), computed: the sum of the breakdown
```

**On the result, beside usage — not in the transcript.** Usage is on `Hearing`
rather than in the record because it is the tribunal's accounting of who spent
what, not something a participant did
([`0002`](../decisions/0002-the-judge-is-a-role.md)); a tool's price is the same
kind of fact. `ProceedingFailed` carries the same pair, as it carries usage,
and the same [total](#the-total).
See [`0045`](../decisions/0045-tool-cost-is-reported-beside-usage.md).

**Keyed by advocate, not by participant.** The judge has no tools and never
will ([`tribunal.md`](./tribunal.md#constraints-that-define-the-design)), so a
`"judge"` key would be a permanent zero. The type is `dict[VerdictT, Decimal]`.

**It follows usage's rules exactly.** An advocate's entry is minted when it is
first dispatched, at `Decimal("0")`, so *has a key* and *was dispatched* are one
event. Every advocate appears on a `Hearing`, because round 1 fans out to all of
them. On a `ProceedingFailed` the figures are a floor and a key can be missing,
with the same meaning as a missing usage key: never dispatched. The breakdown is
the stored fact and `tool_cost` is its sum.

**Not folded into `usage.cost`.** That field is PydanticAI's, it means model
spend, and its `None` means *unpriceable*. Adding tool spend into it would make
an unpriced model plus a priced search report a figure that looks complete and
is not — the exact misreading the `None` exists to prevent.

**Not on ledger rows.** A `Retrieval` is one source, not one call, so a call that
returned three sources would show its price three times, and a failed call has
no `Retrieval` at all.

**A `Hearing` serialized before tool cost existed still loads.** The field
defaults to an empty mapping, so a `0.1.x` hearing validates, and reads as
having no tool spend recorded — not as having every advocate at zero.

## The total

```python
hearing.cost        # Decimal | None, USD — every model plus every tool
```

**`hearing.cost` is the answer to "what did this proceeding cost?"** It is the
model cost of every participant plus `tool_cost`, computed from the two
breakdowns rather than stored, so it cannot disagree with them.
`ProceedingFailed.cost` is the same, over what was spent before the failure.

**It is `None` if any participant's model was unpriced** — any entry in
`usage_by_participant` whose `cost` is `None` after it made at least one
request. This is stricter than `usage.cost`, which is `None` only when *no*
participant could be priced and otherwise sums the ones that could. A total
that silently leaves out one participant's model spend is the misreading this
document exists to prevent, so the total refuses to be a number when it cannot
be the whole number.

**A participant that made no request spent nothing**, so it is not unpriced: an
advocate cancelled before its first request, on a `ProceedingFailed`, holds a
`RunUsage` of zeroes with `cost=None`, and counts as zero here.

**When it is `None`, the floor is one line**, and the breakdown says who is
missing:

```python
if hearing.cost is None:
    floor = (hearing.usage.cost or Decimal(0)) + hearing.tool_cost
    unpriced = [p for p, u in hearing.usage_by_participant.items()
                if u.cost is None and u.requests]
```

**`usage.cost` and `tool_cost` stay**, because "what did the models cost?" and
"what did the tools cost?" are questions of their own — a caller deciding
between two search providers wants the second alone. See
[`0045`](../decisions/0045-tool-cost-is-reported-beside-usage.md).

## A budget counts both

```python
Tribunal(..., budget=UsageLimits(cost_limit=Decimal("2.00"), request_limit=None))
```

**`cost_limit` governs everything the proceeding spent**: the model cost plus
the tool cost. A caller who sets $2.00 means two dollars, not two dollars of
tokens with the searches on top. See
[`0046`](../decisions/0046-a-budget-counts-tool-spend.md).

**The check is the one [`execution.md`](./execution.md#the-budget-check) already
runs at each round boundary**, against a total whose `cost` has the tool cost
added: the model cost, counted as zero when it is `None`, plus `tool_cost`. That
is the floor, not [`hearing.cost`](#the-total): a limit has to enforce what it
can see, and refusing to enforce because one model is unpriced would let the
priced spend run unchecked. When
there is no tool spend the total is what it was, `None` included. Nothing else
about the budget moves — it still stops the proceeding between rounds, never
inside one, and a proceeding can still overshoot by up to a round
([`0024`](../decisions/0024-a-budget-stops-the-proceeding-between-rounds.md)).

**The unpriceable-model warning is about the model alone.** It is raised from
the model total before tool cost is added, so priced tools do not hide an
unpriced model. With an unpriced model and priced tools, `cost_limit` enforces
the tool spend alone — a floor, which is more than it enforced before.

**A caller who prices no tools sees no change**: every tool costs zero and the
check is the one `0.1.x` runs.

## The default tool's cost

`web_search` reports what each search cost, from Tavily's own account of it:

```python
web_search(api_key, *, max_results=5, credit_price=Decimal("0.008"))
```

**Tavily bills in credits, and says how many a request used.** `web_search`
asks for that by sending `include_usage=True`, reads `usage.credits` off the
response, and returns
`ToolReturn(return_value=sources, metadata={"cost": credits * credit_price})`.
The flag adds a top-level `usage` key and changes nothing about the results.
**A response with no `usage` is charged one credit**, the price of the basic
search `web_search` makes.

**`credit_price` is the caller's**, because what a credit costs depends on the
Tavily plan, and `enbanc` cannot know it. `Decimal("0.008")` is an assumed
price per credit, not one `enbanc` checks; `credit_price=Decimal(0)` reports
nothing.

**A failed search is charged only if a price is declared.** A `web_search` that
times out returned nothing, so it reported nothing. Declare the price on the
same `Tool` that carries the timeout to have failed searches charged too:

```python
Tool(web_search(api_key=...), timeout=15.0, metadata={"cost": Decimal("0.008")})
```

A successful search still reports its own figure, which wins.

**The returned function's type changes**, from `list[Source]` to `ToolReturn`.
Inside a proceeding nothing differs — the same sources are ledgered under the
same ids. A caller who invoked `web_search` directly reads `.return_value`. See
[`0048`](../decisions/0048-web-search-reports-what-tavily-charged.md).

## What this does not do

- **No per-round breakdown.** Each figure is the participant's whole
  proceeding. Watching cost grow round by round is a cost-*control* question.
- **No per-call cost on the record.** The transcript says what each call
  returned, not what it cost; the breakdown stops at the advocate.
- **No currency but USD**, matching `RunUsage.cost`. A tool billed in another
  currency converts before it reports.
- **No check of a tool's report.** A tool that reports less than it spent is
  believed. The figure is the tool's word, as an exhibit's reference is.

## Open questions

Unresolved, and owned by this document. Settling one is three moves in a single
commit: the answer goes into the prose above, an ADR in
[`../decisions/`](../decisions/) records why, and then the bullet leaves this
list. A question that is only *sharpened* stays, rewritten in place. See rule 7
in [`../../CLAUDE.md`](../../CLAUDE.md).

- **Is a declared price checked at construction?** A malformed price on a
  `Tool` in `tools=`, or on a toolset built with `with_metadata`, is visible
  before anything runs, and `Tribunal(...)` turns other configurations that look
  ordinary into loud errors
  ([`execution.md`](./execution.md#configurationerror-has-four-cases)). As
  written, it is found at the first call, and a reported cost can only ever be
  found there. Open: a fifth `ConfigurationError` case for what is visible, or
  one rule — checked at the call — for both.
