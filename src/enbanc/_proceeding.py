"""One proceeding, running: the agents, the round loop, the filing clerk, and the live handle.

`execution.md`'s piece 3: round 1's fan-out, every round a continuance starts after it, the
three ways a proceeding ends inside its envelope — a ruling, the rounds spent, the budget
spent — and the one way it is interrupted: a participant that cannot be heard, which cancels
the round and raises `ProceedingFailed`. Everything here is built
when a proceeding starts and discarded when it ends — one `Agent` per participant, one
`Ledgering` per advocate, one `RunUsage` per participant, the history dict and the `since`
dict. That split is what makes `hear()` safe to call twice and safe to run concurrently over
several cases: a `Judge` or an `Advocate` is a description the caller may share, and none of
the state below is on it.

**This module takes the pieces, not the `Tribunal`.** `_tribunal` imports `_proceeding` and
never the reverse, so the loop is constructible from a test without building a `Tribunal`
first. `Judge` and `Advocate` are imported for annotations only, which is the second
annotation-only break in an otherwise one-directional import graph and is safe for the same
reason the renderer's is: nothing here constructs either type or dispatches on it — the
orchestrator reads `.model`, `.guidance`, `.tools` and `.toolsets`, and that is all.

**The citation check rides on the output type, not on the agent.** PydanticAI refuses a
run-level `output_type` once an agent carries an output validator, and an advocate's output
shape varies by round — so `check_citations` is called from an output function instead. The
tool name, description and JSON schema a model sees are derived from the function's single
*parameter*, so nothing about the wire changes; see `docs/design/execution.md` ("An output
validator forbids a per-run `output_type`"). Those functions carry **no docstring**, because
a docstring on one becomes the output tool's description — text a model reads, which
`docs/design/prompting.md` would then have to own.

See `docs/design/execution.md` ("Piece 3 — round orchestration"),
`docs/design/api.md` ("Watching it live"),
`docs/decisions/0010-streaming-yields-the-record.md`,
`docs/decisions/0016-exhibits-are-stamped-citations.md`,
`docs/decisions/0024-a-budget-stops-the-proceeding-between-rounds.md`,
`docs/decisions/0027-an-advocate-answers-its-interrogatories-in-order.md`,
`docs/decisions/0028-usage-accumulates-per-participant.md`,
`docs/decisions/0039-a-response-is-asked-for-its-answer-alone.md`, and
`docs/decisions/0040-a-participant-failure-is-an-exception.md`.
"""

from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from decimal import Decimal
from functools import partial
from typing import TYPE_CHECKING, Annotated, Final, Generic, TypeVar

import anyio
from anyio import CancelScope
from anyio.streams.memory import MemoryObjectReceiveStream, MemoryObjectSendStream
from pydantic import BaseModel, Field
from pydantic_ai import Agent, AgentRetries, AnyConcurrencyLimit
from pydantic_ai.concurrency import AbstractConcurrencyLimiter, normalize_to_limiter
from pydantic_ai.exceptions import UsageLimitExceeded
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models import Model
from pydantic_ai.toolsets import AbstractToolset, CombinedToolset, DynamicToolset, FunctionToolset
from pydantic_ai.usage import RunUsage, UsageLimits
from typing_extensions import TypeAliasType

from ._cost import tool_cost_of
from ._errors import ProceedingFailed, ProceedingUnfinished
from ._evidence import Exhibit, _Exhibit
from ._filings import (
    Argument,
    Concession,
    Continuance,
    Filing,
    Interrogatory,
    Response,
    Ruling,
    _Argument,
    _Continuance,
    _Response,
)
from ._hearing import Hearing, Outcome, Undecided
from ._inputs import Case, Statute
from ._ledgering import Ledgering
from ._prompting import (
    PROCEDURE,
    argument_turn,
    deliberation_turn,
    instruction_parts,
    response_turn,
)
from ._transcript import Entry, Transcript
from ._verdicts import JUDGE, Participant, VerdictT

if TYPE_CHECKING:
    # Annotation-only, and the second break in the package's import graph — see the module
    # docstring and `docs/design/packaging.md` ("What imports what"). `_tribunal` imports this
    # module for real, so this direction is the one that must not run at import time. It stays
    # annotation-only because nothing here constructs a `Judge` or an `Advocate`, and nothing
    # dispatches on either type.
    from ._tribunal import Advocate, Judge

#: The two retry budgets `enbanc` sets on every agent it builds, and they are independent:
#: `tools` absorbs a timed-out tool and is counted per tool name, `output` guards the
#: `Ruling | Continuance` contract and an exhibit's citation. Neither is configurable through
#: `enbanc` — the `tools` half is overridable per tool with `Tool(fn, max_retries=...)`, where
#: `docs/decisions/0020-tool-timeouts-ride-on-the-tool.md` already put the timeout. See
#: `docs/decisions/0030-the-retry-budgets.md`.
RETRIES: Final[AgentRetries] = {"tools": 3, "output": 2}

#: One filing shape an agent may emit, for the output-function helper below. Bound to
#: `BaseModel` rather than to a filing union, because what the helper needs is only that
#: PydanticAI can derive a schema from it.
_FilingT = TypeVar("_FilingT", bound=BaseModel)

_Emitted = TypeAliasType(
    "_Emitted",
    _Argument[VerdictT]
    | Concession[VerdictT]
    | _Response[VerdictT]
    | _Continuance[VerdictT]
    | Ruling[VerdictT],
    type_params=(VerdictT,),
)
"""What a participant may emit — the private shapes beside the public ones.

The emit side of `_filings.py`'s pairing: five shapes, three of them private, each converted
into its public counterpart by the clerk. It is local to this module because nothing outside
the orchestrator ever holds a filing before the clerk has converted it, and it is a
`TypeAliasType` for the reason `Filing` is: a plain alias over Pydantic generics
parameterized by a bare `TypeVar` collapses and loses its parameters.
"""


def _filing_output(
    filing_type: type[_FilingT], check: Callable[[_FilingT], None]
) -> Callable[[_FilingT], _FilingT]:
    """An output function over one filing type, carrying the check it may retry on.

    PydanticAI takes an output function's tool name, description and JSON schema from its
    single **parameter**, so this is indistinguishable on the wire from handing `filing_type`
    over as the output type directly — and it is what lets the check ride on the output type
    rather than on the agent, which is what keeps a per-run `output_type` legal.

    Two things about it are load-bearing and neither is guessable:

    * **The annotation is assigned rather than written.** A literal `_Argument[VerdictT]`
      annotation is evaluated at runtime and collapses to the origin class, because Pydantic
      returns it for a bare `TypeVar` — and an unparameterized filing puts `enum: []` in the
      schema, so no verdict the caller declared is a valid answer and every run exhausts the
      output budget. The caller resolves `filing_type` from the tribunal's own enum, and this
      is how that reaches the schema.
    * **There is no docstring on the inner function.** PydanticAI uses one as the output
      tool's *description*, which would be prompt text `docs/design/prompting.md` does not own
      and `Transcript.procedure` would not version. Without one the model reads PydanticAI's
      own generic sentence, exactly as it would for a bare model output type.
    """

    def file(filing: _FilingT) -> _FilingT:
        check(filing)
        return filing

    file.__annotations__ = {"filing": filing_type, "return": filing_type}
    return file


def _addressed(
    continuance: Continuance[VerdictT],
) -> dict[VerdictT, list[Interrogatory[VerdictT]]]:
    """The advocates a continuance names, each with its questions in the order to answer them.

    Within one advocate's list the order is emission order, which is id order, which is
    `docs/decisions/0027-an-advocate-answers-its-interrogatories-in-order.md`'s answering
    order — three names for one sequence, because the ids were stamped from it. The order of
    the *keys* is first-addressed, and decides only which task is started first.

    Never empty: `_Continuance.interrogatories` carries `min_length=1`
    (`docs/decisions/0036-a-continuance-carries-at-least-one-interrogatory.md`), so the
    zero-task round is unreachable rather than tolerated.
    """
    addressed: dict[VerdictT, list[Interrogatory[VerdictT]]] = {}
    for interrogatory in continuance.interrogatories:
        addressed.setdefault(interrogatory.to, []).append(interrogatory)
    return addressed


@dataclass(slots=True)
class _Filed(Generic[VerdictT]):
    """One filing on its way to the clerk, and the acknowledgment coming back.

    `done` is what makes an advocate's next run wait for the record to hold its last one —
    `docs/decisions/0027-an-advocate-answers-its-interrogatories-in-order.md` needs it
    independently of the clerk's ordering promise. `entry` is the stamped result, written
    before `done` is set: the task that filed needs the *public* entry for its own snapshot
    extension, and reading `transcript.entries[-1]` after the wait would be a race a
    concurrent sibling wins.

    `round` shadows the builtin deliberately. It is `Entry.round`'s word for the thing, the
    builtin is not used in this module, and renaming it would make the field say something
    other than what the record says.
    """

    filing: _Emitted[VerdictT]
    round: int
    done: anyio.Event
    entry: Entry[VerdictT] | None = None


@dataclass(slots=True)
class _Unheard(Generic[VerdictT]):
    """The one slot a round's first failure is recorded in.

    **Singular because only one is ever filled**, not because `enbanc` picked one out of an
    `ExceptionGroup` — `docs/decisions/0012-a-failure-cancels-the-round.md`'s guarantee held
    structurally. A task fills it only when it is empty, and cancels the round in the same
    step with no `await` between, so no sibling runs in between to compete for it.
    """

    participant: Participant[VerdictT] | None = None
    exc: Exception | None = None


class Proceeding(Generic[VerdictT]):
    """The live handle: the record as it is written, and the hearing once there is one.

        async with tribunal.hear_stream(case) as proceeding:
            async for entry in proceeding:
                print(f"round {entry.round}: {entry.filing.kind}")

        hearing = proceeding.hearing

    **What it yields is the record.** Each value is the `Entry` appended to the transcript at
    that moment — the same object, in filing order, and nothing else. There are no lifecycle
    events, no partial filings, and no token deltas: a viewer that saw something the
    transcript does not contain would be watching a second channel
    (`docs/decisions/0010-streaming-yields-the-record.md`).

    **A handle, not a record**, which is why it is not a `BaseModel`. It holds no fact of its
    own — `transcript` and `hearing` are views of things that exist anyway — it is never
    serialized, and it never appears on a result.

    **The record moves at the consumer's pace.** Each step of the iteration asks the clerk
    for the next entry before receiving it, and the clerk appends nothing until asked — so the
    entry in hand stays `transcript[-1]` for as long as the loop body runs, `await`s included
    (`docs/decisions/0041-the-clerk-files-when-the-consumer-asks.md`).

    **Abandoning is allowed.** Break out of the loop, or raise from it, and the block exits:
    the in-flight runs are cancelled, `transcript` holds every entry the consumer received and
    nothing it did not, and `hearing` raises `ProceedingUnfinished`. A cancel from *outside*
    the loop can land while the consumer is asking, and may then leave one entry it never
    received — the one accepted gap.
    """

    def __init__(
        self,
        orchestrator: "_Orchestrator[VerdictT]",
        entries: MemoryObjectReceiveStream[Entry[VerdictT]],
        ready: MemoryObjectSendStream[None],
    ) -> None:
        self._orchestrator = orchestrator
        self._entries = entries
        self._ready = ready
        #: The same object the orchestrator appends to, not a copy: the entry just yielded is
        #: its last.
        self.transcript = orchestrator.transcript

    def __aiter__(self) -> AsyncIterator[Entry[VerdictT]]:
        return self

    async def __anext__(self) -> Entry[VerdictT]:
        """Ask for the next entry, then take it.

        Asking first is what parks this task in `receive()` while the clerk appends, so no
        loop body runs between the append and the send. The proceeding ends in one of two
        ways from here: the clerk has exited and closed `ready`, which breaks the ask, or
        `run` has closed `out`, which ends the stream. Both are the end of iteration, and by
        either one the hearing or the failure is already bound.
        """
        try:
            await self._ready.send(None)
            return await self._entries.receive()
        except (anyio.BrokenResourceError, anyio.EndOfStream):
            raise StopAsyncIteration from None

    @property
    def hearing(self) -> Hearing[VerdictT]:
        """The `Hearing` `hear()` would have returned — or the reason there is none.

        A proceeding that *died* re-raises its own `ProceedingFailed` — the same object that
        came out of the `async with` — rather than the blander `ProceedingUnfinished`, so the
        reason is never downgraded. `ProceedingUnfinished` is for a proceeding still running
        and for one the caller walked away from.
        """
        failure = self._orchestrator.failure
        if failure is not None:
            raise failure
        hearing = self._orchestrator.hearing
        if hearing is None:
            raise ProceedingUnfinished(
                "this proceeding has not produced a hearing: it is still running, or the "
                "caller stopped consuming it"
            )
        return hearing


@dataclass(kw_only=True)
class _Orchestrator(Generic[VerdictT]):
    """Everything one proceeding owns, and the loop that spends it.

    Constructed by `proceed()` from the pieces a `Tribunal` holds. The dicts below are
    `execution.md`'s piece 1 — the history, the `since` cursor, the usage and tool-cost
    accumulators, and the per-advocate ledgering toolsets — and all are discarded with this
    object.
    """

    question: str
    statute: Statute
    case: Case
    #: The enum *class*, as `Tribunal` holds it — not a list of members. The output types
    #: below are parameterized with it at runtime, and that is what puts the verdict values in
    #: the JSON schema a model reads (see `_filing_output`).
    verdicts: type[VerdictT]
    judge: "Judge"
    advocates: Mapping[VerdictT, "Advocate"]
    model: Model
    max_rounds: int
    #: Checked between rounds against the sum of the per-participant accumulators, never
    #: inside one — see `_budget_spent`. A proceeding that rules in round 1 reaches no
    #: boundary, so this is never read for it.
    budget: UsageLimits | None = None
    max_concurrency: AnyConcurrencyLimit = None

    transcript: Transcript[VerdictT] = field(init=False)
    history: dict[Participant[VerdictT], list[ModelMessage]] = field(
        init=False, default_factory=dict
    )
    since: dict[Participant[VerdictT], int] = field(init=False, default_factory=dict)
    usage_by_participant: dict[Participant[VerdictT], RunUsage] = field(
        init=False, default_factory=dict
    )
    #: What each advocate's tool calls cost, minted at `Decimal("0")` beside its `RunUsage`
    #: and charged by its `Ledgering`, which holds this same dict — see `docs/design/cost.md`.
    tool_cost_by_advocate: dict[VerdictT, Decimal] = field(init=False, default_factory=dict)
    ledgerings: dict[VerdictT, Ledgering[VerdictT]] = field(init=False, default_factory=dict)
    advocate_agents: dict[VerdictT, Agent[None, "_Argument[VerdictT] | Concession[VerdictT]"]] = (
        field(init=False, default_factory=dict)
    )
    judge_agent: Agent[None, "Ruling[VerdictT] | _Continuance[VerdictT]"] = field(init=False)
    #: Normalized once and handed to every advocate agent, so the fan-out shares one budget of
    #: slots. `None` when the caller set no ceiling.
    limiter: AbstractConcurrencyLimiter | None = field(init=False, default=None)
    hearing: Hearing[VerdictT] | None = field(init=False, default=None)
    #: The participant that could not be heard, once one could not. Bound where `hearing`
    #: would have been, and raised by `proceed()` only after every task group has exited.
    failure: "ProceedingFailed[VerdictT] | None" = field(init=False, default=None)
    rounds: int = field(init=False, default=0)

    def __post_init__(self) -> None:
        # The transcript first, and the toolsets after it. Pydantic *copies* a list field at
        # construction, so a `Ledgering` handed a list that is later passed to
        # `Transcript(ledger=...)` writes into an orphan and the record comes back empty from
        # a proceeding that retrieved plenty — with nothing raising. Passing
        # `transcript.ledger` is the one spelling that satisfies `0016`'s ownership
        # constraint, and this order is what makes it available.
        self.transcript = Transcript[VerdictT](
            question=self.question,
            statute=self.statute,
            case=self.case,
            verdicts=list(self.verdicts),
            max_rounds=self.max_rounds,
            guidance=self._guidance(),
            procedure=PROCEDURE,
        )
        # Normalized once and shared by every advocate agent. `max_concurrency` is an
        # `Agent.__init__` parameter rather than a `run()` argument, so the alternative would
        # be one limiter per advocate — which is no limit at all across the fan-out. The judge
        # is never given one: it runs alone.
        self.limiter = normalize_to_limiter(self.max_concurrency)
        self.since = dict.fromkeys(self._participants(), 0)
        for verdict, advocate in self.advocates.items():
            self.ledgerings[verdict] = self._ledgering(verdict, advocate)
            self.advocate_agents[verdict] = self._advocate_agent(verdict, advocate)
        self.judge_agent = self._judge_agent()

    def _participants(self) -> list[Participant[VerdictT]]:
        """The judge first, then the bench in declaration order."""
        return [JUDGE, *self.advocates]

    def _guidance(self) -> dict[Participant[VerdictT], str]:
        """Who was steered, keyed on `guidance is not None`.

        The same predicate `instruction_parts` emits the guidance part on, so the record and
        the prompt agree about who was steered and an `Advocate(guidance="")` is recorded as
        steered because it was. See
        `docs/decisions/0025-the-record-includes-what-steered-it.md`.
        """
        steered: dict[Participant[VerdictT], str] = {}
        if self.judge.guidance is not None:
            steered[JUDGE] = self.judge.guidance
        for verdict, advocate in self.advocates.items():
            if advocate.guidance is not None:
                steered[verdict] = advocate.guidance
        return steered

    def _ledgering(self, verdict: VerdictT, advocate: "Advocate") -> Ledgering[VerdictT]:
        """One wrapper over one combined toolset, per advocate, living the whole proceeding.

        Routing everything through one wrapper is what makes *intercepts every call* true of
        an MCP server as well as of a plain function. A toolset may also be the **callable**
        form PydanticAI accepts — a function resolved per run — and handing one straight to
        the agent would put its calls outside the wrapper, so it is wrapped in the
        `DynamicToolset` the agent would have wrapped it in itself.
        """
        return Ledgering[VerdictT](
            wrapped=CombinedToolset[None](
                [
                    FunctionToolset[None](tools=advocate.tools),
                    *(
                        toolset
                        if isinstance(toolset, AbstractToolset)
                        else DynamicToolset[None](toolset_func=toolset)
                        for toolset in advocate.toolsets
                    ),
                ]
            ),
            advocate=verdict,
            ledger=self.transcript.ledger,
            failures=self.transcript.failures,
            tool_costs=self.tool_cost_by_advocate,
        )

    def _advocate_agent(
        self, verdict: VerdictT, advocate: "Advocate"
    ) -> Agent[None, "_Argument[VerdictT] | Concession[VerdictT]"]:
        """The advocate's agent, carrying its citation check on its output type.

        **Round 1's shape** — an argument, or a concession. From round 2 the response shape
        is a per-run `output_type` on this same agent (`_response_output`), which is exactly
        what carrying the citation check on the output type keeps legal.

        **Both output types are parameterized from the tribunal's own enum.** `Concession` is
        subscripted with `self.verdicts` rather than with `VerdictT` for the reason
        `_filing_output` gives: a bare `TypeVar` collapses to the origin class, and the
        advocate would be shown `enum: []` where its own verdict should be.
        """
        ledgering = self.ledgerings[verdict]

        return Agent(
            advocate.model or self.model,
            output_type=[
                _filing_output(_Argument[self.verdicts], ledgering.check_citations),
                Concession[self.verdicts],
            ],
            instructions=instruction_parts(
                question=self.question,
                statute=self.statute,
                verdicts=list(self.verdicts),
                advocate=verdict,
                guidance=advocate.guidance,
            ),
            toolsets=[ledgering],
            # Forced: `Agent.__init__` declares `deps_type: type[AgentDepsT] = object` while
            # also solving `AgentDepsT` from `toolsets`, so a toolset typed
            # `AbstractToolset[None]` against that default is a type error about a value
            # neither call site wrote. The judge carries it too, so both read the same way.
            deps_type=type(None),
            retries=RETRIES,
            max_concurrency=self.limiter,
        )

    def _judge_agent(self) -> Agent[None, "Ruling[VerdictT] | _Continuance[VerdictT]"]:
        """The judge's agent: no tools, no toolsets, no concurrency slot.

        `advocate=None` is how `instruction_parts` spells *seated for no verdict* — the judge
        gets no assignment part, and learns the verdict set from `Ruling.verdict`'s own JSON
        schema. Its output pair is public `Ruling` and private `_Continuance`, because a
        continuance's ids are stamped by the tribunal and are not the judge's to write.
        """
        return Agent(
            self.judge.model or self.model,
            output_type=[Ruling[self.verdicts], _Continuance[self.verdicts]],
            instructions=instruction_parts(
                question=self.question,
                statute=self.statute,
                verdicts=list(self.verdicts),
                advocate=None,
                guidance=self.judge.guidance,
            ),
            deps_type=type(None),
            retries=RETRIES,
        )

    def _response_output(
        self, verdict: VerdictT, interrogatory: Interrogatory[VerdictT]
    ) -> Callable[..., _Response[VerdictT]]:
        """The output type for one round-2+ run: the advocate's answer, and nothing it cannot know.

        **The model is asked for `answer`, `exhibits` and `confidence` alone.** PydanticAI
        shapes an output function's tool from its *parameters*, so these three are the whole
        schema the advocate is shown; `advocate` and `answering` are filled from the dispatch.
        Handing over `_Response` itself would put `answering` in the schema as a required
        field, and whatever the model wrote there would be what the record kept — a response
        citing a question nobody asked, which is the state
        `docs/decisions/0015-interrogatory-ids-are-stamped-on-filing.md` exists to make
        unreachable. See `docs/decisions/0039-a-response-is-asked-for-its-answer-alone.md`.

        The cost is that the wire shape is this signature rather than `_Response`, so a field
        added there reaches the model only if it is added here too — `confidence` is, with its
        bounds restated on the parameter so a value outside them is caught as the arguments are
        validated, before `respond` runs. It is keyword-only so that it stays last in the
        schema, as it is on `_Response`: the model writes its answer before it scores it.

        `_Response` is resolved from the tribunal's enum, for the reason `_filing_output`
        gives. The citation check runs on the built response, inside the output function, so a
        miscited id is still a `ModelRetry` against the **`output`** budget.
        """
        response_type = _Response[self.verdicts]
        check = self.ledgerings[verdict].check_citations

        # No docstring, deliberately: PydanticAI would send one to the model as the output
        # tool's description, which is prompt text `docs/design/prompting.md` does not own.
        def respond(
            answer: str,
            exhibits: Sequence[_Exhibit] = (),
            *,
            confidence: Annotated[float, Field(ge=0, le=1)],
        ) -> _Response[VerdictT]:
            response = response_type(
                advocate=verdict,
                answering=interrogatory.id,
                answer=answer,
                exhibits=list(exhibits),
                confidence=confidence,
            )
            check(response)
            return response

        return respond

    def _usage(self, participant: Participant[VerdictT]) -> RunUsage:
        """This participant's accumulator, minted the first time it is dispatched.

        Minted at dispatch rather than up front, because **absence means never dispatched**
        (`docs/design/api.md`) — a pre-populated dict would put a judge row of zeroes on a
        `ProceedingFailed` from round 1 and make that absence unreadable. The object is the
        proceeding's from then on and is mutated in place by every run the participant makes,
        so a run that dies or is cancelled still leaves what it spent
        (`docs/decisions/0028-usage-accumulates-per-participant.md`).
        """
        return self.usage_by_participant.setdefault(participant, RunUsage())

    def _dispatched(self, verdict: VerdictT) -> None:
        """Mint an advocate's two accumulators, its `RunUsage` and its tool cost, as one event.

        Both follow the same rule — *has a key* and *was dispatched* are the same fact — so
        both are minted here, before the advocate's task is started
        (`docs/decisions/0045-tool-cost-is-reported-beside-usage.md`).
        """
        self._usage(verdict)
        self.tool_cost_by_advocate.setdefault(verdict, Decimal(0))

    def _snapshot(self) -> Transcript[VerdictT]:
        """The record as it stands, frozen for one turn's rendering.

        A `Transcript` rather than a list, because `render()` takes one type; a
        `model_copy(update=...)` rather than a validated rebuild, because the copy differs
        from the transcript only in which entries it holds. `since` selects *which rounds*
        render; the snapshot decides *which filings of those rounds exist to select from*.
        """
        return self.transcript.model_copy(update={"entries": list(self.transcript.entries)})

    async def run(
        self,
        out: MemoryObjectSendStream[Entry[VerdictT]],
        ready: MemoryObjectReceiveStream[None],
    ) -> None:
        """One proceeding, start to finish: the clerk, and the round loop.

        The clerk runs for as long as the inbox is open, so closing the send end is what ends
        it — and the task group below is what makes the two lifetimes one. `out` is closed
        **after** the hearing or the failure is bound, which is what lets a consumer read
        `proceeding.hearing` the moment its `async for` ends.

        **A failure is held here, not raised.** anyio groups an exception raised anywhere in a
        task group's body, even one no child raised, so a `ProceedingFailed` that left this
        group would reach the caller wrapped. `proceed()` raises it once every group has
        exited. See `docs/design/execution.md` ("The round's task group").
        """
        inbox_send, inbox_receive = anyio.create_memory_object_stream[_Filed[VerdictT]](0)
        async with anyio.create_task_group() as tg:
            tg.start_soon(self._clerk, inbox_receive, ready, out)
            async with inbox_send:
                try:
                    outcome = await self._loop(inbox_send)
                except ProceedingFailed as failed:
                    self.failure = failed
                else:
                    # Bound here rather than after the group. `_deliberate` returns only once
                    # the clerk has appended *and* delivered the last filing — so the record
                    # is complete at this line, and a consumer that reads
                    # `proceeding.hearing` the moment its iteration ends finds one. An
                    # `Undecided` is filed by nobody, so it needs no acknowledgment.
                    self.hearing = Hearing[VerdictT](
                        outcome=outcome,
                        transcript=self.transcript,
                        usage_by_participant=self.usage_by_participant,
                        tool_cost_by_advocate=self.tool_cost_by_advocate,
                        rounds=self.rounds,
                    )
        await out.aclose()

    async def _loop(self, inbox: MemoryObjectSendStream[_Filed[VerdictT]]) -> Outcome[VerdictT]:
        """`docs/design/execution.md`'s loop, almost literally.

        A round, a deliberation, and then three tests in a fixed order: a ruling ends it;
        `max_rounds` spent ends it; the budget spent ends it. `max_rounds` is tested before
        the budget, so a proceeding that hit both is recorded as having run out of rounds —
        the limit every tribunal has, and the one that needs no measurement to establish.
        There is no budget check before round 1: nothing has been spent, and a proceeding
        always runs at least one round.

        **Round *N*+1 is dispatched from the record.** `_deliberate` returns the public
        `Continuance` the clerk stamped, so the ids an advocate is asked to answer are the
        transcript's own objects rather than a second spelling of them. The base snapshot for
        the next round is taken at the same moment — the continuance filed, nothing in flight,
        and the clerk the only writer — which is exactly *the transcript as the continuance
        closed round N−1*.
        """
        round = 1
        addressed: dict[VerdictT, list[Interrogatory[VerdictT]]] | None = None
        base: Transcript[VerdictT] | None = None
        while True:
            await self._round(round, addressed, base, inbox)
            deliberation = await self._deliberate(round, inbox)
            if isinstance(deliberation, Ruling):
                return deliberation
            # `>=` rather than `==`: `Tribunal(...)` does not validate `max_rounds`, and with
            # `==` a tribunal built with 0 would never stop. This way it runs one round — a
            # proceeding always runs at least one — exactly as a zero budget does, and is
            # identical to `==` for every `max_rounds` of 1 or more.
            if round >= self.max_rounds:
                return Undecided(reason="rounds")
            # Round 1's is the first boundary whenever there is one at all: the check runs
            # only after a continuance with rounds remaining.
            if self._budget_spent(first=round == 1):
                return Undecided(reason="budget")
            base = self._snapshot()
            addressed = _addressed(deliberation)
            round += 1

    async def _clerk(
        self,
        inbox: MemoryObjectReceiveStream[_Filed[VerdictT]],
        ready: MemoryObjectReceiveStream[None],
        out: MemoryObjectSendStream[Entry[VerdictT]],
    ) -> None:
        """One coroutine owns the transcript. Everything else asks it to file.

        This exists to make one sentence true by construction:
        `docs/decisions/0010-streaming-yields-the-record.md` promises that *the entry just
        received is the last entry of `proceeding.transcript`*. If each task appended and then
        sent, a sibling could append between the two and a consumer would receive entry 5
        while `transcript[-1]` was entry 6 — the live view and the record disagreeing about a
        proceeding whose whole product is that they do not. With a single owner there is no
        interleaving to reason about: appending, sending and acknowledging are one
        uninterrupted sequence in one task.

        **The sequence starts only once a consumer has asked.** A single owner is not the
        whole sentence: a clerk that appended and then blocked on its send would append entry
        6 while a consumer `await`ing inside its loop was still holding entry 5. So the clerk
        takes a token from `ready` first — `Proceeding.__anext__` sends one before it
        receives — and the consumer is parked in `receive()` by the time the record changes.
        `filed_at` is read after the token, so it is the moment the record changed. See
        `docs/decisions/0041-the-clerk-files-when-the-consumer-asks.md`.

        **Both private-to-public conversions happen here**, at the filing seam, because every
        field whose correctness the record depends on is filled by the tribunal at the moment
        a filing enters the record — the same principle as the `Entry` envelope around it.
        """
        async with inbox, ready:
            async for filed in inbox:
                await ready.receive()
                entry = Entry[VerdictT](
                    round=filed.round,
                    filed_at=datetime.now(UTC),
                    filing=self._public(filed.filing, round=filed.round),
                )
                self.transcript.entries.append(entry)
                await out.send(entry)
                filed.entry = entry
                filed.done.set()

    def _public(self, filing: _Emitted[VerdictT], *, round: int) -> Filing[VerdictT]:
        """The filing as it enters the record.

        A `Concession` and a `Ruling` carry nothing stamped and pass through as themselves —
        which is also why neither has a private counterpart. An `_Argument`'s and a
        `_Response`'s exhibits are bare ids and excerpts, and become public `Exhibit`s
        resolved against the ledger; a `_Response` already carries `advocate` and `answering`
        from the dispatch, so the rest of it is a field copy.

        **A `_Continuance`'s questions gain their ids here**, `r{round}-q{n}` with `n`
        numbered from 1 in the order the judge emitted them. The round prefix carries
        uniqueness, so numbering restarts each round. Nothing the judge wrote is altered —
        `to` and `question` are copied verbatim and the id is added beside them
        (`docs/decisions/0015-interrogatory-ids-are-stamped-on-filing.md`).
        """
        if isinstance(filing, _Argument):
            return Argument[VerdictT](
                advocate=filing.advocate,
                claim=filing.claim,
                exhibits=self._stamp(filing.advocate, filing.exhibits),
                confidence=filing.confidence,
            )
        if isinstance(filing, _Response):
            return Response[VerdictT](
                advocate=filing.advocate,
                answering=filing.answering,
                answer=filing.answer,
                exhibits=self._stamp(filing.advocate, filing.exhibits),
                confidence=filing.confidence,
            )
        if isinstance(filing, _Continuance):
            return Continuance[VerdictT](
                interrogatories=[
                    Interrogatory[VerdictT](
                        id=f"r{round}-q{n}", to=interrogatory.to, question=interrogatory.question
                    )
                    for n, interrogatory in enumerate(filing.interrogatories, start=1)
                ]
            )
        return filing

    def _stamp(self, advocate: VerdictT, exhibits: Sequence[_Exhibit]) -> list[Exhibit]:
        """Resolve each cited id against the ledger, and stamp what the advocate cannot write.

        The join key is `(advocate, id)` — ids are numbered within an advocate, so `APPROVE`'s
        `s1` and `DENY`'s `s1` are different retrievals — and the advocate comes from the
        enclosing filing, never from the exhibit. `content` stays the advocate's excerpt while
        `tool`, `reference` and `label` come from the row: the two contents are different
        facts about one source, and reading them side by side is how a misquote is caught.

        **A miss is an `AssertionError`.** By the time a filing reaches the clerk the output
        function has already rejected every id this advocate was not issued, so an
        unresolvable one here is a bug in `enbanc` rather than a model behaving badly.
        """
        rows = {(row.advocate, row.id): row for row in self.transcript.ledger}
        stamped: list[Exhibit] = []
        for exhibit in exhibits:
            row = rows.get((advocate, exhibit.source))
            if row is None:
                raise AssertionError(
                    f"{advocate}'s exhibit cites {exhibit.source!r}, which is not in the "
                    f"ledger — citation validation should have rejected it"
                )
            stamped.append(
                Exhibit(
                    source=exhibit.source,
                    tool=row.tool,
                    reference=row.reference,
                    content=exhibit.content,
                    label=row.label,
                )
            )
        return stamped

    async def _round(
        self,
        round: int,
        addressed: Mapping[VerdictT, Sequence[Interrogatory[VerdictT]]] | None,
        base: Transcript[VerdictT] | None,
        inbox: MemoryObjectSendStream[_Filed[VerdictT]],
    ) -> None:
        """One task per addressed advocate. Round 1 addresses the whole bench.

        Later rounds address whoever the continuance named, and every one of their tasks is
        handed the **same** base snapshot. An advocate's own questions are a queue inside its
        task rather than tasks of their own
        (`docs/decisions/0027-an-advocate-answers-its-interrogatories-in-order.md`), so the
        fan-out is across advocates and nothing else. A conceded advocate is not filtered
        out: it stays addressable
        (`docs/decisions/0037-a-conceded-advocate-stays-addressable.md`).

        **The first failure cancels the round.** Every task runs inside `_heard`, which records
        a failure into one slot and cancels its siblings where they stand, so the group exits
        cleanly and this raises `ProceedingFailed` *after* it — naming the one participant the
        slot holds, with its error as `__cause__`
        (`docs/decisions/0012-a-failure-cancels-the-round.md`).

        **Usage and tool cost are minted at dispatch**, before the task is started rather than
        inside it, so *dispatched* and *has a key* are one event however soon a sibling's
        failure cancels the task (`docs/decisions/0028-usage-accumulates-per-participant.md`).
        """
        first = _Unheard[VerdictT]()
        async with anyio.create_task_group() as tg:
            if addressed is None or base is None:
                for verdict in self.advocates:
                    self._dispatched(verdict)
                    start = partial(self._argue, verdict, round, inbox)
                    tg.start_soon(self._heard, first, tg.cancel_scope, verdict, start)
            else:
                for verdict, questions in addressed.items():
                    self._dispatched(verdict)
                    start = partial(self._answer, verdict, questions, round, base, inbox)
                    tg.start_soon(self._heard, first, tg.cancel_scope, verdict, start)
        if first.participant is not None:
            raise self._failed(first.participant, round) from first.exc

    async def _heard(
        self,
        first: _Unheard[VerdictT],
        scope: CancelScope,
        participant: VerdictT,
        start: Callable[[], Awaitable[None]],
    ) -> None:
        """One advocate's task, guarded: a failure is recorded and cancels the round.

        **`except Exception`, not `BaseException`**
        (`docs/decisions/0040-a-participant-failure-is-an-exception.md`). Cancellation,
        `KeyboardInterrupt` and `SystemExit` are none of them something a participant did, and
        all pass through untouched. The cancelled-exception arm decides nothing under that —
        anyio's cancellation is a `BaseException` — and stays first as the statement that a
        cancel is never a failure: a peer failed, or the caller left.

        The slot is filled before the scope is cancelled, with no `await` between the two, so
        no sibling runs in between to compete for it.
        """
        try:
            await start()
        except anyio.get_cancelled_exc_class():
            raise
        except Exception as e:
            if first.participant is None:
                first.participant, first.exc = participant, e
            scope.cancel()

    def _failed(self, participant: Participant[VerdictT], round: int) -> ProceedingFailed[VerdictT]:
        """The failure, carrying the record as it stood.

        The live transcript and usage dict rather than copies: nothing writes to either once
        the failing round has stopped, and `e.transcript is proceeding.transcript` is what
        `docs/design/outcomes.md` § 6 shows — the same entries, not equal ones.
        """
        return ProceedingFailed[VerdictT](
            participant=participant,
            round=round,
            transcript=self.transcript,
            usage_by_participant=self.usage_by_participant,
            tool_cost_by_advocate=self.tool_cost_by_advocate,
        )

    async def _argue(
        self, verdict: VerdictT, round: int, inbox: MemoryObjectSendStream[_Filed[VerdictT]]
    ) -> None:
        """One advocate's round-1 turn: the case, and nothing else.

        **No snapshot and no history.** An advocate arguing blind was shown nothing, which is
        `docs/decisions/0023-advocates-argue-blind-and-rebut-informed.md` as a missing
        argument rather than as a filter, and its first run has no conversation to carry. For
        the same reason round 1 does not advance `since`: filing and being shown are different
        events.
        """
        ledgering = self.ledgerings[verdict]
        ledgering.round = round
        result = await self.advocate_agents[verdict].run(
            argument_turn(self.case, verdict),
            message_history=self.history.get(verdict),
            usage=self._usage(verdict),
        )
        self.history[verdict] = result.all_messages()
        await self._file(result.output, round=round, inbox=inbox)

    async def _answer(
        self,
        verdict: VerdictT,
        questions: Sequence[Interrogatory[VerdictT]],
        round: int,
        base: Transcript[VerdictT],
        inbox: MemoryObjectSendStream[_Filed[VerdictT]],
    ) -> None:
        """One advocate's round-2+ turn: its questions, in id order, one run each.

        **The snapshot is constructed, not sliced.** Every run starts from the round's base —
        the transcript as the continuance closed the previous round — plus this advocate's
        own responses already filed in this round, appended from the `Entry` each
        acknowledgment carries back. Nothing else from the round is ever in it: a peer's
        response may already be in the live transcript, and it is in no snapshot here.
        Reading `transcript.entries[-1]` after the wait instead would be a race a concurrent
        sibling wins, and the entry it wins with is exactly the one that must stay out. See
        `docs/design/execution.md` ("A snapshot is constructed, not sliced") — run 7.

        **`since` advances once per run, after it returns, to the last round it was shown** —
        the round of the snapshot's last entry, not the round being run. A first run of round
        *N* is shown the base, which ends on round *N*−1's continuance, so `since` becomes
        *N*−1; the next run's snapshot then ends on the response just filed, so it renders
        that response alone, in its stamped form, and `since` becomes *N*. Setting it to *N*
        after the first run would render that next run an empty delta — and a round-3 turn
        none of round 2. A run that dies writes neither `since` nor history.

        **Each run files before the next is dispatched**, because `_file` returns only once the
        clerk has appended and delivered. That is what keeps an advocate's tool calls
        sequential across its whole proceeding, which is the premise its deterministic ledger
        ids rest on.
        """
        ledgering = self.ledgerings[verdict]
        ledgering.round = round
        entries = list(base.entries)
        for interrogatory in questions:
            # A fresh list per run, so a snapshot is a value rather than a view of a list this
            # task is still appending to.
            snapshot = base.model_copy(update={"entries": [*entries]})
            result = await self.advocate_agents[verdict].run(
                response_turn(
                    snapshot,
                    advocate=verdict,
                    since=self.since[verdict],
                    round=round,
                    interrogatory=interrogatory,
                ),
                output_type=self._response_output(verdict, interrogatory),
                message_history=self.history.get(verdict),
                usage=self._usage(verdict),
            )
            self.history[verdict] = result.all_messages()
            self.since[verdict] = snapshot.entries[-1].round
            entries.append(await self._file(result.output, round=round, inbox=inbox))

    async def _deliberate(
        self, deliberation: int, inbox: MemoryObjectSendStream[_Filed[VerdictT]]
    ) -> Ruling[VerdictT] | Continuance[VerdictT]:
        """The judge reads what was filed since it last looked, and rules or asks.

        Returns the **public** filing, read off the entry the clerk acknowledged. A `Ruling`
        passes through unconverted, so the outcome is the very object in
        `transcript[-1].filing` — a pointer, not a copy. A `Continuance` comes back stamped,
        so the round it starts is dispatched from the record's own ids.

        **The judge runs alone, so its guard has no slot.** The same two arms as `_heard`, and
        the general one raises directly: there is no sibling to cancel and no group to keep
        clean. A judge whose output will not validate arrives here too, as
        `UnexpectedModelBehavior` once the `output` budget is spent.
        """
        snapshot = self._snapshot()
        try:
            result = await self.judge_agent.run(
                deliberation_turn(
                    snapshot,
                    since=self.since[JUDGE],
                    deliberation=deliberation,
                    max_rounds=self.max_rounds,
                ),
                message_history=self.history.get(JUDGE),
                usage=self._usage(JUDGE),
            )
        except anyio.get_cancelled_exc_class():
            raise
        except Exception as e:
            raise self._failed(JUDGE, deliberation) from e
        self.history[JUDGE] = result.all_messages()
        self.since[JUDGE] = deliberation
        self.rounds = deliberation
        entry = await self._file(result.output, round=deliberation, inbox=inbox)
        filed = entry.filing
        if not isinstance(filed, Ruling | Continuance):  # pragma: no cover
            # Unreachable: the judge's output type is `Ruling | _Continuance`, and the clerk
            # converts the second into a `Continuance`.
            raise AssertionError(f"the judge filed a {type(filed).__name__}")
        return filed

    def _budget_spent(self, *, first: bool) -> bool:
        """Whether the caller's budget has been reached, checked at a round boundary.

        Against the sum of the per-participant accumulators, with
        `docs/decisions/0024-a-budget-stops-the-proceeding-between-rounds.md`'s three
        checkers. **`UsageLimitExceeded` is the stop signal**, caught here and turned into
        `Undecided(reason='budget')` by the loop — a budget is an envelope the caller
        declared, so reaching it is an ordinary end. The same class raised from *inside* a run
        is PydanticAI's own per-run request ceiling, and is not caught here: that is a
        participant that could not be heard, and surfaces as `ProceedingFailed`.

        `check_before_request` compares requests with `>=` — *the next request would
        exceed* — which is the right reading at a boundary: a total that has reached
        `request_limit` would cross it with the next round's first request. So a ceiling of
        zero gets one round. The two per-request fields are read by none of these checkers,
        and so are ignored without a line saying so.

        **`check_cost` runs only at the first boundary**, and only for its warning: an
        unpriceable model makes `cost_limit` enforce nothing of the model spend, which a caller
        needs to hear once, not once per round. `check_before_request` applies the cost limit
        itself and never warns.

        **The cost compared is the model cost plus the tool cost**
        (`docs/decisions/0046-a-budget-counts-tool-spend.md`): an unpriced model counts as zero
        there, so the limit enforces the floor it can see rather than nothing. The warning
        reads the model total *before* the tool cost is added, so priced tools never hide an
        unpriced model. With no tool spend the total is the model total, `None` included.
        """
        if self.budget is None:
            return False
        models = sum(self.usage_by_participant.values(), RunUsage())
        tools = tool_cost_of(self.tool_cost_by_advocate)
        total = replace(models, cost=(models.cost or Decimal(0)) + tools) if tools else models
        try:
            if first:
                self.budget.check_cost(models, warn_if_cost_unavailable=True)
            self.budget.check_before_request(total)
            self.budget.check_tokens(total)
            self.budget.check_before_tool_call(total)
        except UsageLimitExceeded:
            return True
        return False

    async def _file(
        self,
        filing: _Emitted[VerdictT],
        *,
        round: int,
        inbox: MemoryObjectSendStream[_Filed[VerdictT]],
    ) -> Entry[VerdictT]:
        """Hand one filing to the clerk and wait for the record to hold it."""
        filed = _Filed[VerdictT](filing=filing, round=round, done=anyio.Event())
        await inbox.send(filed)
        await filed.done.wait()
        if filed.entry is None:  # pragma: no cover
            # Unreachable: the clerk writes `entry` before it sets `done`.
            raise AssertionError("the clerk acknowledged a filing without stamping it")
        return filed.entry


@asynccontextmanager
async def proceed(
    *,
    question: str,
    statute: Statute,
    case: Case,
    verdicts: type[VerdictT],
    judge: "Judge",
    advocates: Mapping[VerdictT, "Advocate"],
    model: Model,
    max_rounds: int,
    budget: UsageLimits | None = None,
    max_concurrency: AnyConcurrencyLimit = None,
) -> AsyncGenerator[Proceeding[VerdictT], None]:
    """Run one proceeding, handing back the live record while it runs.

    `Tribunal.hear_stream()` is this with a tribunal's fields unpacked into it, and
    `Tribunal.hear()` is this consumed to exhaustion — so there is one implementation of a
    proceeding and the two entry points cannot come apart.

    **The `finally` is load-bearing.** A consumer that breaks out of the loop leaves the clerk
    waiting for an ask that will never come, and the filers waiting on the clerk; cancelling
    the scope on the way out is what makes `docs/design/api.md`'s *abandoning is allowed* true
    rather than a hang. On the finished path it is a no-op — every task has already returned.

    **Nothing is raised inside the task group**, because anyio groups an exception raised in
    a group's body exactly as it groups a child's. So a `ProceedingFailed` is raised here,
    after the group has exited — out of the `async with`, not the `async for`, which by then
    has simply ended. A consumer's own exception is held past the group for the same reason
    and handed back as itself; it wins over a recorded failure, which `proceeding.hearing`
    still re-raises. Cancellation is not held: anyio does not group it, and an outer scope
    has to see its own.
    """
    orchestrator = _Orchestrator(
        question=question,
        statute=statute,
        case=case,
        verdicts=verdicts,
        judge=judge,
        advocates=advocates,
        model=model,
        max_rounds=max_rounds,
        budget=budget,
        max_concurrency=max_concurrency,
    )
    send, receive = anyio.create_memory_object_stream[Entry[VerdictT]](0)
    # The consumer's ask for the next entry, which the clerk waits on before it appends — see
    # `docs/decisions/0041-the-clerk-files-when-the-consumer-asks.md`.
    ready_send, ready_receive = anyio.create_memory_object_stream[None](0)
    proceeding = Proceeding(orchestrator, receive, ready_send)
    # All four ends are closed on the way out, on every path. A memory object stream collected
    # without being closed warns from `__del__`, and a library that leaves a warning behind in
    # a caller's test suite is a library with a resource leak — the caller's process is the one
    # that reports it.
    left: Exception | None = None
    async with send, receive, ready_send, ready_receive, anyio.create_task_group() as tg:
        tg.start_soon(orchestrator.run, send, ready_receive)
        try:
            yield proceeding
        except anyio.get_cancelled_exc_class():
            raise
        except Exception as e:
            left = e
        finally:
            tg.cancel_scope.cancel()
    if left is not None:
        raise left
    if orchestrator.failure is not None:
        raise orchestrator.failure
