# SPDX-License-Identifier: Apache-2.0
"""The models a flow names besides the system's, as its agent meters them."""

from collections.abc import Callable

from wactorz.llm_factory import ProviderUnavailableError

from waldiez.engine.native import Completer, other_models_used
from waldiez.flow import Flow, FlowError
from waldiez.flow.errors import Problem

from .scripted import is_fake


def built_models(
    flow: Flow, own: Completer | None, make: Callable[[str, str], object]
) -> dict[str, object]:
    """Every model other than the system's a run of ``flow`` can call, built by ``make``.

    One that cannot be built (no key, no SDK, on a node) is a problem at the
    model; all of them are raised together, as `FlowError`. On the fake
    provider each is ``own``, the agent's: nothing is built.
    """
    others = {mid: model for _at, mid, model in other_models_used(flow)}
    if own is not None and is_fake(own):
        # An agent on the fake calls no model at all: it answers for every one the flow names.
        return dict.fromkeys(others, own)
    models: dict[str, object] = {}
    problems: list[Problem] = []
    for mid, model in others.items():
        try:
            # The format requires a model name for every provider but the system's;
            # an empty one would be refused by wactorz all the same.
            models[mid] = make(model.provider, "" if model.model is None else model.model)
        except ProviderUnavailableError as why:
            problems.append(Problem(f"/models/{mid}", str(why)))
    if problems != []:
        raise FlowError(problems, "this flow's models cannot be made here")
    return models


__all__ = ["built_models"]
