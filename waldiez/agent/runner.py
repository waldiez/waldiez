# SPDX-License-Identifier: Apache-2.0
"""The flow runner: the flow agent wactorz spawns with a flow given as data.

`FlowRunner` is registered with wactorz through the ``wactorz.agents`` entry point
and does not start by itself. A spawn hands it a flow in ``options``
(``{"flow": {...}}``), which it loads with the data-path refusals, plus the ones only
wactorz can judge (`topic_refusals`), since a spawn config may be written by a model.
"""

from typing import ClassVar

from waldiez.flow.loader import DeployPath

from .flow_agent import FlowAgent


class FlowRunner(FlowAgent):
    """Runs the flow a spawn hands it, loaded as data (the flow runner).

    It judges each flow by the policy the deployment's ``WALDIEZ_*`` variables
    set (`waldiez.flow.policy`), read when it is built: on a node, the node's own
    ``.env``, which wactorz's ``/deploy`` rewrites without them (the strict
    default then holds until they are set again).
    """

    DEPLOY_PATH: ClassVar[DeployPath] = "data"
    AGENT_NAME: ClassVar[str] = "waldiez-flow-runner"
    DESCRIPTION: ClassVar[str] = (
        "Runs a waldiez flow given as data: spawn it with options {'flow': {...}}."
    )
    #: Waits to be spawned with a flow; never started with the system.
    AUTOSTART: ClassVar[bool] = False


__all__ = ["FlowRunner"]
