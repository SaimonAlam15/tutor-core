"""Password hashing and token helpers. No database."""
import hashlib
import uuid

import jwt
import pytest

from app.accounts.security import (create_access_token, decode_access_token, hash_password,
                                   new_refresh_token, verify_password)
from app.core.config import Settings

SECRET = "test-secret-that-is-at-least-32-bytes-long"


@pytest.fixture
def settings() -> Settings:
    return Settings(_env_file=None, jwt_secret=SECRET)


def test_password_hash_is_argon2id_and_verifies():
    hashed = hash_password("correct-horse-battery")

    assert hashed.startswith("$argon2id$")
    assert verify_password("correct-horse-battery", hashed)
    assert not verify_password("wrong-horse-battery", hashed)


def test_access_token_round_trip(settings):
    user_id = uuid.uuid4()

    claims = decode_access_token(create_access_token(user_id, "parent", settings), settings)

    assert claims["sub"] == str(user_id)
    assert claims["role"] == "parent"
    assert claims["type"] == "access"


def test_expired_access_token_is_rejected():
    settings = Settings(_env_file=None, access_token_minutes=-1, jwt_secret=SECRET)
    token = create_access_token(uuid.uuid4(), "student", settings)

    with pytest.raises(jwt.ExpiredSignatureError):
        decode_access_token(token, settings)


def test_token_signed_with_another_secret_is_rejected(settings):
    other = Settings(_env_file=None, jwt_secret="a-different-secret-also-32-bytes-long!!")
    token = create_access_token(uuid.uuid4(), "student", other)

    with pytest.raises(jwt.InvalidSignatureError):
        decode_access_token(token, settings)


def test_token_of_another_type_is_rejected(settings):
    # correctly signed, but minted for some other purpose (e.g. a future invite link)
    token = jwt.encode({"sub": str(uuid.uuid4()), "role": "student", "type": "invite"},
                       SECRET, algorithm="HS256")

    with pytest.raises(jwt.InvalidTokenError, match="not an access token"):
        decode_access_token(token, settings)


def test_unsigned_token_is_rejected(settings):
    forged = jwt.encode({"sub": str(uuid.uuid4()), "role": "parent", "type": "access"},
                        key=None, algorithm="none")

    # the specific error proves the algorithm allow-list is what blocked it
    with pytest.raises(jwt.InvalidAlgorithmError):
        decode_access_token(forged, settings)


def test_new_refresh_token_returns_raw_value_and_its_sha256():
    raw, token_hash = new_refresh_token()

    assert len(raw) >= 40
    assert token_hash == hashlib.sha256(raw.encode()).hexdigest()
    assert token_hash != raw
    assert new_refresh_token()[0] != raw
