"""Configuration tests for registered Google OAuth audiences."""

from __future__ import annotations

import unittest

from colab_manager.core.config import BackendSettings
from colab_manager.core.errors import BackendError
from colab_manager.security.google_oidc_factory import build_google_oidc_verifier
from colab_manager.security.principal import Principal


class GoogleOidcFactoryTests(unittest.TestCase):
    def test_settings_accept_existing_registered_audiences(self):
        settings = BackendSettings.from_mapping({
            "GCM_GOOGLE_OAUTH_AUDIENCES": "android-client.apps.googleusercontent.com, web-client.apps.googleusercontent.com",
        })
        self.assertEqual(
            settings.google_oauth_audiences,
            frozenset({"android-client.apps.googleusercontent.com", "web-client.apps.googleusercontent.com"}),
        )
        verifier = build_google_oidc_verifier(settings, lambda subject: Principal(subject))
        self.assertIsNotNone(verifier)

    def test_verifier_factory_fails_closed_without_audiences(self):
        settings = BackendSettings.from_mapping({})
        with self.assertRaises(BackendError):
            build_google_oidc_verifier(settings, lambda subject: Principal(subject))


if __name__ == "__main__":
    unittest.main()
