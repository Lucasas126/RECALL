from passlib.hash import argon2

TEST_PASSWORD = "test-password-123"
# Fixtures log in through the real `verify_password`, which reads the cost from the hash itself.
# A production-cost hash (64 MiB, 3 passes) costs ~0.1 s per login, and fixtures log in several
# clients per test, so the shared fixture hash uses the cheapest Argon2id parameters instead.
# Tests of hashing itself call `src.web.auth.hash_password` and still get the production cost.
TEST_PASSWORD_HASH = argon2.using(memory_cost=8, time_cost=1, parallelism=1).hash(TEST_PASSWORD)


def login(client, user_id: str):
    response = client.post(
        "/api/login",
        json={"user_id": user_id, "password": TEST_PASSWORD},
    )
    if response.status_code != 200:
        raise AssertionError(f"test login failed for {user_id!r}: {response.status_code} {response.text}")
    return response
