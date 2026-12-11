import itertools

import pytest
from nacl.exceptions import CryptoError

from core import shamir
from core.crypto import (CryptoManager, InvalidDID, did_from_public_key, pad, unpad, verify,
                         verify_key_from_did)
from core.identity import IdentityManager
from core.path_router import PathRouter
from core.sharding import ShardAssembler, shred


@pytest.mark.parametrize("k,n", [(2, 2), (2, 3), (3, 5)])
def test_any_k_shares_recover_the_secret(k, n):
    secret = bytes(range(256))
    for subset in itertools.combinations(shamir.split(secret, k, n), k):
        assert shamir.combine(list(subset)) == secret


def test_one_share_says_nothing_about_the_secret():
    # Over many splits of the same byte, a single share takes every value.
    seen = {shamir.split(b"A", 2, 2)[0][1] for _ in range(6000)}
    assert len(seen) == 256


def test_too_few_shares_do_not_open_the_message():
    alice, bob = CryptoManager(), CryptoManager()
    shares = shamir.split(alice.encrypt("secret", bob.did), 2, 3)
    with pytest.raises((CryptoError, ValueError)):
        bob.decrypt(shamir.combine(shares[:1]), alice.did)


def test_gf256_is_the_aes_field():
    assert shamir._mul(0x57, 0x83) == 0xC1  # worked example in FIPS 197


def test_encryption_needs_only_the_did():
    alice, bob, eve = CryptoManager(), CryptoManager(), CryptoManager()
    ciphertext = alice.encrypt("héllo 👋", bob.did)
    assert bob.decrypt(ciphertext, alice.did) == "héllo 👋"
    with pytest.raises(CryptoError):
        eve.decrypt(ciphertext, alice.did)
    with pytest.raises(CryptoError):
        bob.decrypt(ciphertext, eve.did)
    with pytest.raises(CryptoError):
        bob.decrypt(ciphertext[:-1] + bytes([ciphertext[-1] ^ 1]), alice.did)


def test_length_is_hidden_and_padding_round_trips():
    alice, bob = CryptoManager(), CryptoManager()
    assert len(alice.encrypt("a", bob.did)) == len(alice.encrypt("a" * 200, bob.did))
    for body in (b"", b"x", b"x" * 255, b"x" * 256, b"ends in zero\0\0", b"\x80\0"):
        assert unpad(pad(body)) == body


def test_signatures_cover_every_field():
    alice = CryptoManager()
    signed = alice.sign({"a": 1, "b": "x"})
    assert verify(signed, alice.did)
    assert not verify({**signed, "a": 2}, alice.did)
    assert not verify({**signed, "extra": 1}, alice.did)
    assert not verify(signed, CryptoManager().did)
    assert not verify({"a": 1}, alice.did)


@pytest.mark.parametrize("did", ["", "hello", "did:key:z", "did:key:z0OIl", "did:key:z6Mk",
                                 "did:web:example.com", None, "did:key:z" + "9" * 5000])
def test_bad_dids_are_rejected(did):
    with pytest.raises(InvalidDID):
        verify_key_from_did(did)


def test_did_round_trips():
    did = "did:key:z6MkhaXgBZDvotDkL5257faiztiGiC2QtKLGpbnnEGta2doK"  # from the did:key spec
    assert did_from_public_key(bytes(verify_key_from_did(did))) == did


def test_assembler_ignores_repeats_and_checks_the_result():
    alice, bob = CryptoManager(), CryptoManager()
    first, second = shred(alice, "hi", bob.did, "m1", 2, 2)
    assembler = ShardAssembler()
    assert assembler.add(bob, first) is None
    assert assembler.add(bob, first) is None
    assert assembler.add(bob, second) == "hi"

    assert assembler.add(bob, first) is None
    with pytest.raises(CryptoError):
        assembler.add(bob, {**second, "data": first["data"]})


def test_shares_of_two_attempts_are_not_mixed():
    alice, bob = CryptoManager(), CryptoManager()
    old, new = (shred(alice, "hi", bob.did, "m1", 2, 2) for _ in range(2))
    assembler = ShardAssembler()
    assert assembler.add(bob, old[0]) is None
    assert assembler.add(bob, new[1]) is None
    assert assembler.add(bob, new[0]) == "hi"


def diamond():
    router = PathRouter()
    router.set_topology(list("ABRS"), [("A", "R"), ("A", "S"), ("R", "B"), ("S", "B")])
    return router


def test_shares_take_paths_with_no_common_relay():
    assert sorted(diamond().disjoint_paths("A", "B", 2)) == [["R", "B"], ["S", "B"]]


def test_router_avoids_a_failing_relay_then_forgives_it():
    router = diamond()
    router.record(["R", "B"], ok=False)
    assert router.paths("A", "B")[0] == ["S", "B"]
    router.record(["S", "B"], ok=False)
    router.record(["R", "B"], ok=True)
    assert router.paths("A", "B")[0] == ["R", "B"]


def test_no_path_to_unknown_or_cut_off_nodes():
    router = PathRouter()
    router.set_topology(["A", "B"], [])
    assert router.paths("A", "B") == router.paths("A", "Z") == router.paths("A", "A") == []


def test_accounts_are_sealed_with_the_password(tmp_path):
    ids = IdentityManager(str(tmp_path), "Node")
    relay_did = ids.did
    crypto = ids.create_user("Alice", "correct horse")
    assert crypto.did != relay_did
    assert ids.unlock_user("alice", "correct horse")[0].did == crypto.did
    for alias, password in (("Alice", "wrong horse"), ("Nobody", "correct horse")):
        with pytest.raises(ValueError, match="Wrong name or password"):
            ids.unlock_user(alias, password)
    with pytest.raises(ValueError, match="already registered"):
        ids.create_user("ALICE", "another one")
    ids.activate(crypto, "Alice")
    ids.save_message("m1", relay_did, "top secret text", True, "sending")
    raw = (tmp_path / "mercury.db").read_bytes()
    assert crypto.seed not in raw
    assert b"top secret text" not in raw
    # A restarted node keeps its relay identity and the account.
    again = IdentityManager(str(tmp_path), "Node")
    assert again.did == relay_did
    again.activate(*again.unlock_user("Alice", "correct horse"))
    assert again.history(relay_did)[0]["text"] == "top secret text"
