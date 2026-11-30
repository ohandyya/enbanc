"""A returned `ToolReturn` reaches the wrapper unprocessed.

Pins the finding of the same name in `docs/design/execution.md`. A tool that returns
PydanticAI's `ToolReturn` hands `WrapperToolset.call_tool` the object itself, `metadata`
included — PydanticAI unpacks it only after the wrapper returns. That is where
`docs/design/cost.md`'s reported cost is read, and why `enbanc` can ledger `return_value` as it
ledgers a bare return.

The second half is the edge `cost.md` relies on for "a call that never reached the tool is not
charged": a call whose arguments fail validation becomes a retry prompt without
`call_tool` running at all.

If this fails after a `pydantic-ai` bump, the dependency moved and `execution.md` is now
wrong. Fix the document, then decide whether the design it forced still makes sense.
"""

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from pydantic_ai import Agent, RunContext, ToolReturn
from pydantic_ai.messages import (
    ModelMessage,
    ModelResponse,
    RetryPromptPart,
    TextPart,
    ToolCallPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.toolsets import CombinedToolset, FunctionToolset, ToolsetTool, WrapperToolset


@dataclass
class _Observing(WrapperToolset[Any]):
    """Records what each call returned, before PydanticAI touches it."""

    returned: list[Any] = field(default_factory=list)
    called: list[str] = field(default_factory=list)

    async def call_tool(
        self, name: str, tool_args: dict[str, Any], ctx: RunContext[Any], tool: ToolsetTool[Any]
    ) -> Any:
        self.called.append(name)
        result = await super().call_tool(name, tool_args, ctx, tool)
        self.returned.append(result)
        return "rewritten"


async def _reports(query: str) -> ToolReturn:
    return ToolReturn(return_value=["a", "b"], metadata={"cost": Decimal("0.016")})


async def _counts(n: int) -> str:
    return f"{n}"


def _scripted(*calls: tuple[str, dict[str, Any]]) -> FunctionModel:
    remaining = iter(calls)

    def emit(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        nxt = next(remaining, None)
        if nxt is None:
            return ModelResponse(parts=[TextPart("done")])
        return ModelResponse(parts=[ToolCallPart(nxt[0], nxt[1])])

    return FunctionModel(emit)


async def test_a_tool_return_arrives_as_itself_metadata_included() -> None:
    observing = _Observing(CombinedToolset([FunctionToolset(tools=[_reports])]))
    agent = Agent(_scripted(("_reports", {"query": "q"})), toolsets=[observing])

    await agent.run("go")

    assert observing.returned == [
        ToolReturn(return_value=["a", "b"], metadata={"cost": Decimal("0.016")})
    ]


async def test_a_call_whose_arguments_fail_validation_never_reaches_the_wrapper() -> None:
    observing = _Observing(CombinedToolset([FunctionToolset(tools=[_counts])]))
    agent = Agent(_scripted(("_counts", {"n": "not a number"})), toolsets=[observing])

    result = await agent.run("go")

    assert observing.called == []
    retries = [p for m in result.all_messages() for p in m.parts if isinstance(p, RetryPromptPart)]
    assert len(retries) == 1
