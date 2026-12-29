"""Tests for the Colab script/notebook execution adapter."""

from __future__ import annotations

import json
import unittest

from colab_manager.core.contracts import ColabRuntimeConnection, ExecutionMode, ExecutionSummary, ExecutionState
from colab_manager.runtime.jupyter import JupyterExecutionError
from colab_manager.services.colab_execution import ColabExecutionAdapter
from colab_manager.services.worker import KnownExecutionFailure


class FakeKernelClient:
    def __init__(self, connection):
        self.connection = connection
        self.started = False
        self.closed = False
        self.executed = []

    def start(self):
        self.started = True

    def execute(self, code, *, on_output=None, on_input=None):
        self.executed.append(code)
        if on_output:
            on_output({"type": "stream", "text": "ok"})
        return ()

    def close(self):
        self.closed = True


class ColabExecutionAdapterTests(unittest.TestCase):
    def setUp(self):
        self.connection = ColabRuntimeConnection(
            "runtimes/r1", "https://runtime.googleusercontent.com",
            "secret", "2099-01-01T00:00:00+00:00",
        )
        self.clients = []
        def factory(connection):
            client = FakeKernelClient(connection)
            self.clients.append(client)
            return client
        self.factory = factory
        self.outputs = []
        self.adapter = ColabExecutionAdapter(
            lambda _account, _project, _uri: b"print('hello')\n",
            lambda _account, _runtime: self.connection,
            on_output=lambda execution_id, event: self.outputs.append((execution_id, event)),
            client_factory=self.factory,
        )
        self.execution = ExecutionSummary(
            "execution-1", "account-1", "project-1", ExecutionState.QUEUED,
            "now", "now", runtime_id="runtimes/r1",
            source_uri="project://main.py", mode=ExecutionMode.COLAB,
        )

    def test_runs_python_source_and_closes_kernel(self):
        self.adapter.execute(self.execution)
        self.assertTrue(self.clients[0].started)
        self.assertTrue(self.clients[0].closed)
        self.assertEqual(self.clients[0].executed, ["print('hello')\n"])
        self.assertEqual(self.outputs[0][0], "execution-1")

    def test_notebook_skips_markdown_and_executes_code_cells_in_order(self):
        notebook = {
            "cells": [
                {"cell_type": "markdown", "source": ["# title"]},
                {"cell_type": "code", "source": ["a = 1\n", "print(a)"]},
                {"cell_type": "code", "source": "b = 2"},
            ]
        }
        adapter = ColabExecutionAdapter(
            lambda *_args: json.dumps(notebook).encode(),
            lambda *_args: self.connection,
            client_factory=self.factory,
        )
        execution = ExecutionSummary(
            "e", "a", "p", ExecutionState.QUEUED, "now", "now",
            runtime_id="runtimes/r1", source_uri="project://notebook.ipynb",
            mode=ExecutionMode.COLAB,
        )
        adapter.execute(execution)
        self.assertEqual(self.clients[-1].executed, ["a = 1\nprint(a)", "b = 2"])

    def test_rejects_non_colab_mode_before_runtime_access(self):
        execution = ExecutionSummary(
            "e", "a", "p", ExecutionState.QUEUED, "now", "now",
            source_uri="project://main.py", mode=ExecutionMode.LOCAL,
        )
        with self.assertRaises(KnownExecutionFailure):
            self.adapter.execute(execution)
        self.assertEqual(self.clients, [])

    def test_rejects_unsupported_file_type(self):
        execution = ExecutionSummary(
            "e", "a", "p", ExecutionState.QUEUED, "now", "now",
            runtime_id="runtimes/r1", source_uri="project://main.sh",
            mode=ExecutionMode.COLAB,
        )
        with self.assertRaises(KnownExecutionFailure):
            self.adapter.execute(execution)

    def test_notebook_json_validation(self):
        with self.assertRaises(KnownExecutionFailure):
            ColabExecutionAdapter._notebook_code_cells("not-json")


if __name__ == "__main__":
    unittest.main()
