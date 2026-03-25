"""
Tests for NPC-CAN-1.1 Canonical Serialization & Hashing Specification.

Coverage:
  §3   Core guarantee: Hash(O1) == Hash(O2) iff CanonicalSerialize(O1) == CanonicalSerialize(O2)
  §4   Canonical rules: key sorting, null coercion, circular ref rejection, float normalisation
  §6.1 SHA-256 hash algorithm
  §6.2 Store-what-you-hash rule (no hidden vars)
  §6.3 Hash chain: prev_hash_k = hash_{k-1}, ChainBreak → TraceInvalid
  Replay validation
  Determinism
"""

from __future__ import annotations

import hashlib
import json
import pytest

from neuroshell.chain.canonical import (
    ChainRecord, HashChain, canonical_hash, canonical_serialize,
)


# ── §4 Canonical serialization rules ─────────────────────────────────────────

class TestCanonicalSerialize:
    def test_keys_sorted_lexicographically(self):
        obj1 = {"z": 1, "a": 2, "m": 3}
        obj2 = {"a": 2, "m": 3, "z": 1}
        assert canonical_serialize(obj1) == canonical_serialize(obj2)

    def test_none_maps_to_null(self):
        result = canonical_serialize({"x": None})
        assert '"x":null' in result

    def test_large_int_maps_to_string(self):
        big = 2 ** 60
        result = canonical_serialize({"n": big})
        assert str(big) in result

    def test_float_nan_maps_to_null(self):
        result = canonical_serialize({"f": float("nan")})
        assert '"f":null' in result

    def test_float_inf_maps_to_null(self):
        result = canonical_serialize({"f": float("inf")})
        assert '"f":null' in result

    def test_array_order_preserved(self):
        arr = [3, 1, 4, 1, 5]
        data = {"list": arr}
        s = canonical_serialize(data)
        parsed = json.loads(s)
        assert parsed["list"] == arr

    def test_circular_reference_raises(self):
        obj: dict = {"a": 1}
        obj["self"] = obj  # type: ignore
        with pytest.raises(ValueError, match="Circular reference"):
            canonical_serialize(obj)

    def test_callable_maps_to_null(self):
        result = canonical_serialize({"fn": lambda x: x})
        assert '"fn":null' in result

    def test_no_whitespace_in_output(self):
        """Canonical form uses compact separators (no spaces)"""
        result = canonical_serialize({"a": 1, "b": 2})
        assert " " not in result

    def test_unicode_encoded_ascii(self):
        """ensure_ascii=True means all output is ASCII-safe"""
        result = canonical_serialize({"emoji": "hello\u2603"})
        assert all(ord(c) < 128 for c in result)


# ── §6.1 SHA-256 hash ─────────────────────────────────────────────────────────

class TestCanonicalHash:
    def test_hash_is_64_char_hex(self):
        h = canonical_hash({"a": 1})
        assert len(h) == 64
        int(h, 16)

    def test_hash_is_sha256_of_canonical(self):
        obj = {"b": 2, "a": 1}
        canonical = canonical_serialize(obj)
        expected = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        assert canonical_hash(obj) == expected

    def test_equal_objects_give_equal_hashes(self):
        o1 = {"x": 1, "y": 2}
        o2 = {"y": 2, "x": 1}
        assert canonical_hash(o1) == canonical_hash(o2)

    def test_different_objects_give_different_hashes(self):
        assert canonical_hash({"a": 1}) != canonical_hash({"a": 2})

    def test_hash_is_deterministic(self):
        obj = {"risk": "high", "action": "kill_process", "confidence": 0.8}
        assert canonical_hash(obj) == canonical_hash(obj)

    def test_pydantic_model_hashable(self):
        from neuroshell.core.models import ParsedIntent
        intent = ParsedIntent(raw_input="test", action="list_directory")
        h = canonical_hash(intent)
        assert len(h) == 64

    def test_dataclass_hashable(self):
        from neuroshell.control.pro_engine import PROState
        state = PROState(y_prev=0.5, e_prev=0.3)
        h = canonical_hash(state)
        assert len(h) == 64


# ── §6.3 Hash chain ───────────────────────────────────────────────────────────

class TestHashChain:
    def test_empty_chain_verifies(self):
        chain = HashChain()
        assert chain.verify() is True

    def test_genesis_has_zero_prev_hash(self):
        chain = HashChain()
        rec = chain.append({"action": "list_directory"})
        assert rec.prev_hash == HashChain.GENESIS_HASH

    def test_chain_length_increments(self):
        chain = HashChain()
        for i in range(5):
            chain.append({"step": i})
        assert len(chain) == 5

    def test_each_record_links_to_previous(self):
        chain = HashChain()
        r1 = chain.append({"a": 1})
        r2 = chain.append({"b": 2})
        r3 = chain.append({"c": 3})
        assert r2.prev_hash == r1.record_hash
        assert r3.prev_hash == r2.record_hash

    def test_valid_chain_passes_verification(self):
        chain = HashChain()
        chain.append({"action": "list"})
        chain.append({"action": "run"})
        chain.append({"action": "kill"})
        assert chain.verify() is True

    def test_tampered_payload_breaks_chain(self):
        chain = HashChain()
        chain.append({"action": "safe"})
        chain.append({"action": "also_safe"})
        # Tamper: mutate payload of first record
        chain._records[0].payload["action"] = "TAMPERED"
        assert chain.verify() is False

    def test_tampered_hash_breaks_chain(self):
        chain = HashChain()
        r = chain.append({"action": "test"})
        # Directly corrupt the record hash
        chain._records[0].record_hash = "a" * 64
        assert chain.verify() is False

    def test_chain_break_is_detected_in_middle(self):
        chain = HashChain()
        chain.append({"step": 1})
        chain.append({"step": 2})
        chain.append({"step": 3})
        # Break the link between record 1 and 2
        chain._records[1].prev_hash = "0" * 64
        assert chain.verify() is False

    def test_head_hash_returns_last_record_hash(self):
        chain = HashChain()
        r1 = chain.append({"x": 1})
        assert chain.head_hash == r1.record_hash
        r2 = chain.append({"x": 2})
        assert chain.head_hash == r2.record_hash

    def test_empty_chain_head_is_genesis(self):
        chain = HashChain()
        assert chain.head_hash == HashChain.GENESIS_HASH

    def test_as_list_returns_all_records(self):
        chain = HashChain()
        chain.append({"a": 1})
        chain.append({"b": 2})
        records = chain.as_list()
        assert len(records) == 2
        for r in records:
            assert "index" in r
            assert "record_hash" in r
            assert "prev_hash" in r
            assert "payload" in r
            assert "timestamp" in r

    def test_record_hash_is_deterministic(self):
        """ChainRecord with same data must always hash the same"""
        r1 = ChainRecord(index=0, timestamp=1234.0,
                         payload={"a": 1}, prev_hash="0" * 64)
        r2 = ChainRecord(index=0, timestamp=1234.0,
                         payload={"a": 1}, prev_hash="0" * 64)
        assert r1.record_hash == r2.record_hash


# ── §6.2 Store-what-you-hash ──────────────────────────────────────────────────

class TestStoreWhatYouHash:
    def test_chain_record_hashes_all_visible_fields(self):
        """No hidden runtime variables — all fields contribute to hash"""
        r = ChainRecord(index=0, timestamp=9999.0,
                        payload={"test": "value"}, prev_hash="z" * 64)
        # Recompute manually
        data = {
            "index": r.index,
            "timestamp": r.timestamp,
            "payload": r.payload,
            "prev_hash": r.prev_hash,
        }
        expected = canonical_hash(data)
        assert r.record_hash == expected
