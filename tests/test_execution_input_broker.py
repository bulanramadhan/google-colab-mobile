"""Tests for interactive stdin broker bounds, wakeups, and cancellation."""

from __future__ import annotations

import threading
import time
import unittest

from colab_manager.core.contracts import ExecutionMode, ExecutionState, ExecutionSummary
from colab_manager.runtime.jupyter import JupyterExecutionCancelled, JupyterExecutionUnknown
from colab_manager.services.inputs import ExecutionInputBroker
from colab_manager.storage.database import SqliteDatabase
from colab_manager.storage.repositories import ExecutionRepository


class FakeEvents:
    def __init__(self):
        self.items = []
    def append(self, event):
        self.items.append(event)


class ExecutionInputBrokerTests(unittest.TestCase):
    def setUp(self):
        self.database = SqliteDatabase(":memory:")
        self.database.initialize()
        self.repository = ExecutionRepository(self.database)
        self.repository.save(ExecutionSummary(
            "exec-1", "account-1", "project-1", ExecutionState.RUNNING,
            "now", "now", source_uri="project://main.py", mode=ExecutionMode.COLAB,
            runtime_id="runtime-1",
        ))
        self.events = FakeEvents()
        self.broker = ExecutionInputBroker(self.repository, self.events, timeout_seconds=0.5)

    def tearDown(self):
        self.database.close()

    def test_input_prompt_blocks_until_authenticated_reply_and_journals_prompt(self):
        result = []
        thread = threading.Thread(target=lambda: result.append(self.broker.request_input("exec-1", "Name?")))
        thread.start()
        deadline = time.monotonic() + 1
        while not self.events.items and time.monotonic() < deadline:
            time.sleep(0.005)
        self.assertEqual(self.events.items[0].event_type, "execution.stdin_requested")
        self.assertEqual(self.events.items[0].payload["prompt"], "Name?")
        self.broker.submit_input("exec-1", "Ada")
        thread.join(1)
        self.assertFalse(thread.is_alive())
        self.assertEqual(result, ["Ada"])

    def test_input_timeout_is_unknown_and_pending_prompt_is_removed(self):
        with self.assertRaises(JupyterExecutionUnknown):
            self.broker.request_input("exec-1", "Continue?")
        with self.assertRaises(LookupError):
            self.broker.submit_input("exec-1", "yes")

    def test_cancellation_wakes_pending_input_without_returning_user_text(self):
        errors = []
        thread = threading.Thread(
            target=lambda: self._capture(self.broker, errors)
        )
        thread.start()
        deadline = time.monotonic() + 1
        while not self.events.items and time.monotonic() < deadline:
            time.sleep(0.005)
        self.broker.cancel_execution("exec-1")
        thread.join(1)
        self.assertFalse(thread.is_alive())
        self.assertIsInstance(errors[0], JupyterExecutionCancelled)

    @staticmethod
    def _capture(broker, errors):
        try:
            broker.request_input("exec-1", "Input:")
        except Exception as exc:
            errors.append(exc)

    def test_input_value_is_bounded_and_requires_a_pending_prompt(self):
        with self.assertRaises(ValueError):
            self.broker.submit_input("exec-1", "x" * (64 * 1024 + 1))
        with self.assertRaises(LookupError):
            self.broker.submit_input("missing", "value")


if __name__ == "__main__":
    unittest.main()
