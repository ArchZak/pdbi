import os
import time
import unittest
from unittest.mock import patch

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from web_app import claims_for


class AccessTokens(unittest.TestCase):
    def test_verify_signature_issuer_client_scope_and_token_type(self):
        private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        wrong = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        base = dict(iss="https://pool.example", sub="alice", client_id="app",
                    exp=int(time.time()) + 180, token_use="access", scope="openid pdbi/read")
        with patch.dict(os.environ, COGNITO_ISSUER=base["iss"], COGNITO_CLIENT_ID="app"), patch("web_app.keys") as keys:
            keys.return_value.get_signing_key_from_jwt.return_value.key = private.public_key()
            def auth(claims, signer=private):
                return claims_for("Bearer " + jwt.encode(claims, signer, algorithm="RS256"))
            self.assertEqual(auth(base)["sub"], "alice")
            for change in ({"iss":"another"}, {"client_id":"another"}, {"token_use":"id"},
                           {"scope":""}, {"exp":int(time.time()) - 1}):
                with self.subTest(change=change), self.assertRaises(jwt.InvalidTokenError):
                    auth(dict(base, **change))
            with self.assertRaises(jwt.InvalidTokenError):
                auth(base, wrong)

            with patch.dict(os.environ, PDBI_INVITE_ONLY="true"):
                for groups in (None, [], "pdbi-dev-testers", ["other"]):
                    with self.subTest(groups=groups), self.assertRaises(jwt.InvalidTokenError):
                        auth(dict(base, **{"cognito:groups": groups}))
                self.assertEqual(auth(dict(base, **{"cognito:groups": ["pdbi-dev-testers"]}))["sub"], "alice")
