from scrapemirror_core.core.auth.keys import generate_api_key, hash_key


def test_generate_api_key_format():
    full_key, prefix, key_hash = generate_api_key()
    assert full_key.startswith("sm_live_")
    assert len(full_key) > 20
    assert prefix == full_key[:12]
    assert len(key_hash) == 64  # SHA-256


def test_hash_key_stable():
    full_key, _, _ = generate_api_key()
    h1 = hash_key(full_key)
    h2 = hash_key(full_key)
    assert h1 == h2


def test_hash_key_unique():
    k1, _, _ = generate_api_key()
    k2, _, _ = generate_api_key()
    assert hash_key(k1) != hash_key(k2)


def test_full_key_not_stored_in_prefix():
    full_key, prefix, key_hash = generate_api_key()
    # prefix should NOT contain the full key
    assert len(prefix) < len(full_key)
    # hash should be different from key
    assert key_hash != full_key
