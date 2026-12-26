"""Tierkreis workflow integration for qccd-os.

Orchestrates quantum operations (shuttle, gate, measure, init) as a
computation graph using the Tierkreis hybrid workflow runtime.
"""

from typing import NamedTuple

from tierkreis.builder import Graph
from tierkreis.models import TKR


class QccdInputs(NamedTuple):
    ion_a: TKR[str]
    ion_b: TKR[str]


class ShuttleTask(NamedTuple):
    ion: TKR[str]

    @staticmethod
    def out() -> type[TKR[str]]:
        return TKR[str]

    @property
    def namespace(self) -> str:
        return "qccd_worker"


class GateTask(NamedTuple):
    a: TKR[str]
    b: TKR[str]

    @staticmethod
    def out() -> type[TKR[str]]:
        return TKR[str]

    @property
    def namespace(self) -> str:
        return "qccd_worker"


class MeasureTask(NamedTuple):
    gate_result: TKR[str]
    ion: TKR[str]

    @staticmethod
    def out() -> type[TKR[str]]:
        return TKR[str]

    @property
    def namespace(self) -> str:
        return "qccd_worker"


def build_qccd_workflow() -> "Graph":
    """Build a Tierkreis graph that runs a shuttle-gate-measure cycle."""
    g = Graph(QccdInputs, TKR[str])

    shuttle_a = g.task(ShuttleTask(g.inputs.ion_a))
    shuttle_b = g.task(ShuttleTask(g.inputs.ion_b))
    gate = g.task(GateTask(shuttle_a, shuttle_b))
    measure = g.task(MeasureTask(gate, g.inputs.ion_a))

    return g.finish_with_outputs(measure)
