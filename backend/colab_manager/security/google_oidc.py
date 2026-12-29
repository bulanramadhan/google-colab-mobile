"""Google OpenID Connect ID-token verification for the local backend API."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import threading
import time
from dataclasses import dataclass
from typing import Callable, Mapping
from urllib.request import Request, urlopen

from colab_manager.core.errors import BackendError, ErrorCode
from colab_manager.security.principal import Principal


@dataclass(frozen=True, slots=True)
class GoogleIdentity:
    subject: str
    email: str | None
    display_name: str | None
    email_verified: bool


_CERTS_URL = "https://www.googleapis.com/oauth2/v3/certs"
_SHA256_DIGEST_INFO = bytes.fromhex("3031300d060960864801650304020105000420")
_B64URL_RE = re.compile(r"^[A-Za-z0-9_-]+$")


def _decode_segment(value: str) -> bytes:
    if not value or not _B64URL_RE.fullmatch(value):
        raise ValueError("Invalid base64url segment")
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _verify_rs256(signing_input: bytes, signature: bytes, modulus: int, exponent: int) -> bool:
    size = (modulus.bit_length() + 7) // 8
    if len(signature) != size:
        return False
    encoded = pow(int.from_bytes(signature, "big"), exponent, modulus).to_bytes(size, "big")
    digest_info = _SHA256_DIGEST_INFO + hashlib.sha256(signing_input).digest()
    padding_size = size - len(digest_info) - 3
    if padding_size < 8:
        return False
    expected = b"\x00\x01" + (b"\xff" * padding_size) + b"\x00" + digest_info
    return hmac.compare_digest(encoded, expected)


class GoogleOidcTokenVerifier:
    """Verifies Google ID tokens and resolves verified subjects to app principals.

    The resolver is the authorization source of truth. This class authenticates
    identity only; it never grants account access or scopes from token claims.
    """

    def __init__(
        self,
        audiences: set[str] | frozenset[str],
        principal_resolver: Callable[[str], Principal | None],
        *,
        clock: Callable[[], float] = time.time,
        opener=urlopen,
        max_token_age_seconds: int = 3600,
    ) -> None:
        if not audiences or any(not item.strip() for item in audiences):
            raise ValueError("At least one non-empty OAuth audience is required")
        if max_token_age_seconds <= 0:
            raise ValueError("max_token_age_seconds must be positive")
        self._audiences = frozenset(audiences)
        self._resolver = principal_resolver
        self._clock = clock
        self._opener = opener
        self._max_age = max_token_age_seconds
        self._keys: dict[str, tuple[int, int]] = {}
        self._keys_expiry = 0.0
        self._lock = threading.RLock()

    def verify(self, access_token: str) -> Principal:
        identity = self.verify_identity(access_token)
        principal = self._resolver(identity.subject)
        if principal is None or principal.actor_id != identity.subject:
            raise BackendError(
                ErrorCode.PERMISSION_DENIED,
                "The Google identity is not linked to an authorized application account.",
            )
        return principal

    def verify_identity(self, id_token: str) -> "GoogleIdentity":
        """Verify a Google ID token without requiring the subject to be linked yet."""
        if not isinstance(id_token, str) or len(id_token) > 16 * 1024:
            raise BackendError(ErrorCode.UNAUTHENTICATED, "Google identity token is invalid.")
        try:
            header_part, payload_part, signature_part = id_token.split(".")
            header = json.loads(_decode_segment(header_part))
            claims = json.loads(_decode_segment(payload_part))
            signature = _decode_segment(signature_part)
            if not isinstance(header, dict) or not isinstance(claims, dict):
                raise ValueError("JWT header and claims must be objects")
            if header.get("alg") != "RS256" or header.get("typ", "JWT") != "JWT":
                raise ValueError("Unsupported JWT algorithm or type")
            kid = header.get("kid")
            if not isinstance(kid, str) or not kid:
                raise ValueError("JWT key ID is missing")
            key = self._get_key(kid)
            if not _verify_rs256(f"{header_part}.{payload_part}".encode("ascii"), signature, *key):
                raise ValueError("JWT signature is invalid")
            self._validate_claims(claims)
            subject = claims.get("sub")
            if not isinstance(subject, str) or not subject:
                raise ValueError("JWT subject is missing")
            email = claims.get("email")
            display_name = claims.get("name")
            if email is not None and not isinstance(email, str):
                raise ValueError("JWT email claim is invalid")
            if display_name is not None and not isinstance(display_name, str):
                raise ValueError("JWT name claim is invalid")
            email_verified = claims.get("email_verified", False)
            if not isinstance(email_verified, bool):
                raise ValueError("JWT email_verified claim is invalid")
        except BackendError:
            raise
        except Exception as exc:
            raise BackendError(ErrorCode.UNAUTHENTICATED, "Google identity token is invalid.") from exc
        return GoogleIdentity(subject, email, display_name, email_verified)

    def _validate_claims(self, claims: Mapping[str, object]) -> None:
        now = self._clock()
        issuer = claims.get("iss")
        if issuer not in ("https://accounts.google.com", "accounts.google.com"):
            raise ValueError("JWT issuer is invalid")
        audience = claims.get("aud")
        token_audiences = {audience} if isinstance(audience, str) else set(audience) if isinstance(audience, list) else set()
        if not token_audiences or not token_audiences.issubset(self._audiences):
            raise ValueError("JWT audience is invalid")
        authorized_party = claims.get("azp")
        if authorized_party is not None and authorized_party not in self._audiences:
            raise ValueError("JWT authorized party is invalid")
        expiry = claims.get("exp")
        issued_at = claims.get("iat")
        if not isinstance(expiry, (int, float)) or isinstance(expiry, bool) or expiry <= now:
            raise ValueError("JWT is expired")
        if not isinstance(issued_at, (int, float)) or isinstance(issued_at, bool) or issued_at > now + 60:
            raise ValueError("JWT issue time is invalid")
        if now - issued_at > self._max_age or expiry <= issued_at or expiry - issued_at > 7200:
            raise ValueError("JWT is too old")
        not_before = claims.get("nbf")
        if not_before is not None and (
            not isinstance(not_before, (int, float))
            or isinstance(not_before, bool)
            or not_before > now + 60
        ):
            raise ValueError("JWT is not yet valid")

    def _get_key(self, kid: str) -> tuple[int, int]:
        with self._lock:
            if self._clock() >= self._keys_expiry or kid not in self._keys:
                self._refresh_keys()
            key = self._keys.get(kid)
            if key is None:
                # One forced refresh handles key rotation between cache refreshes.
                self._refresh_keys(force=True)
                key = self._keys.get(kid)
            if key is None:
                raise ValueError("JWT signing key is unknown")
            return key

    def _refresh_keys(self, force: bool = False) -> None:
        if not force and self._clock() < self._keys_expiry and self._keys:
            return
        request = Request(_CERTS_URL, headers={"Accept": "application/json"})
        try:
            with self._opener(request, timeout=10) as response:
                raw = response.read(256 * 1024 + 1)
                if len(raw) > 256 * 1024:
                    raise ValueError("Google signing key response exceeded the size limit")
                payload = json.loads(raw)
        except Exception as exc:
            raise BackendError(
                ErrorCode.UNAVAILABLE,
                "Google identity signing keys are temporarily unavailable.",
                retryable=True,
            ) from exc
        if not isinstance(payload, dict) or not isinstance(payload.get("keys"), list):
            raise BackendError(ErrorCode.UNAVAILABLE, "Google identity signing keys response is invalid.")
        keys: dict[str, tuple[int, int]] = {}
        for item in payload["keys"]:
            if not isinstance(item, dict):
                continue
            key_ops = item.get("key_ops")
            if (
                item.get("kty") != "RSA"
                or item.get("alg", "RS256") != "RS256"
                or item.get("use", "sig") != "sig"
                or (key_ops is not None and (not isinstance(key_ops, list) or "verify" not in key_ops))
            ):
                continue
            kid, n, e = item.get("kid"), item.get("n"), item.get("e")
            if not all(isinstance(value, str) and value for value in (kid, n, e)):
                continue
            try:
                modulus = int.from_bytes(_decode_segment(n), "big")
                exponent = int.from_bytes(_decode_segment(e), "big")
                if modulus.bit_length() < 2048 or exponent < 3 or exponent % 2 == 0:
                    continue
                keys[kid] = (modulus, exponent)
            except ValueError:
                continue
        if not keys:
            raise BackendError(ErrorCode.UNAVAILABLE, "Google identity signing keys response has no usable keys.")
        self._keys = keys
        self._keys_expiry = self._clock() + 300
