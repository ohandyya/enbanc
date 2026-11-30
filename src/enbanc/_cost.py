"""What a tool call costs, and what a proceeding cost in total.

`docs/design/cost.md`. Model cost is PydanticAI's — it prices every response with genai-prices
and accumulates into `RunUsage.cost` — so nothing here prices a model. What is here is the
half `enbanc` owns: reading a tool's price out of PydanticAI's own `metadata` vocabulary,
refusing one that is not a price, and adding the two kinds of spend into one figure that is
`None` whenever it cannot be the whole figure.

See `docs/decisions/0044-a-tool-call-reports-or-declares-its-cost.md` and
`docs/decisions/0045-tool-cost-is-reported-beside-usage.md`.
"""

import math
from collections.abc import Mapping
from decimal import Decimal
from typing import Any

from pydantic_ai.usage import RunUsage

#: The one key `enbanc` reads out of a tool's or a call's `metadata`. Everything else in that
#: mapping is someone else's.
COST_KEY = "cost"


def as_cost(value: Any) -> Decimal:
    """`value` as a cost in USD, or a loud error if it is not one.

    A `Decimal`, an `int`, or a `float`, finite and not negative. **A `float` goes through its
    string form**, so `0.008` becomes `Decimal("0.008")` rather than the binary approximation
    `Decimal(0.008)` would spell out to fifty digits. **A `bool` is refused** even though Python
    counts it as an `int`: `{"cost": True}` is a mistake, not a price of one dollar.

    Raising rather than counting a malformed cost as zero is `cost.md`'s rule: a zero would
    understate the spend a budget governs, silently.
    """
    if isinstance(value, bool) or not isinstance(value, Decimal | int | float):
        raise TypeError(
            f"a tool cost must be a Decimal, int or float in USD, not {type(value).__name__}: "
            f"{value!r}"
        )
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"a tool cost must be finite, not {value!r}")
        cost = Decimal(str(value))
    else:
        cost = Decimal(value)
    if not cost.is_finite():
        raise ValueError(f"a tool cost must be finite, not {value!r}")
    if cost < 0:
        raise ValueError(f"a tool cost cannot be negative: {value!r}")
    return cost


def cost_in(metadata: Any) -> Decimal | None:
    """The cost `metadata` states, or `None` when it states none.

    Serves both places a cost can be stated — a tool's declared `metadata` and a returned
    `ToolReturn`'s — because both are PydanticAI's `metadata` and both use the same key.
    `metadata` that is not a mapping, or a mapping with no `"cost"`, is not a price: it is
    someone else's metadata, and `None` here is *nothing stated*, never *free*.
    """
    if not isinstance(metadata, Mapping) or COST_KEY not in metadata:
        return None
    return as_cost(metadata[COST_KEY])


def tool_cost_of(tool_cost_by_advocate: Mapping[Any, Decimal]) -> Decimal:
    """The sum of the per-advocate breakdown. `Decimal("0")` when it is empty."""
    return sum(tool_cost_by_advocate.values(), Decimal(0))


def total_cost(usage_by_participant: Mapping[Any, RunUsage], tool_cost: Decimal) -> Decimal | None:
    """Every participant's model cost plus `tool_cost` — or `None` if that is not known.

    **`None` when any participant that made a request has `cost=None`.** That is stricter than
    `RunUsage` addition, which treats a `None` as zero and so reports the priced participants
    as though they were all of them. **A participant that made no request spent nothing** —
    an advocate cancelled before its first request holds a `RunUsage` of zeroes with
    `cost=None` — and counts as zero. See `docs/design/cost.md` ("The total").
    """
    total = tool_cost
    for usage in usage_by_participant.values():
        if usage.cost is None:
            if usage.requests:
                return None
            continue
        total += usage.cost
    return total
