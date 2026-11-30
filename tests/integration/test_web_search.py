"""`web_search` against real Tavily.

One happy path, which is the whole of this tier's job: the fake in `../unit/` drives every
branch, and what it cannot have is a moved API shape. If the response stops carrying `url`,
`title` or `content` where the mapping looks for them — or stops carrying `usage.credits`
where the cost is read from — this is what says so.

It asserts shape rather than content. A search engine is free to return different pages next
week, and a test that pinned one would fail for a reason that is not a defect. The one figure
it does pin is the credit count, because a basic search costing one credit and an advanced one
two is the premise of the fallback `docs/design/cost.md` ("The default tool's cost") charges
when `usage` is absent — a premise to observe, not assume.

**The provider is named here and nowhere else in the harness.** ADR 0018 fixed Tavily as the
library's search client, so naming it names something already decided — unlike the model,
which is the runner's choice through `live_model`.
"""

from decimal import Decimal
from typing import Any

import pytest
from pydantic_ai import ToolReturn

from enbanc import Source
from enbanc.tools import _web_search, web_search


async def test_a_real_search_returns_citable_sources(
    tavily_api_key: str, closed_after: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Layered on `closed_after`'s tracked class rather than replacing it, so the client is
    # still closed; the subclass records what Tavily sent and changes nothing it does.
    responses: list[dict[str, Any]] = []
    tracked = _web_search.AsyncTavilyClient

    class _Recording(tracked):
        async def search(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
            response = await super().search(*args, **kwargs)
            responses.append(response)
            return response

    monkeypatch.setattr(_web_search, "AsyncTavilyClient", _Recording)

    result = await web_search(api_key=tavily_api_key, max_results=3)("IRS Schedule C net profit")

    assert isinstance(result, ToolReturn)
    sources = result.return_value
    assert isinstance(sources, list)
    assert sources, "a live search for a common term returned nothing"
    assert len(sources) <= 3, "Tavily returned more results than max_results asked for"
    for source in sources:
        assert isinstance(source, Source)
        # `reference` is opaque to `enbanc`, but this tool's locator is the result URL, and a
        # reviewer holding it has to be able to follow it.
        assert source.reference.startswith("https://")
        assert source.content

    # What Tavily said it charged, and what the tool reported from it.
    (response,) = responses
    assert response["usage"] == {"credits": 1}, "a basic search no longer costs one credit"
    assert result.metadata == {"cost": Decimal("0.008")}


async def test_an_advanced_search_costs_two_credits(
    tavily_api_key: str, closed_after: None
) -> None:
    """The other half of the fallback's premise. Asserted on the reported cost alone: the
    figure is Tavily's own `usage.credits` times the price, so it pins the credit count."""
    result = await web_search(
        api_key=tavily_api_key, max_results=1, search_depth="advanced", credit_price=Decimal(1)
    )("IRS Schedule C net profit")

    assert result.metadata == {"cost": Decimal(2)}, "an advanced search no longer costs two credits"
