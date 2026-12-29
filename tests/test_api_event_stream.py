"""Authenticated, reconnectable WebSocket event-stream tests."""

from __future__ import annotations

import unittest

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from colab_manager.api.app import create_app
from colab_manager.core.config import BackendSettings
from colab_manager.observability.events import EventInput, EventSeverity, SqliteEventJournal
from colab_manager.security.principal import Principal
from colab_manager.storage.database import SqliteDatabase


class FakeTokenVerifier:
    def __init__(self, principal: Principal) -> None:
        self.principal = principal

    def verify(self, access_token: str) -> Principal:
        if access_token != "valid-token":
            raise ValueError("invalid token")
        return self.principal


class FakeExecutionService:
    def __init__(self):
        self.inputs = []
    def provide_input(self, principal, execution_id, value):
        self.inputs.append((principal.actor_id, execution_id, value))


class ApiEventStreamTests(unittest.TestCase):
    def setUp(self) -> None:
        self.database = SqliteDatabase(":memory:")
        self.database.initialize()
        self.journal = SqliteEventJournal(self.database)
        self.principal = Principal(
            "user-1",
            frozenset({"account-1"}),
            frozenset({"events:read", "executions:stdin"}),
        )
        self.verifier = FakeTokenVerifier(self.principal)
        self.execution_service = FakeExecutionService()
        self.settings = BackendSettings.from_mapping(
            {"GCM_API_ENABLED": "true", "GCM_API_HOST": "127.0.0.1"}
        )
        self.app = create_app(
            self.settings,
            token_verifier=self.verifier,
            event_journal=self.journal,
            execution_service=self.execution_service,
        )
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self.client.close()
        self.database.close()

    def issue_ticket(self) -> str:
        response = self.client.post(
            "/api/v1/events/ticket",
            headers={"Authorization": "Bearer valid-token"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "no-store")
        return response.json()["ticket"]

    def test_ticket_authenticates_and_streams_authorized_events(self) -> None:
        self.journal.append(
            EventInput(
                "runtime.started",
                EventSeverity.INFO,
                "colab-worker",
                {"state": "ready"},
                account_id="account-1",
            )
        )
        self.journal.append(
            EventInput(
                "runtime.started",
                EventSeverity.INFO,
                "other-account",
                {"state": "private"},
                account_id="account-2",
            )
        )
        ticket = self.issue_ticket()
        with self.client.websocket_connect(
            f"/api/v1/events?ticket={ticket}&cursor=0"
        ) as websocket:
            event = websocket.receive_json()
        self.assertEqual(event["event_type"], "runtime.started")
        self.assertEqual(event["account_id"], "account-1")
        self.assertNotIn("private", str(event))

    def test_websocket_accepts_authenticated_stdin_reply(self):
        ticket = self.issue_ticket()
        with self.client.websocket_connect(f"/api/v1/events?ticket={ticket}") as websocket:
            websocket.send_json({
                "type": "stdin",
                "execution_id": "exec-1",
                "value": "hello",
            })
            response = websocket.receive_json()
        self.assertEqual(response, {"type": "stdin_ack", "execution_id": "exec-1"})
        self.assertEqual(self.execution_service.inputs, [("user-1", "exec-1", "hello")])

    def test_websocket_stdin_requires_explicit_scope(self):
        no_stdin = FakeTokenVerifier(
            Principal("user-1", frozenset({"account-1"}), frozenset({"events:read"}))
        )
        app = create_app(
            self.settings,
            token_verifier=no_stdin,
            event_journal=self.journal,
            execution_service=self.execution_service,
        )
        with TestClient(app) as client:
            ticket_response = client.post(
                "/api/v1/events/ticket",
                headers={"Authorization": "Bearer valid-token"},
            )
            ticket = ticket_response.json()["ticket"]
            with client.websocket_connect(f"/api/v1/events?ticket={ticket}") as websocket:
                websocket.send_json({
                    "type": "stdin",
                    "execution_id": "exec-1",
                    "value": "blocked",
                })
                response = websocket.receive_json()
        self.assertEqual(response["type"], "stdin_error")
        self.assertEqual(response["code"], "permission_denied")
        self.assertEqual(self.execution_service.inputs, [])

    def test_reconnect_cursor_resumes_after_last_seen_event(self) -> None:
        first = self.journal.append(
            EventInput("one", EventSeverity.INFO, "worker", {"n": 1}, account_id="account-1")
        )
        second = self.journal.append(
            EventInput("two", EventSeverity.INFO, "worker", {"n": 2}, account_id="account-1")
        )
        ticket = self.issue_ticket()
        with self.client.websocket_connect(
            f"/api/v1/events?ticket={ticket}&cursor={first.cursor}"
        ) as websocket:
            event = websocket.receive_json()
        self.assertEqual(event["cursor"], second.cursor)
        self.assertEqual(event["event_type"], "two")

    def test_ticket_is_single_use(self) -> None:
        self.journal.append(EventInput("one", EventSeverity.INFO, "worker", {}, account_id="account-1"))
        ticket = self.issue_ticket()
        with self.client.websocket_connect(f"/api/v1/events?ticket={ticket}") as websocket:
            self.assertEqual(websocket.receive_json()["event_type"], "one")
        with self.assertRaises(WebSocketDisconnect) as raised:
            with self.client.websocket_connect(f"/api/v1/events?ticket={ticket}"):
                pass
        self.assertEqual(raised.exception.code, 4401)

    def test_ticket_endpoint_requires_bearer_authentication(self) -> None:
        response = self.client.post("/api/v1/events/ticket")
        self.assertEqual(response.status_code, 401)

    def test_invalid_access_token_is_rejected(self) -> None:
        response = self.client.post(
            "/api/v1/events/ticket",
            headers={"Authorization": "Bearer invalid-token"},
        )
        self.assertEqual(response.status_code, 401)

    def test_principal_requires_events_read_scope(self) -> None:
        no_scope = FakeTokenVerifier(Principal("user-2", frozenset({"account-1"}), frozenset()))
        app = create_app(self.settings, token_verifier=no_scope, event_journal=self.journal)
        with TestClient(app) as client:
            response = client.post(
                "/api/v1/events/ticket",
                headers={"Authorization": "Bearer valid-token"},
            )
        self.assertEqual(response.status_code, 403)

    def test_untrusted_websocket_origin_is_rejected(self) -> None:
        ticket = self.issue_ticket()
        with self.assertRaises(WebSocketDisconnect) as raised:
            with self.client.websocket_connect(
                f"/api/v1/events?ticket={ticket}",
                headers={"Origin": "https://untrusted.example"},
            ):
                pass
        self.assertEqual(raised.exception.code, 4403)

    def test_invalid_cursor_is_rejected(self) -> None:
        ticket = self.issue_ticket()
        with self.assertRaises(WebSocketDisconnect) as raised:
            with self.client.websocket_connect(
                f"/api/v1/events?ticket={ticket}&cursor=not-a-number"
            ):
                pass
        self.assertEqual(raised.exception.code, 4400)


if __name__ == "__main__":
    unittest.main()
