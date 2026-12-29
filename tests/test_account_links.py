"""Account linking and principal resolver security tests."""

from __future__ import annotations

import unittest
import sqlite3

from colab_manager.core.errors import BackendError, ErrorCode
from colab_manager.security.google_oidc import GoogleIdentity
from colab_manager.security.principal import Principal
from colab_manager.services.account_links import AccountLinkService, DatabasePrincipalResolver


class FakeLinks:
    def __init__(self):
        self.items = {}
    def link(self, actor_id, account_id):
        owner = next((actor for actor, linked in self.items if linked == account_id), None)
        if owner is not None and owner != actor_id:
            raise sqlite3.IntegrityError("already linked")
        key = (actor_id, account_id)
        added = key not in self.items
        self.items[key] = True
        return added
    def link_account(self, actor_id, account):
        added = self.link(actor_id, account.account_id)
        return added
    def is_linked(self, actor_id, account_id):
        return (actor_id, account_id) in self.items
    def unlink(self, actor_id, account_id):
        return self.items.pop((actor_id, account_id), None) is not None
    def list_account_ids(self, actor_id):
        return tuple(sorted(account for owner, account in self.items if owner == actor_id))


class FakeVerifier:
    def __init__(self, identity):
        self.identity = identity
    def verify_identity(self, _token):
        return self.identity


class AccountLinkServiceTests(unittest.TestCase):
    def setUp(self):
        self.links = FakeLinks()
        self.identity = GoogleIdentity("secondary-subject", "second@example.test", "Second", True)
        self.service = AccountLinkService(self.links, FakeVerifier(self.identity), lambda _account: None)
        self.owner = Principal("primary-subject", frozenset(), frozenset({"accounts:manage"}))

    def test_link_requires_verified_google_identity(self):
        account = self.service.link_account(self.owner, "secondary-id-token")
        self.assertEqual(account.account_id, "secondary-subject")
        self.assertEqual(self.links.list_account_ids("primary-subject"), ("secondary-subject",))

    def test_unverified_email_is_rejected(self):
        service = AccountLinkService(
            self.links,
            FakeVerifier(GoogleIdentity("sub", "user@example.test", "User", False)),
            lambda _account: None,
            lambda _account: None,
        )
        with self.assertRaises(BackendError) as raised:
            service.link_account(self.owner, "token")
        self.assertEqual(raised.exception.code, ErrorCode.PERMISSION_DENIED)
        self.assertEqual(self.links.list_account_ids("primary-subject"), ())

    def test_link_requires_manage_scope(self):
        with self.assertRaises(BackendError):
            self.service.link_account(Principal("actor"), "token")

    def test_account_cannot_be_linked_to_two_actors(self):
        self.service.link_account(self.owner, "token")
        other = Principal("other", frozenset(), frozenset({"accounts:manage"}))
        with self.assertRaises(BackendError) as raised:
            self.service.link_account(other, "token")
        self.assertEqual(raised.exception.code, ErrorCode.CONFLICT)

    def test_unlink_cannot_remove_current_identity_and_requires_ownership(self):
        self.service.link_account(self.owner, "token")
        with self.assertRaises(BackendError) as self_unlink:
            self.service.unlink_account(self.owner, "primary-subject")
        self.assertEqual(self_unlink.exception.code, ErrorCode.CONFLICT)
        linked_owner = Principal("primary-subject", frozenset({"secondary-subject"}), frozenset({"accounts:manage"}))
        self.service.unlink_account(linked_owner, "secondary-subject")
        self.assertEqual(self.links.list_account_ids("primary-subject"), ())

    def test_credential_removal_failure_keeps_account_link_active(self):
        service = AccountLinkService(
            self.links,
            FakeVerifier(self.identity),
            lambda _account: (_ for _ in ()).throw(OSError("secure store unavailable")),
        )
        service.link_account(self.owner, "token")
        linked_owner = Principal("primary-subject", frozenset({"secondary-subject"}), frozenset({"accounts:manage"}))
        with self.assertRaises(BackendError) as raised:
            service.unlink_account(linked_owner, "secondary-subject")
        self.assertEqual(raised.exception.code, ErrorCode.UNAVAILABLE)
        self.assertEqual(self.links.list_account_ids("primary-subject"), ("secondary-subject",))

    def test_database_principal_resolver_returns_linked_accounts_and_scopes(self):
        self.links.link("primary-subject", "secondary-subject")
        resolver = DatabasePrincipalResolver(self.links, lambda _subject: {"accounts:read", "projects:read"})
        principal = resolver("primary-subject")
        self.assertEqual(principal.account_ids, frozenset({"secondary-subject"}))
        self.assertEqual(principal.scopes, frozenset({"accounts:read", "projects:read"}))


if __name__ == "__main__":
    unittest.main()
