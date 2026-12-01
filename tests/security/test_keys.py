import pytest

from nexus.security.keys import (
    KEY_PREFIX,
    generate_api_key,
    hash_secret,
    split_api_key,
    verify_key,
)


def test_generate_format():
    key = generate_api_key()
    assert key.startswith(f"{KEY_PREFIX}_")
    prefix, secret = split_api_key(key)
    assert len(prefix) == 16
    assert len(secret) == 64


def test_keys_unique():
    keys = {generate_api_key() for _ in range(100)}
    assert len(keys) == 100


def test_hash_deterministic():
    assert hash_secret("abc", "pepper") == hash_secret("abc", "pepper")
    assert hash_secret("abc", "pepper") != hash_secret("abc", "different")


def test_verify_ok():
    key = generate_api_key()
    _, secret = split_api_key(key)
    assert verify_key(key, hash_secret(secret, "p"), "p") is True


def test_verify_wrong_secret():
    key = generate_api_key()
    other = generate_api_key()
    _, other_secret = split_api_key(other)
    assert verify_key(key, hash_secret(other_secret, "p"), "p") is False


def test_verify_malformed():
    assert verify_key("garbage", "hash", "p") is False


def test_split_rejects_bad():
    with pytest.raises(ValueError):
        split_api_key("not_a_key")
    with pytest.raises(ValueError):
        split_api_key("wrong_aaaaaaaaaaaaaaaa_" + "aa" * 32)
