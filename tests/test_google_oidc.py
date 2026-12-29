"""Google OIDC verifier tests with a fixed RS256 signing fixture."""

from __future__ import annotations

import io
import json
import unittest

from colab_manager.core.errors import BackendError, ErrorCode
from colab_manager.security.google_oidc import GoogleOidcTokenVerifier
from colab_manager.security.principal import Principal


NOW = 1798524000
MODULUS = "2gNumTWlWSVHXw7D5l3TURrNRtFBYNR3sYXNdHyVI9vJS9Ut09acNLPRgNOUkaxEutcAlJEVJr9Ujo7lZcT6ajO49j8xiLEHIwo5N7D5ay_-kPPRG35ifwZJeyyn0n-96UieuyNbKydMKYoUIBo8dI6KOV2pls-lfp51gomB3E0r-heVF_gdZyt_H25sp2y4jwoTJhcOXEhHqkFro_8f4Rvy5haWJQa4Pi3MU1XB8yTXqhZ2o7ADAP69E9wmLa8hIiZqmdBNfWdxdzoPIB0bnRPpagpVSkI6gAJ79kSvLfhxFUTlj6muWpANQNkOYdKLzEFzPabCPozMsLHy4Zqfww"
TOKEN = "eyJhbGciOiJSUzI1NiIsInR5cCI6IkpXVCIsImtpZCI6InRlc3Qta2V5LTEifQ.eyJpc3MiOiJodHRwczovL2FjY291bnRzLmdvb2dsZS5jb20iLCJhdWQiOiJleGlzdGluZy13ZWItY2xpZW50LmFwcHMuZ29vZ2xldXNlcmNvbnRlbnQuY29tIiwic3ViIjoiZ29vZ2xlLXN1YmplY3QtMTIzIiwiaWF0IjoxNzk4NTIzOTcwLCJleHAiOjE3OTg1MjQzMDB9.MyY7TpRpV3yFaMtHxrryHYJcZvP7FvSgt14bTMPMMe3l6b6oEHc5RqCnEBETHXJrF5acoLe25H9K2IQaSOoRUFd6ZxGrx8WIRwadmxpd3C_eZWFhPYdMOTwmmQKDeyQxEpdemwVLfk9c96iGDG-gGUdlxZwVtOM4g7UkMg3XTXkF910_k0JX3DxWkd1cKa5h5h7VHMFtd5S_VmQvQ19yc-GFLfdL6kbzzSw2wF_PIQPFBJjZbweevD_qrbOWPLyNU14CDzuZIQW8LvGtPKYTOF0C4fToRqCp5QmaqG15F29_Vpof42Vfv6vWm52JzmV5MrHbBqqQxmXZijvqBiILWQ"


class FakeResponse:
    def __init__(self, value: dict) -> None:
        self.value = io.BytesIO(json.dumps(value).encode())

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, size: int = -1) -> bytes:
        return self.value.read(size)


def make_verifier(resolver):
    def opener(_request, timeout):
        if timeout != 10:
            raise AssertionError("unexpected certificate timeout")
        return FakeResponse({
            "keys": [{
                "kty": "RSA", "alg": "RS256", "kid": "test-key-1",
                "n": MODULUS, "e": "AQAB",
            }]
        })
    return GoogleOidcTokenVerifier(
        {"existing-web-client.apps.googleusercontent.com"},
        resolver,
        clock=lambda: NOW,
        opener=opener,
    )


class GoogleOidcVerifierTests(unittest.TestCase):
    def test_verifies_signature_claims_and_resolves_subject(self) -> None:
        principal = Principal("google-subject-123", frozenset({"account-1"}), frozenset({"projects:read"}))
        calls = []
        verifier = make_verifier(lambda subject: calls.append(subject) or principal)
        self.assertEqual(verifier.verify(TOKEN), principal)
        self.assertEqual(calls, ["google-subject-123"])

    def test_verify_identity_can_validate_an_unlinked_subject(self):
        verifier = make_verifier(lambda _subject: None)
        identity = verifier.verify_identity(TOKEN)
        self.assertEqual(identity.subject, "google-subject-123")
        self.assertIsNone(identity.email)
        self.assertFalse(identity.email_verified)

    def test_rejects_tampered_signature_without_resolving(self) -> None:
        calls = []
        verifier = make_verifier(lambda subject: calls.append(subject))
        parts = TOKEN.split(".")
        parts[1] = parts[1][:-1] + ("A" if parts[1][-1] != "A" else "B")
        with self.assertRaises(BackendError) as raised:
            verifier.verify(".".join(parts))
        self.assertEqual(raised.exception.code, ErrorCode.UNAUTHENTICATED)
        self.assertEqual(calls, [])

    def test_rejects_unlinked_subject(self) -> None:
        verifier = make_verifier(lambda _subject: None)
        with self.assertRaises(BackendError) as raised:
            verifier.verify(TOKEN)
        self.assertEqual(raised.exception.code, ErrorCode.PERMISSION_DENIED)

    def test_resolver_cannot_change_actor_identity(self) -> None:
        verifier = make_verifier(lambda _subject: Principal("different-actor"))
        with self.assertRaises(BackendError) as raised:
            verifier.verify(TOKEN)
        self.assertEqual(raised.exception.code, ErrorCode.PERMISSION_DENIED)

    def test_requires_configured_audience(self) -> None:
        with self.assertRaises(ValueError):
            GoogleOidcTokenVerifier(set(), lambda _subject: None)


if __name__ == "__main__":
    unittest.main()
