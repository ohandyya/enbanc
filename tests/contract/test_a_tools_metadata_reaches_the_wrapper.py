"""A tool's metadata reaches the wrapper.

Pins the finding of the same name in `docs/design/execution.md`. A price declared on a tool —
`Tool(fn, metadata=...)` for one function, `toolset.with_metadata(...)` for every tool in a
toolset, which is how an MCP server gets one — arrives inside `WrapperToolset.call_tool` as
`tool.tool_def.metadata`, through the `CombinedToolset` `enbanc` builds. That is where
`docs/design/cost.md`'s declared price is read, and why declaring one needs no `enbanc` import.

If this fails after a `pydantic-ai` bump, the dependency moved and `execution.md` is now
wrong. Fix the document, then decide whether the design it forced still makes sense.
"""

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from pydantic_ai import Agent, RunContext, Tool
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.toolsets import CombinedToolset, FunctionToolset, ToolsetTool, WrapperToolset


@dataclass
class _Observing(WrapperToolset[Any]):
    """Records the metadata each call's tool definition carried."""

    seen: dict[str, Any] = field(default_factory=dict)

    async def call_tool(
        self, name: str, tool_args: dict[str, Any], ctx: RunContext[Any], tool: ToolsetTool[Any]
    ) -> Any:
        self.seen[name] = tool.tool_def.metadata
        return await super().call_tool(name, tool_args, ctx, tool)


async def _priced(query: str) -> str:
    return "priced"


async def _bare(query: str) -> str:
    return "bare"


async def _mcp_like(query: str) -> str:
    return "from a toolset"


def _scripted(*names: str) -> FunctionModel:
    remaining = iter(names)

    def emit(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        name = next(remaining, None)
        if name is None:
            return ModelResponse(parts=[TextPart("done")])
        return ModelResponse(parts=[ToolCallPart(name, {"query": "q"})])

    return FunctionModel(emit)


async def test_a_tools_metadata_and_a_toolsets_reach_the_wrapper_as_the_tool_definitions() -> None:
    observing = _Observing(
        CombinedToolset(
            [
                FunctionToolset(tools=[Tool(_priced, metadata={"cost": Decimal("0.02")}), _bare]),
                FunctionToolset(tools=[_mcp_like]).with_metadata(cost=Decimal("0.01")),
            ]
        )
    )
    agent = Agent(_scripted("_priced", "_bare", "_mcp_like"), toolsets=[observing])

    await agent.run("go")

    assert observing.seen == {
        "_priced": {"cost": Decimal("0.02")},
        "_bare": None,
        "_mcp_like": {"cost": Decimal("0.01")},
    }
