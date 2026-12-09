# SPDX-FileCopyrightText: 2026 HouHackathon-CHP
# SPDX-License-Identifier: Apache-2.0
"""Provisioning must tolerate an expiring Keycloak admin token without looping."""

import argparse
import contextlib
import io
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import demo


class ProvisioningTokenRefresh(unittest.TestCase):
    def provision(self, *, renewal_succeeds):
        expired = False
        retried_tokens = []

        def request(method, url, body=None, token=None, **kwargs):
            nonlocal expired
            if "/role-mappings/realm" in url:
                if not expired:
                    expired = True
                    return 401, {"error": "token expired"}
                retried_tokens.append(token)
                if not renewal_succeeds:
                    return 401, {"error": "still unauthorized"}
            if url.endswith("/users/profile"):
                return 200, {"attributes": [{"name": "tenant_id"}]}
            if method == "GET" and "/roles/" in url:
                return 200, {"name": url.rsplit("/", 1)[-1]}
            if method == "GET" and "/users?" in url:
                return 200, [{"id": "fixture-user"}]
            return (200 if method == "GET" else 204), {}

        args = argparse.Namespace(tenant="procure-demo", core_env=Path("unused.env"),
                                  gateway="http://fixture", identity="http://fixture")
        with TemporaryDirectory() as directory, \
                patch.object(demo, "ACCOUNTS", Path(directory) / ".demo-accounts.env"), \
                patch.object(demo, "read_env", return_value={"KEYCLOAK_ADMIN_PASSWORD": "fixture"}), \
                patch.object(demo, "request", side_effect=request), \
                patch.object(demo, "token", side_effect=["expired-token", "renewed-token"]) as login, \
                contextlib.redirect_stdout(io.StringIO()):
            if renewal_succeeds:
                demo.setup(args)
                self.assertTrue(demo.ACCOUNTS.exists())
                self.assertNotIn("renewed-token", demo.ACCOUNTS.read_text())
            else:
                with self.assertRaisesRegex(RuntimeError, "got 401"):
                    demo.setup(args)
                self.assertFalse(demo.ACCOUNTS.exists())
            self.assertEqual(login.call_count, 2)
            self.assertTrue(retried_tokens)
            self.assertEqual(set(retried_tokens), {"renewed-token"})

    def test_expired_admin_token_is_renewed_during_provisioning(self):
        self.provision(renewal_succeeds=True)

    def test_repeated_unauthorized_response_stops_after_one_retry(self):
        self.provision(renewal_succeeds=False)


if __name__ == "__main__":
    unittest.main()
