---
status: current
updated: 2026-11-30
---

# Evidence

How an advocate gathers evidence, and how what it gathers becomes an exhibit a
reviewer can check. The proceeding around this is in
[`tribunal.md`](./tribunal.md); the types are specified in
[`api.md`](./api.md); terms are defined in
[`../glossary.md`](../glossary.md).

## Why this document exists

[`tribunal.md`](./tribunal.md#the-premise) sells `enbanc` on **defensibility**:
the answer alone is not the deliverable; you need the reasoning and the evidence
that produced it, in a form a reviewer can audit. A ruling is supposed to be
readable as *"deny, because the applicant's income is unverified, per this
document"* — and the last clause is the one that lets a reviewer disagree.

An exhibit that says only which tool produced it does not support that clause.
`Exhibit(tool="web_search", content="revenue fell 14%")` names no document; a
reviewer who wants to check it has nowhere to go. So an exhibit carries a
**reference**: a string that locates the underlying evidence.

Everything below follows from that one requirement, plus the constraint that the
reference must be trustworthy — see
[How a source becomes an exhibit](#how-a-source-becomes-an-exhibit).

There is a second question a reviewer asks, and it is not answered by any
exhibit: *what did the advocate see and choose not to show me?* The record
answers that too, because what an advocate's tools returned is recorded whole —
see [The ledger is part of the record](#the-ledger-is-part-of-the-record).

## What a tool is

**A plain async function.** There is nothing to register, decorate, subclass, or
declare. You write a function and pass it to an advocate.

```python
Advocate(tools=[find_filings, dti_for])
```

`enbanc` defines no tool base class and no tool decorator. This is the promise
[`../glossary.md`](../glossary.md#where-the-metaphor-stops) already makes —
*you pass PydanticAI tools* — and it is kept literally: `tools` and `toolsets`
are handed to `pydantic_ai.Agent` as they are.

**The input schema is the function's signature**, derived by PydanticAI from the
annotations and the docstring. `enbanc` holds no assumption about a tool's
parameters, does not require any particular one, and adds none — the same
opaqueness [`0007`](../decisions/0007-a-statute-is-opaque-text.md) gives
`Statute.text`. If PydanticAI can turn your function into a tool, it is a tool.

**`Advocate` takes `toolsets` as well as `tools`**, mirroring
`pydantic_ai.Agent`. MCP servers, `FunctionToolset`, and anything else in
PydanticAI's toolset vocabulary therefore work with no `enbanc` concept invented
for them.

```python
Advocate(
    tools=[web_search(api_key=...), dti_for],
    toolsets=[MCPServerStdio(...)],
)
```

**Tools are per advocate, never shared or inherited.** The advocate for approval
may need different evidence sources than the advocate for denial, and giving
both the same toolbox would flatten a real asymmetry. There is no `tools=` on
`Tribunal`. The judge has none at all, and that is
[load-bearing](./tribunal.md#constraints-that-define-the-design).

## A reference is what makes an exhibit auditable

```python
class Source(BaseModel):
    reference: str            # where a reviewer looks
    content: str              # the retrieved text
    label: str | None = None  # a human-readable name, when there is one
```

A `Source` is one piece of evidence a tool found, together with the locator for
it. It is the pre-filing thing: sources are what tools return, exhibits are what
advocates file, and most sources never become exhibits.

**`reference` is opaque to `enbanc`.** It is a string, and the library does not
parse it, validate its shape, resolve it, or fetch it. Each tool defines what a
locator means for the evidence it returns:

| A tool that searches | Its reference is |
|---|---|
| the web | the result URL |
| a document store | the object key or path |
| a filesystem | the file path, and a line range if it has one |
| a database | the query that produced the row |

This is deliberately the same guarantee
[`0007`](../decisions/0007-a-statute-is-opaque-text.md) gives `Statute.text`. A
schema for references would have to enumerate the kinds of place evidence can
live, and there is no such list. The only contract is the one the annotation
states, and the only test is whether a human holding the string can find the
evidence again.

**`label` is for reading, `reference` is for checking.** A rendered transcript
citing *"Schedule C, 2024"* is legible in a way one citing an S3 key is not, but
the label is a convenience and the reference is the claim. A tool that has no
natural title leaves it `None`.

**A tool does not have to return `Source`.** It may return a string, a dict, a
Pydantic model, an MCP server's payload — anything. What that costs is described
next, and it is small: such a tool is still first-class and still citable, it
just gets a coarser reference.

## How a source becomes an exhibit

**The reference is stamped by the tribunal, not written by the advocate.** This
is the load-bearing decision in this document, and it is
[`0015`](../decisions/0015-interrogatory-ids-are-stamped-on-filing.md) applied
one level down: *a model does not author a value the record's integrity depends
on.* A fabricated URL in an audit artifact is indistinguishable from a real one,
and an artifact whose citations cannot be trusted is not an audit artifact. See
[`0016`](../decisions/0016-exhibits-are-stamped-citations.md).

So the advocate never writes a reference. It cites, and the tribunal resolves.

**1. Tool results are ledgered.** A toolset `enbanc` owns wraps everything the
advocate was given and intercepts every call. Each source that comes back is
assigned an id — `s1`, `s2`, … — and recorded in a **ledger**: the id, the tool
that produced it, its reference, and its label.

Ids are numbered **monotonically across the advocate's whole proceeding**, not
restarted per round, so an advocate answering an interrogatory in round 3 can
still cite something it found in round 1. This is the opposite of the
interrogatory scheme, where `r{round}-q{n}` restarts each round because the
round prefix carries uniqueness; here there is no prefix and nothing to restart
against.

**A return value that is not `Source`-shaped is ledgered as one anonymous
source, and its reference is the call itself:**

```python
reference='dti_for(applicant="A. Okonkwo")'
```

That is reproducible — a reviewer re-runs it — and for a database or an internal
API it genuinely is the locator, because there is no URL to point at. **The
arguments are the ones the call actually ran with**, which is what makes
re-running it mean anything: they arrive validated, so a parameter your tool
defaults appears in the reference even when the model omitted it. This branch is
what keeps every existing PydanticAI tool and every MCP server usable with no
adaptation at all. Returning `Source` is an upgrade, not an entry fee.

**A tool that returns PydanticAI's `ToolReturn` is ledgered by its
`return_value`**, exactly as it would have been had it returned that value bare
— a `Source`, a list of them, or anything else. `ToolReturn` is how a call
[reports its cost](./cost.md#reporting-a-cost-from-the-call), in `metadata`,
which never reaches the advocate. One that also sets `content` or `tools` would
put something in front of the advocate that the ledger does not hold, so it
raises `TypeError` instead.

**2. The advocate sees the ids.** What reaches the model is the content it would
have seen anyway, with an id attached to each source:

```text
find_filings(applicant="A. Okonkwo") returned 2 sources.

[s1] Schedule C, 2024
  s3://underwriting-docs/okonkwo/schedule-c-2024.pdf
  net profit: 182,000 ...

[s2] W-2, 2024
  s3://underwriting-docs/okonkwo/w2-2024.pdf
  wages: 131,400 ...
```

The format is spec, not illustration, and
[`prompting.md`](./prompting.md#how-ledger-ids-reach-the-model) owns it —
including what an anonymous source looks like and why the reference is shown to
an advocate that never writes one.

**3. The advocate cites an id.** Its output type carries a **private**
`_Exhibit` — a source id and the excerpt it relies on — exactly as the judge
emits a private `_Interrogatory` with no id on it:

```python
class _Exhibit(BaseModel):   # what the advocate emits
    source: str              # a ledger id, e.g. "s2"
    content: str             # the excerpt it relies on
```

**4. The tribunal stamps and files.** It resolves the id against the ledger and
builds the public `Exhibit`, putting the real reference beside the advocate's
excerpt:

```python
class Exhibit(BaseModel):
    source: str               # the ledger id it cited
    tool: str                 # stamped
    reference: str            # stamped
    content: str              # the advocate's excerpt
    label: str | None = None  # stamped, when the source carried one
```

Four of the five fields are the tribunal's. The one the advocate writes is the
one that says what mattered, and the stamped reference is how a reviewer checks
whether it says it fairly. `source` is kept rather than consumed, because the
ledger is [part of the record](#the-ledger-is-part-of-the-record) and the id is
what joins an exhibit to the retrieval behind it.

### Why `content` is the advocate's excerpt

Stamping the retrieved text verbatim would make an exhibit wholly
tribunal-authored, and it was rejected: a filed web page or result set is large,
and a transcript whose bulk is raw retrieval is one nobody reads end to end —
which is precisely the argument
[`0006`](../decisions/0006-the-transcript-schema.md) used to keep tool traffic
out of the record in the first place.

The excerpt is model-authored and can therefore misquote. That is what the
reference is for. A misquote is a defect a reviewer can *find*, because the
citation resolves; a fabricated citation is one they cannot.

### The ledger is part of the record

The ledger is not discarded when the proceeding ends. It is recorded on the
transcript, verbatim, as `Transcript.ledger`:

```python
class Retrieval(BaseModel, Generic[VerdictT]):
    id: str                   # the ledger id; what an Exhibit.source cites
    round: int
    advocate: VerdictT        # whose tool call produced it
    tool: str
    call: str                 # the call that produced it, as the advocate read it
    reference: str
    content: str              # verbatim, as the tool returned it
    label: str | None = None
```

**This is what makes the record complete as to the search, not only as to the
ruling.** An advocate that pulls damaging evidence and quietly declines to file
it now leaves a trace: the retrieval is in the ledger and no exhibit cites it.
That reverses the cost
[`0006`](../decisions/0006-the-transcript-schema.md) accepted and named as the
consequence most likely to force a successor. See
[`0019`](../decisions/0019-the-ledger-is-part-of-the-record.md).

**Each row names the call that produced it.** A `Source`'s `reference` points at
the document — `s3://…/schedule-c-2024.pdf`, a result URL — so on its own the
ledger says what an advocate *found* and not what it *asked for*, and a reviewer
cannot tell a fair search from a leading one. `call` is the call as the advocate
read it at the head of the tool result —
`web_search(query="Okonkwo consulting revenue")` — and every row one call
produced carries the same string. For an anonymous source the two coincide: its
reference already is the call. `tool` stays beside it as the field a caller
filters on, the split `ToolFailure` already makes. See
[`0042`](../decisions/0042-a-retrieval-names-its-call.md).

**Suppression is found by joining, not by a flag.** The retrievals nothing rests
on are the ledger ids no `Exhibit.source` names:

```python
cited = {(entry.filing.advocate, e.source)
         for entry in transcript
         for e in exhibits_of(entry.filing)}
buried = [r for r in transcript.ledger if (r.advocate, r.id) not in cited]
```

**The join key is `(advocate, id)`, not `id`.** Ids are numbered within an
advocate — [step 1](#how-a-source-becomes-an-exhibit) — so `APPROVE`'s `s1` and
`DENY`'s `s1` are different retrievals. Keeping the counter per advocate is what
makes ids deterministic: an advocate's tool calls are sequential, while one
counter shared across advocates running concurrently would number the same
proceeding differently on every run.

**That premise is load-bearing, and something else now protects it.** An advocate
asked two interrogatories in one round would run twice, and running those
concurrently would make its own tool calls overlap — falsifying "an advocate's
tool calls are sequential" from the inside. They are dispatched in order instead,
one after the other
([`0027`](../decisions/0027-an-advocate-answers-its-interrogatories-in-order.md)).
Anything that later parallelises an advocate against itself has to answer this
paragraph first.

There is no `cited: bool` on `Retrieval` on purpose. Whether a round-1 source is
ever cited is unknown until the proceeding ends, so the field would be written
on append and rewritten when a later round cites it — and a transcript whose
rows change after they are appended is not append-only. The join is exact,
because both sides carry the same tribunal-stamped id.

**Why the content and not just the reference.** A reference alone would be
smaller, and it would be enough in principle — following it is what a reviewer
does for a filed exhibit. It was rejected because it makes the common audit
require what the artifact was supposed to remove: credentials for the systems
the tools queried, a source that still exists and still says what it said, and a
second tool to go look. Storing the content means a reviewer holding only the
transcript can see what the advocate saw and decide whether burying it was fair.
Ease of audit is the product; size is a cost. Following the reference stays
available for anyone who wants the primary source.

**What this costs, plainly: the transcript is larger, and by an amount `enbanc`
does not control.** A tool that returns whole pages puts whole pages in the
record. `enbanc` stores what a tool returned and truncates nothing — a truncated
retrieval could cut the exact sentence an audit turns on. The lever is the tool:
return the snippet you want the advocate to reason over, not the document it
came from. That is the same discipline that keeps an advocate's context small.

**And it carries what the tools returned into an artifact that travels.**
Content from systems with their own access controls is now reproduced in a
document people forward. Under a reference-only record the source system would
still govern who can read it; here the transcript does. Treat a transcript as
being as sensitive as the most sensitive thing an advocate's tools can reach.

### A call that returned nothing is recorded too

A tool that times out produces no source, so it produces no `Retrieval`. Left
there, an advocate blocked from its best source would be indistinguishable in
the record from one that never looked — and the transcript would say the second
thing while the first was true. Failed calls get a list of their own:

```python
class ToolFailure(BaseModel, Generic[VerdictT]):
    round: int
    advocate: VerdictT
    tool: str
    reference: str    # the call: 'find_filings(applicant="A. Okonkwo")'
    detail: str       # what the advocate was told
```

**One row per attempt.** Timing out three times is a different fact from timing
out once.

**No `id`, deliberately.** A `Retrieval` carries one so an `Exhibit.source` can
name it — that is the whole reason the type exists. A failed call produced
nothing and can never be cited, and the absent id is the type saying so. It is
also why failures are a separate list rather than `Retrieval`s with an `outcome`
flag: a successful call yields a row per source and a failed call yields none,
so folding them together would make the ledger's rows mean two different things.

**A call that came up empty is neither.** A tool that searched and found nothing
produced no source, so it produces no `Retrieval` — and it did not fail, so it
produces no `ToolFailure` either. That is the one outcome the record does not
carry, and it is the right reading of both halves rather than an oversight: a
`Retrieval` exists per source, and a `failures` row is a claim that something
went wrong. A tool author who wants the empty search in the record has the same
lever as everywhere else — return a `Source` saying so, and it is ledgered like
any other. The advocate is told either way: its tool result reads *returned 0
sources*.

**Why this is not just tidiness.** [`0011`](../decisions/0011-exhaustion-is-an-outcome-failure-is-an-error.md)
and [`0012`](../decisions/0012-a-failure-cancels-the-round.md) turn on the
difference between an advocate that *declined* to argue and one that *could not
be heard* — a tribunal that loses a participant does not rule. A timeout creates
a third state those ADRs have no vocabulary for: alive, degraded, still filing,
and the proceeding rules. Which state a proceeding lands in otherwise depends on
how a tool broke rather than on how much evidence was lost — a store that
returns 500 raises and ends the proceeding, while a store that hangs degrades it
silently. See [`0022`](../decisions/0022-tool-failures-are-recorded.md).

**A populated `failures` is not a finding.** It records that a tool failed, not
that the ruling turned on it. `enbanc` does not mark a hearing degraded, warn,
or adjust the outcome. Whether the judge should have weighed a gap is the
reviewer's call; the record's job is to make it askable.

### An unresolvable id is a validation failure

An advocate that cites an id the ledger does not hold has invented a citation,
which is the failure this whole mechanism exists to prevent. The `_Exhibit` is
rejected when the filing is validated; PydanticAI retries against the library's
**`output`** retry budget, and a budget that runs out surfaces as
`ProceedingFailed` — the path
[`api.md`](./api.md#when-something-goes-wrong) already documents for output that
will not validate. Nothing is silently dropped: an exhibit that cannot be
resolved never reaches the transcript, and neither does a ruling that rests on
one.

**That budget is not the one a timed-out tool spends.** `Agent(retries=...)`
carries two — `output` for validation and `tools` for tool calls — and they are
independent, so an advocate whose search tool is flapping still has its full
citation budget, and an advocate inventing citations cannot be masked by a healthy
tool. See [`0030`](../decisions/0030-the-retry-budgets.md).

## Adding your own tool

Four steps, each one optional after the first.

### Step 1 — any async function is already a tool

No `enbanc` import, no `Source`, no change to code you may already have:

```python
async def dti_for(applicant: str) -> str:
    """Look up the applicant's debt-to-income ratio from the warehouse."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT dti FROM applicants WHERE name = $1", applicant
        )
    return f"dti: {row['dti']}"

Advocate(tools=[dti_for])
```

The docstring becomes the tool description and the parameters become the input
schema — PydanticAI reading the signature, not `enbanc` imposing one. The return
value is not `Source`-shaped, so it is ledgered as one anonymous source and what
gets stamped is the call:

```python
Exhibit(
    source="s1",
    tool="dti_for",
    reference='dti_for(applicant="A. Okonkwo")',
    content="dti: 0.51",
)
```

### Step 2 — return `Source` when there is a real place to point

The upgrade is the return type and nothing else. It is still a plain async
function, and the call site does not change:

```python
from enbanc import Source

async def find_filings(applicant: str) -> list[Source]:
    """Search the document store for filings belonging to the applicant."""
    hits = await docstore.search(applicant)
    return [
        Source(
            reference=f"s3://underwriting-docs/{hit.key}",
            label=hit.title,
            content=hit.text,
        )
        for hit in hits
    ]

Advocate(tools=[find_filings, dti_for])
```

Now each hit is separately citable, and an exhibit points at the document rather
than at the search that found it:

```python
Exhibit(
    source="s1",
    tool="find_filings",
    reference="s3://underwriting-docs/okonkwo/schedule-c-2024.pdf",
    label="Schedule C, 2024",
    content="net profit: 182,000",
)
```

And `s2`, the W-2 it did not cite, is in `transcript.ledger` with its text
intact, where a reviewer will find it.

### Step 3 — a factory, when the tool needs configuration

Credentials, clients, and connection pools are closed over. There is no
`deps=` on `Advocate` and no configuration parameter for tools, because a
closure already does it and inventing one would put a second place to configure
the same thing — the division
[`0009`](../decisions/0009-model-settings-live-on-the-model.md) draws for model
settings, applied here.

```python
def docstore_search(client: DocStoreClient, *, limit: int = 5):
    async def find_filings(applicant: str) -> list[Source]:
        """Search the document store for filings belonging to the applicant."""
        hits = await client.search(applicant, limit=limit)
        return [
            Source(reference=..., label=hit.title, content=hit.text)
            for hit in hits
        ]

    return find_filings

Advocate(tools=[docstore_search(client), web_search(api_key=...)])
```

That last line is the point. `web_search` is a factory of exactly this shape, so
**the tool `enbanc` ships and the tool you write are the same kind of object**.
There is no privileged path for built-in tools, and no capability a default tool
has that yours cannot.

**Name the inner function what you want the model to call**, and give it a real
docstring. PydanticAI reads `__name__` and `__doc__` off the function it is
handed, so a factory that returns `async def _inner(...)` puts a tool called
`_inner` in front of the model. The closure above is named `find_filings` for
that reason, not for style.

### Step 4 — say what a call costs, when it costs something

A tool that names no price is counted as free, which is right for a warehouse
query and wrong for a paid API. Declare a price on the `Tool` — or on a whole
toolset with `with_metadata`, which is how an MCP server gets one — or report
what each call spent from the call itself:

```python
from decimal import Decimal
from pydantic_ai import Tool, ToolReturn

# Declared where the tool is wired up: a price per call.
Advocate(tools=[Tool(find_filings, metadata={"cost": Decimal("0.02")})])

# Reported by the call: what this call spent.
async def ocr_filings(applicant: str) -> ToolReturn:
    """Fetch and OCR an applicant's filings."""
    sources, pages = await _fetch_and_ocr(applicant)
    return ToolReturn(return_value=sources, metadata={"cost": pages * PER_PAGE})
```

Still no `enbanc` import: both are PydanticAI's own vocabulary. The figures land
in `hearing.tool_cost_by_advocate` and count against a budget's `cost_limit`.
[`cost.md`](./cost.md#what-tools-cost) has the rules — which one wins, what a
failed call is charged, and what a cost must be.

## The default tool

```python
from enbanc.tools import web_search

Advocate(tools=[web_search(api_key=...)])
```

`web_search` searches the web through [Tavily](https://tavily.com) and returns
`list[Source]`, one per result, wrapped in a `ToolReturn` that reports what the
search cost ([`cost.md`](./cost.md#the-default-tools-cost)):

| Tavily result field | `Source` |
|---|---|
| `url` | `reference` |
| `title` | `label` |
| `content` | `content` |

All three are present on every result and are non-empty strings.

**A result missing `url` or `content` is skipped, and the rest of the response is
returned.** That is unreachable against a Tavily behaving as described above, and
it is specified anyway because `Source.reference` is required: a row with no
locator cannot be represented, so *something* has to happen to it. Skipping
rather than raising, because [a tool that expects to come up empty returns an
empty result](#what-tools-may-do) — and raising would end the entire proceeding
over one malformed row, discarding the usable sources beside it and every filing
already made. What it costs is that a skipped row never reaches the ledger, so
the record cannot say the advocate saw it; that is accepted, because a row
without a reference is precisely what the ledger has no way to hold. A missing
`title` is not an error at all: `label` is optional and becomes `None`.

The rest of the response never reaches the ledger:

- **`score` and `id`** are always returned and neither is a locator. Tavily's
  `id` is tempting as a ready-made citation handle, and it is the wrong one: it
  is scoped to the request that produced it (`"e5450d-00"`), not to the
  document, so it identifies nothing a reviewer could look up later. Re-running
  the same query renumbers it — the same URL comes back under a different id —
  which is the cheap way to confirm this has not changed.
- **`raw_content` and `favicon`** are not requested, and `web_search` does not
  ask. They are withheld differently — `raw_content` comes back as `null` on
  every result, while `favicon` is absent from the payload entirely — and the
  asymmetry reaches nothing, because a key whose value is null is dropped by the
  same code that drops a key that never arrived. Raw content is the full page,
  and the ledger records verbatim what a tool returned — so requesting it would
  put whole pages in every transcript. The snippet is what the advocate reasons
  over and what a reviewer needs; the page is a click away through the reference.
- **The top-level `answer`** — Tavily's own LLM summary of the results —
  is not requested either, and could not become an exhibit if it were. It is
  synthesized across sources, so there is no single reference behind it. An
  advocate wanting that synthesis can read the results and write it as its
  claim, where a claim belongs.
- **The top-level `usage`** — the credits the request used — is the one thing
  `web_search` does ask for, with `include_usage=True`. It is read for the
  search's cost and goes no further, and asking for it changes nothing in the
  results.

`web_search` therefore sends `query`, `search_depth`, `max_results` and
`include_usage`, and nothing else that changes the results.

**`max_results` and `search_depth` are the factory's, not the model's**, and the
signature is
`web_search(api_key, *, max_results=5, search_depth="basic", credit_price=Decimal("0.008"))`
— `credit_price` is the subject of [`cost.md`](./cost.md#the-default-tools-cost),
and the rest is the shape
[`docstore_search(client, *, limit=5)`](#step-3--a-factory-when-the-tool-needs-configuration)
already has, since these are the same kind of object. How much lands in the
ledger is the caller's to control, and a `max_results` in front of the model
would hand that lever to the participant whose context it exists to bound.
Five rather than Tavily's own default of ten, for the reason `raw_content` is
refused: every result that comes back is recorded verbatim, so the count is a
decision about the size of the record and not about search quality. The default
is why `web_search(api_key=...)` is the whole call everywhere it appears.

**`search_depth` is `"basic"` or `"advanced"`**, and is the one lever that is
about search quality: an advanced search returns more relevant snippets for the
same count. It stays with the caller because it is also a lever on spend — an
advanced search costs two credits to basic's one — and a model choosing it per
call could double what a hearing costs. It is sent even at `"basic"`, Tavily's
own default, so the request names the search being paid for. Any other value is
refused when the factory is called, before a client is built; Tavily's `"fast"`
and `"ultra-fast"` are not offered. See
[`0049`](../decisions/0049-web-search-takes-a-search-depth.md).

It is **written against Tavily's own SDK** as a plain async function returning
`Source` — Step 3 above, with nothing added but the `ToolReturn` any tool may
use to [report its cost](./cost.md#what-tools-cost). PydanticAI ships a
`tavily_search_tool` of its own and `enbanc` deliberately does not wrap it: that
one returns `TypedDict`s, so using it would require an adapter layer between the
tool and the ledger that no user's tool ever has. The default tool would then
stop being an example of the mechanism and become an exception to it.

`tavily-python` is a core dependency, so `web_search` imports on a plain
install. It is the only tool `0.1.0` ships and it appears in the first example a
reader copies; a default that a default install cannot import is not a default.
See [`0018`](../decisions/0018-the-search-client-is-a-core-dependency.md).

**Database query and local file search are not in `0.1.0`.** They are the next
two, and the `reference` contract is what makes them additive rather than
structural: a file-search tool returning `Source(reference="./policy.md#L40-L52")`
needs nothing new from the library.

## What tools may do

**Advocate tools are read-only.** `enbanc` enforces this where it can: it ships
no tool that writes, the judge has no tools at all, and the library itself has
no mutation path. But a tool you pass is your code, and `enbanc` cannot inspect
a function for side effects. **Read-only is a contract you keep, not one
`enbanc` checks.** An adjudication that mutates the world it is reasoning about
produces a record that no longer describes the thing that was decided. See
[`0017`](../decisions/0017-read-only-is-a-contract.md).

**Tools must tolerate concurrency.** Advocates fan out across a round, so
several may call the same tool object at the same time. Share a client; do not
share mutable per-call state.

**Tools must tolerate cancellation.** The first failure in a round cancels the
advocates still in flight
([`0012`](../decisions/0012-a-failure-cancels-the-round.md)), and a tool
awaiting I/O when that happens is cancelled where it stands. Clean up in
`finally`, and do not assume a call that started will finish.

**Bound any tool that talks to something you do not control.** A tool that hangs
stalls the round, and `max_rounds` does not help — it counts deliberations, and
the deliberation never happens. `enbanc` supplies no default and adds no
parameter for this: the setting rides on the tool, which is
[`0009`](../decisions/0009-model-settings-live-on-the-model.md) applied to a
second kind of object. Wrap with PydanticAI's `Tool`:

```python
from pydantic_ai import Tool

Advocate(
    tools=[
        Tool(web_search(api_key=...), timeout=15.0, max_retries=5),  # flaky third-party HTTP
        Tool(find_filings, timeout=30.0),              # S3 plus OCR, legitimately slow
        Tool(dti_for, timeout=5.0),                    # a local warehouse
        parse_statute_dates,                           # pure CPU; nothing to bound
    ],
)
```

Wrapping is per tool and opt-in — the last entry is still a tool — and the
number belongs to the system behind it, which is why there is no tribunal-wide
or per-advocate default to inherit. A warehouse query and an OCR pipeline do not
want the same bound.

**`max_retries` rides on the same object, for the same reason.** How many times a
tool may fail before the advocate is treated as unheard belongs to the system
behind it as much as the timeout does — a third-party search API that flaps is a
different proposition from a warehouse that does not. `enbanc`'s default of 3
applies to every tool that does not say otherwise.

**A timeout is not fatal.** PydanticAI cancels the call and tells the model
`Timed out after 15.0 seconds.`, counting against the library's **`tools`** retry
budget, which `enbanc` sets to 3. The advocate can narrow the query, reach for
another tool, or file what it has. Only an exhausted budget raises, and that
surfaces as `ProceedingFailed`. The ladder is **timeout → the advocate adapts →
retries spent → the proceeding fails**, and only the last rung ends anything.

**The budget is per tool, not per run.** Three failures of `web_search` are a
different count from three failures of `find_filings`, so reaching for another
tool costs nothing from the first one's budget — which is what makes the middle
rung a real move. Raise it for a source you know is flaky with
`Tool(fn, max_retries=...)`, on the same object the timeout rides on
([`0030`](../decisions/0030-the-retry-budgets.md)).
Each timed-out call is recorded on
[`Transcript.failures`](#a-call-that-returned-nothing-is-recorded-too), so an
advocate that adapted around a dead tool does not read afterwards as one that
never looked. See [`0020`](../decisions/0020-tool-timeouts-ride-on-the-tool.md).

**A tool that raises ends the proceeding.** It is not caught, retried, or
recorded as a concession; it surfaces as `ProceedingFailed` with the original
exception as `__cause__`. An advocate that could not gather evidence has not
been heard, and [`0011`](../decisions/0011-exhaustion-is-an-outcome-failure-is-an-error.md)
keeps that distinct from one that chose not to argue. A tool that expects to
come up empty should return an empty result, not raise.

**There is no provider-executed search.** `enbanc` exposes no `builtin_tools=`,
so PydanticAI's native `WebSearchTool` and its siblings are not reachable
through an `Advocate`. They execute inside the provider and return no function
tool result, so nothing can be ledgered and no reference can be stamped — an
exhibit from one would be a citation the library cannot stand behind.

## Open questions

Unresolved, and owned by this document. Settling one is three moves in a single
commit: the answer goes into the prose above, an ADR in
[`../decisions/`](../decisions/) records why, and then the bullet leaves this
list. A question that is only *sharpened* — its options narrowed, nothing
decided — stays, rewritten in place. See rule 7 in
[`../../CLAUDE.md`](../../CLAUDE.md).

- **An exhibit's excerpt is never checked against its ledger row.**
  [Why `content` is the advocate's excerpt](#why-content-is-the-advocates-excerpt)
  accepts that an excerpt can misquote, because the citation resolves and a
  reviewer can *find* the misquote. Nothing finds it, though: the row and the
  excerpt sit side by side in the transcript, and no check compares them. Open:
  whether `enbanc` checks — a substring test at filing, which a fair paraphrase
  fails; a flag on the `Exhibit` that reports without rejecting; or a helper a
  reviewer runs over a finished transcript — or leaves it to the reader, as
  now, and says so. Found by the guides, not by review.
