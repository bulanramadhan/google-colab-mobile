"""Tests for durable event journaling, redaction, and one-time tickets."""

from __future__ import annotations

import unittest

from colab_manager.core.errors import BackendError, ErrorCode
from colab_manager.observability.events import (
    EventInput,
    EventRedactor,
    EventSeverity,
    SqliteEventJournal,
)
from colab_manager.security.principal import Principal
from colab_manager.security.tickets import ConnectionTicketStore
from colab_manager.storage.database import SqliteDatabase
from colab_manager.storage.migrations import current_schema_version


class EventJournalTests(unittest.TestCase):
    def setUp(self) -> None:
        self.database = SqliteDatabase(":memory:")
        self.database.initialize()
        self.journal = SqliteEventJournal(self.database)

    def tearDown(self) -> None:
        self.database.close()

    def test_migration_v2_and_event_append_round_trip(self) -> None:
        event = self.journal.append(
            EventInput(
                event_type="runtime.started",
                severity=EventSeverity.INFO,
                source_id="colab-worker",
                account_id="account-1",
                trace_id="trace-1",
                payload={"state": "ready", "attempt": 1},
            )
        )
        with self.database.connection() as connection:
            self.assertEqual(current_schema_version(connection), 2)
        result = self.journal.read_after(0, account_ids=("account-1",))
        self.assertEqual(result, (event,))
        self.assertGreater(event.cursor, 0)

    def test_secret_fields_and_bearer_strings_are_redacted(self) -> None:
        event = self.journal.append(
            EventInput(
                event_type="auth.refresh",
                severity=EventSeverity.WARNING,
                source_id="android",
                payload={
                    "access_token": "sensitive-value",
                    "nested": {"refresh-token": "another-secret"},
                    "message": "request used Bearer abc.def.ghi",
                    "debug": "api_key=hidden-value",
                },
            )
        )
        self.assertEqual(event.payload["access_token"], "[REDACTED]")
        self.assertEqual(event.payload["nested"]["refresh-token"], "[REDACTED]")
        self.assertEqual(event.payload["message"], "request used Bearer [REDACTED]")
        self.assertEqual(event.payload["debug"], "api_key=[REDACTED]")

    def test_account_filter_and_global_events(self) -> None:
        global_event = self.journal.append(
            EventInput("system.ready", EventSeverity.INFO, "backend", {})
        )
        account_a = self.journal.append(
            EventInput("runtime.started", EventSeverity.INFO, "colab", {}, account_id="a")
        )
        self.journal.append(
            EventInput("runtime.started", EventSeverity.INFO, "colab", {}, account_id="b")
        )
        self.assertEqual(
            self.journal.read_after(0, account_ids=("a",)),
            (global_event, account_a),
        )
        self.assertEqual(self.journal.read_after(0), (global_event,))

    def test_cursor_is_monotonic_and_pagination_is_bounded(self) -> None:
        first = self.journal.append(EventInput("one", EventSeverity.INFO, "test", {}))
        second = self.journal.append(EventInput("two", EventSeverity.INFO, "test", {}))
        self.assertGreater(second.cursor, first.cursor)
        self.assertEqual(self.journal.read_after(first.cursor), (second,))
        with self.assertRaises(BackendError):
            self.journal.read_after(-1)
        with self.assertRaises(BackendError):
            self.journal.read_after(0, limit=501)

    def test_rejects_oversized_or_non_json_payloads(self) -> None:
        with self.assertRaises(BackendError) as oversized:
            EventRedactor.redact({key: "x" * 4096 for key in ("a", "b", "c", "d", "e")})
        self.assertEqual(oversized.exception.code, ErrorCode.INVALID_ARGUMENT)
        with self.assertRaises(BackendError):
            EventRedactor.redact({"unsupported": object()})

    def test_rejects_invalid_event_metadata(self) -> None:
        with self.assertRaises(BackendError):
            self.journal.append(EventInput("", EventSeverity.INFO, "worker", {}))


class ConnectionTicketTests(unittest.TestCase):
    def test_ticket_is_single_use_and_returns_principal(self) -> None:
        principal = Principal("user-1", frozenset({"account-1"}), frozenset({"events:read"}))
        store = ConnectionTicketStore(ttl_seconds=30)
        ticket = store.issue(principal)
        self.assertEqual(store.consume(ticket), principal)
        self.assertIsNone(store.consume(ticket))
        self.assertIsNone(store.consume("unknown-ticket"))


if __name__ == "__main__":
    unittest.main()
