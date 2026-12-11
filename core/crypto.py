"""Keys, did:key identifiers, encryption and signatures for one identity.

An identity is a single Ed25519 key. Its public half *is* the DID, and the
Curve25519 key used for encryption is derived from it. Knowing someone's DID is
therefore enough to encrypt to them and to verify what they sign, so there is no
key exchange that a relay could tamper with.
"""

import base64
import json

from nacl.bindings import crypto_core_ed25519_is_valid_point
from nacl.exceptions import BadSignatureError, CryptoError
from nacl.public import Box
from nacl.secret import SecretBox
from nacl.signing import SigningKey, VerifyKey
from nacl.hash import blake2b
from nacl.encoding import RawEncoder

_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_ED25519_PREFIX = b"\xed\x01"
_DID_PREFIX = "did:key:z"
PAD_BLOCK = 256


class InvalidDID(ValueError):
    pass


def _b58encode(data: bytes) -> str:
    n = int.from_bytes(data, "big")
    out = ""
    while n:
        n, r = divmod(n, 58)
        out = _ALPHABET[r] + out
    return "1" * (len(data) - len(data.lstrip(b"\0"))) + out


def _b58decode(text: str) -> bytes:
    n = 0
    for ch in text:
        i = _ALPHABET.find(ch)
        if i < 0:
            raise InvalidDID("not a valid did:key")
        n = n * 58 + i
    body = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return b"\0" * (len(text) - len(text.lstrip("1"))) + body


def did_from_public_key(public_key: bytes) -> str:
    return _DID_PREFIX + _b58encode(_ED25519_PREFIX + public_key)


def verify_key_from_did(did: str) -> VerifyKey:
    if not isinstance(did, str) or not did.startswith(_DID_PREFIX) or len(did) > 100:
        raise InvalidDID("A Mercury ID starts with did:key:z")
    raw = _b58decode(did[len(_DID_PREFIX):])
    if len(raw) != 34 or raw[:2] != _ED25519_PREFIX:
        raise InvalidDID("This did:key is not an Ed25519 identity")
    if not crypto_core_ed25519_is_valid_point(raw[2:]):
        raise InvalidDID("This did:key does not contain a valid public key")
    return VerifyKey(raw[2:])


def _canonical(fields: dict) -> bytes:
    unsigned = {k: v for k, v in fields.items() if k != "sig"}
    return json.dumps(unsigned, sort_keys=True, separators=(",", ":")).encode()


def verify(fields: dict, did: str) -> bool:
    """Check the `sig` field over every other field against the DID's key."""
    try:
        sig = base64.b64decode(fields["sig"], validate=True)
        verify_key_from_did(did).verify(_canonical(fields), sig)
        return True
    except (KeyError, ValueError, TypeError, BadSignatureError):
        return False


def pad(data: bytes) -> bytes:
    """Pad to a multiple of PAD_BLOCK so length does not reveal the message."""
    padded = data + b"\x80"
    return padded + b"\0" * (-len(padded) % PAD_BLOCK)


def unpad(data: bytes) -> bytes:
    body = data.rstrip(b"\0")
    if not body.endswith(b"\x80"):
        raise CryptoError("bad padding")
    return body[:-1]


class CryptoManager:
    def __init__(self, seed: bytes | None = None):
        self._signing_key = SigningKey(seed) if seed else SigningKey.generate()
        self._private_key = self._signing_key.to_curve25519_private_key()
        self.did = did_from_public_key(bytes(self._signing_key.verify_key))
        storage_key = blake2b(self.seed, digest_size=32, person=b"mercury-storage",
                              encoder=RawEncoder)
        self._storage = SecretBox(storage_key)

    @property
    def seed(self) -> bytes:
        return bytes(self._signing_key)

    def _box(self, did: str) -> Box:
        return Box(self._private_key, verify_key_from_did(did).to_curve25519_public_key())

    def encrypt(self, plaintext: str, recipient_did: str) -> bytes:
        """Encrypt and authenticate. PyNaCl picks a random nonce per message."""
        return bytes(self._box(recipient_did).encrypt(pad(plaintext.encode())))

    def decrypt(self, ciphertext: bytes, sender_did: str) -> str:
        """Raises CryptoError if it was altered or is not from sender_did."""
        return unpad(self._box(sender_did).decrypt(ciphertext)).decode()

    def sign(self, fields: dict) -> dict:
        sig = self._signing_key.sign(_canonical(fields)).signature
        return {**fields, "sig": base64.b64encode(sig).decode()}

    def seal_local(self, text: str) -> bytes:
        """Encrypt something for this identity's own database."""
        return bytes(self._storage.encrypt(text.encode()))

    def open_local(self, blob: bytes) -> str:
        return self._storage.decrypt(blob).decode()
