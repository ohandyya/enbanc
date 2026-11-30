"""What a tool call costs, charged where every call passes and reported beside usage.

Pins `docs/design/cost.md` ("What tools cost", "Where tool cost is reported", "The total"),
`docs/decisions/0044-a-tool-call-reports-or-declares-its-cost.md`,
`docs/decisions/0045-tool-cost-is-reported-beside-usage.md` and
`docs/decisions/0047-a-failed-tool-call-is-charged-its-declared-price.md`.

The wrapper-level tests drive a real `Agent` over `Ledgering(CombinedToolset(...))`, for the
reason `test_ledgering.py` gives: the toolset is `replace()`d inside `Agent.run`, and a charge
that survived only on the original instance would pass a test that called `call_tool` directly.
"""

from collections.abc import Callable
from decimal import Decimal
from typing import Any

import anyio
import pytest
from pydantic_ai import Agent, ModelRetry, Tool, ToolReturn
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.toolsets import AbstractToolset, CombinedToolset, FunctionToolset

from enbanc import (
    Advocate,
    Case,
    ProceedingFailed,
    Retrieval,
    Source,
    ToolFailure,
    Tribunal,
    Verdict,
)
from enbanc._ledgering import Ledgering

W2 = "s3://underwriting-docs/okonkwo/w2-2024.pdf"
TIMEOUT = 0.01
FOREVER = 5.0


class LoanDecision(Verdict):
    APPROVE = "approve"
    DENY = "deny"


async def lookup(applicant: str) -> str:
    """Look the applicant up."""
    return "dti: 0.51"


async def filings(applicant: str) -> ToolReturn:
    """Fetch and OCR the applicant's filings: two pages, a cent and a half each."""
    return ToolReturn(
        return_value=[Source(reference=W2, label="W-2, 2024", content="wages: 131,400")],
        metadata={"cost": Decimal("0.03")},
    )


async def anonymous(applicant: str) -> ToolReturn:
    """Return something that is not `Source`-shaped, with a cost."""
    return ToolReturn(return_value={"dti": 0.51}, metadata={"cost": 0.004})


async def silent(applicant: str) -> ToolReturn:
    """Return a `ToolReturn` that reports no cost."""
    return ToolReturn(return_value="dti: 0.51", metadata={"source": "warehouse"})


async def corrects(applicant: str) -> str:
    """Correct the model."""
    raise ModelRetry("narrow the query")


async def explodes(applicant: str) -> str:
    """Raise something that is not a `ModelRetry`."""
    raise RuntimeError("the warehouse is down")


async def slow(applicant: str) -> str:
    """Outlast its own timeout."""
    await anyio.sleep(FOREVER)
    raise AssertionError("unreachable")


def scripted(*names: str, args: dict[str, Any] | None = None) -> FunctionModel:
    """A model that calls each named tool once, in order, then stops."""
    remaining = iter(names)

    def emit(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        name = next(remaining, None)
        if name is None:
            return ModelResponse(parts=[TextPart("done")])
        return ModelResponse(parts=[ToolCallPart(name, args or {"applicant": "A. Okonkwo"})])

    return FunctionModel(emit)


class Wired:
    """One advocate's wrapper, with the three containers the proceeding would own."""

    def __init__(self, *toolsets: AbstractToolset[None], verdict: LoanDecision = LoanDecision.DENY):
        self.verdict = verdict
        self.ledger: list[Retrieval[LoanDecision]] = []
        self.failures: list[ToolFailure[LoanDecision]] = []
        self.costs: dict[LoanDecision, Decimal] = {}
        self.toolset = Ledgering[LoanDecision](
            wrapped=CombinedToolset(list(toolsets)),
            advocate=verdict,
            ledger=self.ledger,
            failures=self.failures,
            tool_costs=self.costs,
        )

    async def run(self, model: FunctionModel, **kwargs: Any) -> Any:
        agent = Agent(model, toolsets=[self.toolset], deps_type=type(None), **kwargs)
        return await agent.run("retrieve")

    @property
    def charged(self) -> Decimal | None:
        return self.costs.get(self.verdict)


def tools(*items: Any) -> FunctionToolset[None]:
    return FunctionToolset[None](tools=list(items))


# --- What a call is charged ------------------------------------------------------------------


async def test_a_tool_that_says_nothing_costs_nothing() -> None:
    wired = Wired(tools(lookup))

    await wired.run(scripted("lookup"))

    assert wired.charged == Decimal("0")


async def test_a_price_declared_on_a_tool_is_charged_per_call() -> None:
    wired = Wired(tools(Tool(lookup, metadata={"cost": Decimal("0.02")})))

    await wired.run(scripted("lookup", "lookup"))

    assert wired.charged == Decimal("0.04")


async def test_a_price_declared_on_a_toolset_prices_every_tool_in_it() -> None:
    """`with_metadata` is how an MCP server — never a `Tool` — gets a price."""
    wired = Wired(tools(lookup, silent).with_metadata(cost=Decimal("0.01")))

    await wired.run(scripted("lookup", "silent"))

    assert wired.charged == Decimal("0.02")


async def test_a_cost_reported_from_the_call_is_charged() -> None:
    wired = Wired(tools(filings))

    await wired.run(scripted("filings"))

    assert wired.charged == Decimal("0.03")


async def test_the_calls_own_report_wins_over_the_declared_price() -> None:
    wired = Wired(tools(Tool(filings, metadata={"cost": Decimal("0.50")})))

    await wired.run(scripted("filings"))

    assert wired.charged == Decimal("0.03")


async def test_a_tool_return_that_reports_no_cost_is_charged_the_declared_price() -> None:
    wired = Wired(tools(Tool(silent, metadata={"cost": Decimal("0.02")})))

    await wired.run(scripted("silent"))

    assert wired.charged == Decimal("0.02")


async def test_charges_accumulate_across_runs_on_the_proceedings_dict() -> None:
    """The wrapper is rebuilt for every run; the dict is not, so round 2 adds to round 1."""
    wired = Wired(tools(filings))

    await wired.run(scripted("filings"))
    wired.toolset.round = 2
    await wired.run(scripted("filings"))

    assert wired.charged == Decimal("0.06")


async def test_two_advocates_are_charged_separately_into_one_dict() -> None:
    costs: dict[LoanDecision, Decimal] = {}
    for verdict, n in ((LoanDecision.APPROVE, 1), (LoanDecision.DENY, 2)):
        toolset = Ledgering[LoanDecision](
            wrapped=CombinedToolset([tools(filings)]),
            advocate=verdict,
            ledger=[],
            failures=[],
            tool_costs=costs,
        )
        agent = Agent(scripted(*["filings"] * n), toolsets=[toolset], deps_type=type(None))
        await agent.run("retrieve")

    assert costs == {LoanDecision.APPROVE: Decimal("0.03"), LoanDecision.DENY: Decimal("0.06")}


# --- A failed call is charged its declared price ---------------------------------------------


async def test_a_timed_out_call_is_charged_the_declared_price() -> None:
    wired = Wired(tools(Tool(slow, timeout=TIMEOUT, metadata={"cost": Decimal("0.008")})))

    await wired.run(scripted("slow"), retries={"tools": 2})

    assert [f.tool for f in wired.failures] == ["slow"]
    assert wired.charged == Decimal("0.008")


async def test_a_deliberate_model_retry_is_charged_the_declared_price() -> None:
    wired = Wired(tools(Tool(corrects, metadata={"cost": Decimal("0.01")})))

    await wired.run(scripted("corrects", "corrects"), retries={"tools": 3})

    assert wired.charged == Decimal("0.02")


async def test_a_tool_that_raises_is_charged_and_still_propagates() -> None:
    wired = Wired(tools(Tool(explodes, metadata={"cost": Decimal("0.01")})))

    with pytest.raises(RuntimeError, match="the warehouse is down"):
        await wired.run(scripted("explodes"))

    assert wired.charged == Decimal("0.01")


async def test_a_call_cancelled_where_it_stood_is_charged_the_declared_price() -> None:
    """A sibling's failure cancels the round mid-call; the call is still charged."""
    started = anyio.Event()

    async def hangs(applicant: str) -> str:
        """Start, then hang until cancelled."""
        started.set()
        await anyio.sleep(FOREVER)
        raise AssertionError("unreachable")

    wired = Wired(tools(Tool(hangs, metadata={"cost": Decimal("0.05")})))

    async with anyio.create_task_group() as tg:
        tg.start_soon(wired.run, scripted("hangs"))
        await started.wait()
        tg.cancel_scope.cancel()

    assert wired.charged == Decimal("0.05")


async def test_a_call_whose_arguments_fail_validation_is_not_charged() -> None:
    wired = Wired(tools(Tool(lookup, metadata={"cost": Decimal("0.02")})))

    await wired.run(scripted("lookup", args={"applicant": ["not", "a", "string"]}))

    assert wired.charged is None


# --- `ToolReturn` is unwrapped ---------------------------------------------------------------


async def test_a_tool_returns_value_is_ledgered_as_a_bare_return_is() -> None:
    wired = Wired(tools(filings, anonymous))

    await wired.run(scripted("filings", "anonymous"))

    assert [(row.id, row.reference, row.content) for row in wired.ledger] == [
        ("s1", W2, "wages: 131,400"),
        ("s2", 'anonymous(applicant="A. Okonkwo")', "{'dti': 0.51}"),
    ]
    # A `float` goes through its string form, not its binary approximation.
    assert wired.charged == Decimal("0.034")


@pytest.mark.parametrize(
    "returned",
    [
        ToolReturn(return_value="x", content="shown beside the result"),
        ToolReturn(return_value="x", tools=["deferred_tool"]),
    ],
    ids=["content", "tools"],
)
async def test_a_tool_return_that_would_bypass_the_ledger_ends_the_call(
    returned: ToolReturn,
) -> None:
    async def bypasses(applicant: str) -> ToolReturn:
        """Return more than the ledger would hold."""
        return returned

    wired = Wired(tools(Tool(bypasses, metadata={"cost": Decimal("0.01")})))

    with pytest.raises(TypeError, match="ToolReturn"):
        await wired.run(scripted("bypasses"))

    assert wired.ledger == []
    assert wired.charged == Decimal("0.01")


# --- What a cost must be ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("cost", "expected"),
    [(Decimal("0.02"), Decimal("0.02")), (2, Decimal("2")), (0.1, Decimal("0.1")), (0, Decimal(0))],
    ids=["decimal", "int", "float", "zero"],
)
async def test_a_cost_may_be_a_decimal_an_int_or_a_float(cost: Any, expected: Decimal) -> None:
    wired = Wired(tools(Tool(lookup, metadata={"cost": cost})))

    await wired.run(scripted("lookup"))

    assert wired.charged == expected


@pytest.mark.parametrize(
    ("cost", "error"),
    [
        (True, TypeError),
        ("0.02", TypeError),
        (None, TypeError),
        (Decimal("-0.01"), ValueError),
        (-1, ValueError),
        (float("nan"), ValueError),
        (float("inf"), ValueError),
        (Decimal("NaN"), ValueError),
    ],
    ids=["bool", "str", "none", "negative-decimal", "negative-int", "nan", "inf", "decimal-nan"],
)
async def test_a_malformed_declared_price_raises_at_the_call(
    cost: Any, error: type[Exception]
) -> None:
    ran: list[bool] = []

    async def priced(applicant: str) -> str:
        """Record that it ran."""
        ran.append(True)
        return "ok"

    wired = Wired(tools(Tool(priced, metadata={"cost": cost})))

    with pytest.raises(error):
        await wired.run(scripted("priced"))

    assert ran == [], "the declared price is checked before the tool runs"


async def test_a_malformed_reported_cost_raises_and_is_charged_the_declared_price() -> None:
    async def misreports(applicant: str) -> ToolReturn:
        """Report a cost that is not one."""
        return ToolReturn(return_value="x", metadata={"cost": "a lot"})

    wired = Wired(tools(Tool(misreports, metadata={"cost": Decimal("0.01")})))

    with pytest.raises(TypeError):
        await wired.run(scripted("misreports"))

    assert wired.charged == Decimal("0.01")


@pytest.mark.parametrize(
    "metadata",
    [{"owner": "risk-team"}, ["cost", 1], "cost"],
    ids=["no-cost-key", "a-list", "a-string"],
)
async def test_metadata_that_names_no_cost_is_not_a_price(metadata: Any) -> None:
    wired = Wired(tools(Tool(lookup, metadata=metadata)))

    await wired.run(scripted("lookup"))

    assert wired.charged == Decimal("0")


# --- Reported on the result ------------------------------------------------------------------

Kwargs = Callable[[], dict[str, Any]]


async def psql(query: str) -> list[Source]:
    """The warehouse tool, as `conftest.py`'s, so the bench's scripted calls resolve."""
    return [Source(reference=W2, content="wages: 131,400", label="W-2, 2024")]


def priced_bench(kwargs: dict[str, Any], price: Decimal) -> dict[str, Any]:
    """`outcomes_kwargs` with every advocate's `psql` declared at `price`."""
    priced = Tool(psql, metadata={"cost": price})
    return kwargs | {"advocates": {v: Advocate(tools=[priced]) for v in kwargs["verdicts"]}}


async def test_a_hearing_reports_every_advocates_tool_cost(
    outcomes_kwargs: Kwargs, bench: Callable[..., Any], case: Case
) -> None:
    kwargs = priced_bench(outcomes_kwargs(), Decimal("0.02"))
    approve, deny, refer = list(kwargs["verdicts"])
    scripted_bench = bench(searches={approve, deny}, cites={approve, deny}, concedes={refer})
    tribunal = Tribunal(**(kwargs | {"model": scripted_bench.model}))

    hearing = await tribunal.hear(case)

    # Every advocate has a key, `REFER` at zero: it was dispatched and called nothing. The
    # judge has none — it has no tools.
    assert hearing.tool_cost_by_advocate == {
        approve: Decimal("0.02"),
        deny: Decimal("0.02"),
        refer: Decimal("0"),
    }
    assert hearing.tool_cost == Decimal("0.04")


async def test_the_total_is_models_plus_tools_when_every_model_is_priced(
    outcomes_kwargs: Kwargs, bench: Callable[..., Any], case: Case
) -> None:
    kwargs = priced_bench(outcomes_kwargs(), Decimal("0.02"))
    approve, deny, refer = list(kwargs["verdicts"])
    costs = dict.fromkeys([approve, deny, refer, "judge"], Decimal("0.10"))
    scripted_bench = bench(searches={deny}, cites={deny}, concedes={approve, refer}, costs=costs)
    tribunal = Tribunal(**(kwargs | {"model": scripted_bench.model}))

    hearing = await tribunal.hear(case)

    # Five requests at ten cents — DENY's two, one each for APPROVE, REFER and the judge.
    assert hearing.usage.cost == Decimal("0.50")
    assert hearing.tool_cost == Decimal("0.02")
    assert hearing.cost == Decimal("0.52")


async def test_the_total_counts_what_is_priced_when_one_participant_is_unpriced(
    outcomes_kwargs: Kwargs, bench: Callable[..., Any], case: Case
) -> None:
    """The judge is unpriced; `cost` is the priced three plus the tools, the money spent."""
    kwargs = priced_bench(outcomes_kwargs(), Decimal("0.02"))
    approve, deny, refer = list(kwargs["verdicts"])
    costs = dict.fromkeys([approve, deny, refer], Decimal("0.10"))  # the judge is unpriced
    scripted_bench = bench(searches={deny}, cites={deny}, concedes={approve, refer}, costs=costs)
    tribunal = Tribunal(**(kwargs | {"model": scripted_bench.model}))

    hearing = await tribunal.hear(case)

    assert hearing.usage.cost == Decimal("0.40")
    assert hearing.cost == Decimal("0.42")
    assert hearing.usage_by_participant["judge"].cost is None


async def test_a_failure_carries_the_tool_cost_spent_before_it(
    outcomes_kwargs: Kwargs, bench: Callable[..., Any], case: Case
) -> None:
    kwargs = priced_bench(outcomes_kwargs(), Decimal("0.02"))
    approve, deny, refer = list(kwargs["verdicts"])
    scripted_bench = bench(
        searches={approve}, cites={approve}, concedes={refer}, raises={("judge", 1): OSError()}
    )
    tribunal = Tribunal(**(kwargs | {"model": scripted_bench.model}))

    with pytest.raises(ProceedingFailed) as caught:
        await tribunal.hear(case)

    failed = caught.value
    assert failed.participant == "judge"
    assert failed.tool_cost_by_advocate == {
        approve: Decimal("0.02"),
        deny: Decimal("0"),
        refer: Decimal("0"),
    }
    assert failed.tool_cost == Decimal("0.02")
    assert failed.cost == Decimal("0.02")  # `FunctionModel` is unpriced, so only the tool counts
