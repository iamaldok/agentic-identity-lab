"""Signing keys.

Each signer (issuer, gateway) generates a fresh P-256 key pair in memory when
its process starts. Nothing is written to disk and nothing is committed.
Verifiers fetch the public key over the compose network. Real key management
(rotation, storage, distribution, attestation of who gets a key) is out of scope.
"""
import uuid

import httpx
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

ALGORITHM = "ES256"


class SigningKey:
    def __init__(self):
        self._private = ec.generate_private_key(ec.SECP256R1())
        self.kid = uuid.uuid4().hex
        self.public_pem = self._private.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        ).decode()

    def sign(self, claims: dict) -> str:
        return jwt.encode(claims, self._private, algorithm=ALGORITHM, headers={"kid": self.kid})

    def published(self) -> dict:
        return {"kid": self.kid, "pem": self.public_pem, "alg": ALGORITHM}


class RemoteKey:
    """Public key of another component, fetched from its /keys endpoint."""

    def __init__(self, base_url: str):
        self._url = f"{base_url}/keys"
        self._key = None

    def for_token(self, token: str) -> str:
        kid = jwt.get_unverified_header(token).get("kid")
        # Refetch when the signer restarted and now uses a new key.
        if self._key is None or self._key["kid"] != kid:
            self._key = httpx.get(self._url, timeout=5).json()
        if self._key["kid"] != kid:
            raise jwt.InvalidKeyError("unknown signing key")
        return self._key["pem"]
