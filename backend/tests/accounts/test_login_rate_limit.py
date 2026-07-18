import hashlib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from threading import Lock

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError

from app.modules.accounts.service import (
    RATE_LIMIT_INCREMENT_LUA,
    LoginRateLimitUnavailable,
    RedisLoginRateLimiter,
)


@dataclass(frozen=True)
class EvalCall:
    script: str
    numkeys: int
    key: str
    ttl_seconds: int


class AtomicFakeRedis:
    def __init__(self) -> None:
        self.values: dict[str, int] = {}
        self.ttls: dict[str, int] = {}
        self.eval_calls: list[EvalCall] = []
        self._lock = Lock()

    def eval(self, script: str, numkeys: int, key: str, ttl_seconds: int) -> int:
        with self._lock:
            self.eval_calls.append(EvalCall(script, numkeys, key, ttl_seconds))
            value = self.values.get(key, 0) + 1
            self.values[key] = value
            if value == 1:
                self.ttls[key] = ttl_seconds
            return value

    def get(self, key: str) -> int | None:
        return self.values.get(key)

    def delete(self, key: str) -> int:
        deleted = int(key in self.values)
        self.values.pop(key, None)
        self.ttls.pop(key, None)
        return deleted


class UnavailableRedis(AtomicFakeRedis):
    def eval(self, script: str, numkeys: int, key: str, ttl_seconds: int) -> int:
        raise RedisConnectionError("redis is unavailable")


@pytest.fixture()
def redis_client() -> AtomicFakeRedis:
    return AtomicFakeRedis()


@pytest.fixture()
def rate_limiter(redis_client: AtomicFakeRedis) -> RedisLoginRateLimiter:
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
    rate_limiter: RedisLoginRateLimiter, redis_client: AtomicFakeRedis
) -> None:
    rate_limiter.record_failure(email="owner@example.com", source="203.0.113.10")

    rate_limiter.record_success(email="owner@example.com")

    assert not rate_limiter.is_email_limited("owner@example.com")
    assert len(redis_client.values) == 1


def test_rate_limit_keys_do_not_include_raw_email(
    rate_limiter: RedisLoginRateLimiter, redis_client: AtomicFakeRedis
) -> None:
    rate_limiter.record_failure(email=" Owner@Example.COM ", source="203.0.113.10")

    keys = set(redis_client.values)
    email_digest = hashlib.sha256(b"owner@example.com").hexdigest()
    assert all("owner@example.com" not in key for key in keys)
    assert any(email_digest in key for key in keys)
    assert all(redis_client.ttls[key] == 900 for key in keys)


def test_failure_counter_uses_atomic_eval_with_a_fifteen_minute_ttl(
    rate_limiter: RedisLoginRateLimiter, redis_client: AtomicFakeRedis
) -> None:
    rate_limiter.record_failure(email="owner@example.com", source="203.0.113.10")

    assert len(redis_client.eval_calls) == 2
    assert all(call.script == RATE_LIMIT_INCREMENT_LUA for call in redis_client.eval_calls)
    assert all(call.numkeys == 1 for call in redis_client.eval_calls)
    assert all(call.ttl_seconds == 900 for call in redis_client.eval_calls)
    assert all(redis_client.ttls[call.key] == 900 for call in redis_client.eval_calls)
    assert not hasattr(redis_client, "incr")
    assert not hasattr(redis_client, "expire")


def test_parallel_source_failures_are_limited_at_the_fifth_failure(
    rate_limiter: RedisLoginRateLimiter
) -> None:
    with ThreadPoolExecutor(max_workers=5) as executor:
        list(
            executor.map(
                lambda index: rate_limiter.record_failure(
                    email=f"owner{index}@example.com", source="203.0.113.10"
                ),
                range(5),
            )
        )

    assert rate_limiter.is_limited(email="other@example.com", source="203.0.113.10")


def test_redis_unavailable_is_a_recoverable_error_without_a_bypass() -> None:
    rate_limiter = RedisLoginRateLimiter(redis_client=UnavailableRedis())

    with pytest.raises(LoginRateLimitUnavailable):
        rate_limiter.record_failure(email="owner@example.com", source="203.0.113.10")
