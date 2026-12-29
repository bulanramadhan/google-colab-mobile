"""Mode dispatcher selects only the configured execution adapter."""

from __future__ import annotations

import unittest

from colab_manager.core.contracts import ExecutionMode, ExecutionState, ExecutionSummary
from colab_manager.services.worker import ModeDispatchExecutionAdapter, KnownExecutionFailure


class Fake:
    def __init__(self):
        self.calls = []

    def execute(self, execution):
        self.calls.append(execution.execution_id)


class ModeDispatchTests(unittest.TestCase):
    def test_dispatches_to_correct_platform_adapter(self):
        local, colab = Fake(), Fake()
        adapter = ModeDispatchExecutionAdapter(local, colab)
        for mode in (ExecutionMode.LOCAL, ExecutionMode.COLAB):
            adapter.execute(ExecutionSummary(
                mode.value, "a", "p", ExecutionState.QUEUED, "now", "now", mode=mode
            ))
        self.assertEqual(local.calls, ["local"])
        self.assertEqual(colab.calls, ["colab"])


if __name__ == "__main__":
    unittest.main()
