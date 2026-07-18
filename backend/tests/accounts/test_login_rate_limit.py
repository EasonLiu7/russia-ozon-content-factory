import hashlib

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError

from app.modules.accounts.service import LoginRateLimitUnavailable, RedisLoginRateLimiter


class FakeRedis:
    def __init__(self) -> None:
        self.values: dict[str, int] = {}
        self.ttls: dict[str, int] = {}

    def incr(self, key: str) -> int:
        value = self.values.get(key, 0) + 1
        self.values[key] = value
        return value

    def expire(self, key: str, seconds: int) -> bool:
        self.ttls[key] = seconds
        return True

    def get(self, key: str) -> int | None:
        return self.values.get(key)

    def delete(self, key: str) -> int:
        deleted = int(key in self.values)
        self.values.pop(key, None)
        self.ttls.pop(key, None)
        return deleted


class UnavailableRedis(FakeRedis):
    def incr(self, key: str) -> int:
        raise RedisConnectionError("redis is unavailable")


@pytest.fixture()
def redis_client() -> FakeRedis:
    return FakeRedis()


@pytest.fixture()
def rate_limiter(redis_client: FakeRedis) -> RedisLoginRateLimiter:
    return RedisLoginRateLimiter(redis_client=redis_client)


def test_source_address_is_limited_after_five_failures(rate_limiter: RedisLoginRateLimiter) -> None:
    for _ in range(5):
        rate_limiter.record_failure(email="owner@example.com", source="203.0.113.10")

    assert rate_limiter.is_limited(email="other@example.com", source="203.0.113.10")


def test_email_is_limited_after_ten_failures(rate_limiter: RedisLoginRateLimiter) -> None:
    for _ in range(10):
        rate_limiter.record_failure(email="owner@example.com", source="203.0.113.10")

    assert rate_limiter.is_email_limited("owner@example.com")


def test_success_clears_only_email_counter(
    rate_limiter: RedisLoginRateLimiter, redis_client: FakeRedis
) -> None:
    rate_limiter.record_failure(email="owner@example.com", source="203.0.113.10")

    rate_limiter.record_success(email="owner@example.com")

    assert not rate_limiter.is_email_limited("owner@example.com")
    assert len(redis_client.values) == 1


def test_rate_limit_keys_do_not_include_raw_email(
    rate_limiter: RedisLoginRateLimiter, redis_client: FakeRedis
) -> None:
    rate_limiter.record_failure(email=" Owner@Example.COM ", source="203.0.113.10")

    keys = set(redis_client.values)
    email_digest = hashlib.sha256(b"owner@example.com").hexdigest()
    assert all("owner@example.com" not in key for key in keys)
    assert any(email_digest in key for key in keys)
    assert all(redis_client.ttls[key] == 900 for key in keys)


def test_redis_unavailable_is_a_recoverable_error_without_a_bypass() -> None:
    rate_limiter = RedisLoginRateLimiter(redis_client=UnavailableRedis())

    with pytest.raises(LoginRateLimitUnavailable):
        rate_limiter.record_failure(email="owner@example.com", source="203.0.113.10")
