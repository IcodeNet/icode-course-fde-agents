"""Tests for step 3.2. The identity provider and the tracker run in-process; each test makes its own secret, and
time is a number the test chooses."""

import asyncio
import logging
import secrets
import time

import httpx2
import pytest
from pydantic import SecretStr

from idp import CLIENT_CREDENTIALS, ISSUER, TOKEN_SECONDS, TOKEN_URL, FakeIdP
from main import (
    CLIENT_ID,
    MARGIN_SECONDS,
    SECRET_VARIABLE,
    CachedToken,
    MissingSecret,
    TokenRefused,
    TokenSource,
    WrongSystem,
    call,
    client_secret,
    fetch_token,
    in_process,
    still_good,
)
from tracker_api import TRACKER, TrackerApi

T0 = float(int(time.time()))  # now: the tracker checks expiry against the real clock
LATE_URL = f"{TRACKER}/lorries/late"


class Clock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> float:
        return self.now


def world(scopes=frozenset({"tracker:read"})):
    secret = SecretStr(secrets.token_urlsafe(24))
    clock = Clock()
    idp = FakeIdP({CLIENT_ID: (secret.get_secret_value(), set(scopes))}, clock=clock)
    return secret, clock, idp, TrackerApi()


def run(coroutine):
    return asyncio.run(coroutine)


# client_secret


def test_the_secret_comes_from_the_environment_and_never_shows_when_printed():
    value = secrets.token_urlsafe(24)
    secret = client_secret({SECRET_VARIABLE: value})
    assert secret.get_secret_value() == value
    assert value not in str(secret) and value not in repr(secret)


@pytest.mark.parametrize("environ", [{}, {SECRET_VARIABLE: ""}, {SECRET_VARIABLE: "   "}])
def test_a_missing_or_blank_secret_says_where_it_belongs(environ):
    with pytest.raises(MissingSecret) as raised:
        client_secret(environ)
    assert str(raised.value) == (
        "Set ACME_COORDINATOR_CLIENT_SECRET in the environment, from the secret store. It is never kept in a file."
    )


def test_spaces_around_the_secret_are_not_part_of_it():
    value = secrets.token_urlsafe(24)
    assert client_secret({SECRET_VARIABLE: f" {value}\n"}).get_secret_value() == value


# fetch_token


def test_a_token_comes_by_the_client_credentials_grant_for_one_system():
    secret, _, idp, tracker = world()

    async def go():
        async with in_process(idp, tracker) as http:
            return await fetch_token(http, secret, TRACKER, ["tracker:read"], T0)

    token = run(go())
    assert idp.requests == [
        {
            "grant_type": CLIENT_CREDENTIALS,
            "resource": TRACKER,
            "scope": "tracker:read",
            "client_auth": "basic",
            "secret_in_form": "no",
        }
    ]
    assert (token.expires_at, token.scope) == (T0 + TOKEN_SECONDS, "tracker:read")
    assert idp.issued[0]["aud"] == TRACKER and idp.issued[0]["sub"] == CLIENT_ID


def test_the_secret_travels_in_the_authorization_header_not_the_form():
    secret, _, idp, tracker = world()

    async def go():
        async with in_process(idp, tracker) as http:
            await fetch_token(http, secret, TRACKER, ["tracker:read"], T0)

    run(go())
    assert idp.requests[0]["client_auth"] == "basic" and "client_id" not in idp.requests[0]
    assert idp.requests[0]["secret_in_form"] == "no"  # one way only: RFC 6749 section 2.3 allows no second


def test_the_identity_provider_refuses_a_secret_sent_two_ways():
    secret, _, idp, tracker = world()

    async def go():
        async with in_process(idp, tracker) as http:
            return await http.post(
                TOKEN_URL,
                data={"grant_type": CLIENT_CREDENTIALS, "resource": TRACKER, "scope": "tracker:read",
                      "client_id": CLIENT_ID, "client_secret": secret.get_secret_value()},
                auth=httpx2.BasicAuth(CLIENT_ID, secret.get_secret_value()),
            )  # fmt: skip

    answer = run(go())
    assert (answer.status_code, answer.json()) == (400, {"error": "invalid_request"}) and idp.issued == []
    assert idp.requests[0]["client_auth"] == "both"


@pytest.mark.parametrize(
    "reply",
    [
        httpx2.Response(502, text="<html>Bad gateway</html>"),
        httpx2.Response(400, json=["invalid_client"]),
        httpx2.Response(401, json={}),
    ],
)
def test_an_error_reply_that_names_no_error_is_refused_with_no_reason(reply):
    secret = SecretStr(secrets.token_urlsafe(24))

    async def go():
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(lambda request: reply)) as http:
            await fetch_token(http, secret, TRACKER, ["tracker:read"], T0)

    with pytest.raises(Exception) as raised:  # a crash on the reply is a bug too
        run(go())
    assert isinstance(raised.value, TokenRefused)
    assert str(raised.value) == "The identity provider refused acme-coordinator: no reason."


def test_a_wrong_secret_is_refused_without_repeating_it():
    _, _, idp, tracker = world()
    wrong = SecretStr(secrets.token_urlsafe(24))

    async def go():
        async with in_process(idp, tracker) as http:
            await fetch_token(http, wrong, TRACKER, ["tracker:read"], T0)

    with pytest.raises(TokenRefused) as raised:
        run(go())
    assert str(raised.value) == "The identity provider refused acme-coordinator: invalid_client."


def test_a_scope_the_coordinator_may_not_have_is_refused():
    secret, _, idp, tracker = world()

    async def go():
        async with in_process(idp, tracker) as http:
            await fetch_token(http, secret, TRACKER, ["tracker:read", "dock:read"], T0)

    with pytest.raises(TokenRefused, match=r"^The identity provider refused acme-coordinator: invalid_scope\.$"):
        run(go())


def test_the_token_is_hidden_when_printed():
    secret, _, idp, tracker = world()

    async def go():
        async with in_process(idp, tracker) as http:
            return await fetch_token(http, secret, TRACKER, ["tracker:read"], T0)

    token = run(go())
    raw = token.value.get_secret_value()
    assert raw.count(".") == 2 and raw not in repr(token) and raw not in str(token)


# still_good


def test_no_token_is_not_good():
    assert still_good(None, T0) is False


def test_a_token_is_good_until_the_margin_before_it_expires():
    token = CachedToken(value=SecretStr("t"), expires_at=T0 + 300, scope="tracker:read")
    assert still_good(token, T0 + 300 - MARGIN_SECONDS - 1) is True
    assert still_good(token, T0 + 300 - MARGIN_SECONDS) is False
    assert still_good(token, T0 + 301) is False


# TokenSource with fetch_token and still_good


def test_the_token_is_kept_and_asked_for_again_only_near_its_expiry():
    secret, clock, idp, tracker = world()

    async def go():
        async with in_process(idp, tracker) as http:
            source = TokenSource(http, secret, TRACKER, ["tracker:read"], clock)
            first = await source.token()
            clock.now = T0 + TOKEN_SECONDS - MARGIN_SECONDS - 1
            same = await source.token()
            clock.now = T0 + TOKEN_SECONDS - MARGIN_SECONDS
            fresh = await source.token()
            return first, same, fresh

    first, same, fresh = run(go())
    assert first == same != fresh and len(idp.requests) == 2


# call


def test_a_call_carries_the_token_and_reuses_it():
    secret, clock, idp, tracker = world()

    async def go():
        async with in_process(idp, tracker) as http:
            source = TokenSource(http, secret, TRACKER, ["tracker:read"], clock)
            return [await call(http, source, LATE_URL) for _ in range(3)]

    answers = run(go())
    assert [a.status_code for a in answers] == [200, 200, 200] and answers[0].json()[0]["vehicle"] == "ACME-104"
    assert len(idp.requests) == 1 and tracker.seen == 3


def test_a_withdrawn_token_is_replaced_once_and_the_call_succeeds():
    secret, clock, idp, tracker = world()

    async def go():
        async with in_process(idp, tracker) as http:
            source = TokenSource(http, secret, TRACKER, ["tracker:read"], clock)
            await call(http, source, LATE_URL)
            tracker.revoked.add(idp.issued[-1]["jti"])
            return await call(http, source, LATE_URL)

    answer = run(go())
    assert answer.status_code == 200 and len(idp.requests) == 2 and tracker.seen == 3


def test_a_second_401_is_returned_not_retried_for_ever():
    secret, clock, idp, tracker = world()
    tracker.revoked.update(f"tok-{n}" for n in range(1, 10))  # every token the provider will issue

    async def go():
        async with in_process(idp, tracker) as http:
            source = TokenSource(http, secret, TRACKER, ["tracker:read"], clock)
            return await call(http, source, LATE_URL)

    answer = run(go())
    assert answer.status_code == 401 and tracker.seen == 2 and len(idp.requests) == 2


def test_nothing_logged_holds_the_secret_or_a_token(caplog):
    secret, clock, idp, tracker = world()

    async def go():
        async with in_process(idp, tracker) as http:
            source = TokenSource(http, secret, TRACKER, ["tracker:read"], clock)
            await call(http, source, LATE_URL)
            first = await source.token()
            tracker.revoked.add(idp.issued[-1]["jti"])
            await call(http, source, LATE_URL)
            return source, [first, await source.token()]

    with caplog.at_level(logging.DEBUG):
        source, tokens = run(go())
    text = caplog.text + repr(source)
    assert f"Got a token for {TRACKER}, valid for {TOKEN_SECONDS} s" in caplog.text
    assert secret.get_secret_value() not in text
    assert len(set(tokens)) == 2 and not any(token in text for token in tokens)  # the withdrawn one and its successor


def test_calls_made_at_the_same_time_share_one_token_request():
    secret, clock, idp, tracker = world()

    async def go():
        async with in_process(idp, tracker) as http:
            source = TokenSource(http, secret, TRACKER, ["tracker:read"], clock)
            return await asyncio.gather(*(call(http, source, LATE_URL) for _ in range(3)))

    assert [answer.status_code for answer in run(go())] == [200, 200, 200] and len(idp.requests) == 1


def test_forget_drops_only_the_token_it_is_given():
    secret, clock, idp, tracker = world()

    async def go():
        async with in_process(idp, tracker) as http:
            source = TokenSource(http, secret, TRACKER, ["tracker:read"], clock)
            kept = await source.token()
            source.forget("an-older-token")  # a late 401 for a token already replaced
            assert await source.token() == kept and len(idp.requests) == 1
            source.forget(kept)
            return kept, await source.token()

    kept, fresh = run(go())
    assert fresh != kept and len(idp.requests) == 2


def test_a_401_forgets_the_token_that_was_sent():
    secret, clock, idp, tracker = world()
    forgotten: list[str] = []

    class Recording(TokenSource):
        def forget(self, token):
            forgotten.append(token)
            super().forget(token)

    async def go():
        async with in_process(idp, tracker) as http:
            source = Recording(http, secret, TRACKER, ["tracker:read"], clock)
            sent = await source.token()
            tracker.revoked.add(idp.issued[-1]["jti"])
            await call(http, source, LATE_URL)
            return sent

    assert forgotten == [run(go())]


@pytest.mark.parametrize(
    "reply",
    [
        httpx2.Response(200, json={}),
        httpx2.Response(200, json=["a-token"]),
        httpx2.Response(200, json={"access_token": "t", "expires_in": "300", "scope": "tracker:read"}),
        httpx2.Response(200, text="<html>Signed in</html>"),
    ],
)
def test_a_200_with_no_token_in_it_is_refused(reply):
    secret = SecretStr(secrets.token_urlsafe(24))

    async def go():
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(lambda request: reply)) as http:
            await fetch_token(http, secret, TRACKER, ["tracker:read"], T0)

    with pytest.raises(Exception) as raised:  # a crash on the reply is a bug too
        run(go())
    assert isinstance(raised.value, TokenRefused)
    assert str(raised.value) == "The identity provider refused acme-coordinator: no token in the answer."


@pytest.mark.parametrize("status", [403, 500])
def test_an_answer_a_new_token_cannot_fix_is_not_retried(status):
    secret, clock, idp, _ = world()
    seen: list[str] = []

    def tracker(request):
        seen.append(request.headers["authorization"])
        return httpx2.Response(status, json={"error": "insufficient_scope" if status == 403 else "server_error"})

    async def go():
        mounts = {ISSUER: httpx2.ASGITransport(app=idp.app), TRACKER: httpx2.MockTransport(tracker)}
        async with httpx2.AsyncClient(mounts=mounts) as http:
            source = TokenSource(http, secret, TRACKER, ["tracker:read"], clock)
            return await call(http, source, LATE_URL)

    assert run(go()).status_code == status and len(seen) == 1 and len(idp.requests) == 1


def test_the_token_goes_only_to_the_system_it_is_for():
    secret, clock, idp, tracker = world()
    elsewhere: list[str] = []  # a host that only looks like the tracker's, played in the test, never the network

    def record(request):
        elsewhere.append(request.headers.get("authorization", ""))
        return httpx2.Response(200, json=[])

    async def go():
        mounts = {
            ISSUER: httpx2.ASGITransport(app=idp.app),
            TRACKER: httpx2.ASGITransport(app=tracker.app),
            "https://tracker.acme-freight.example.evil.example": httpx2.MockTransport(record),
        }
        async with httpx2.AsyncClient(mounts=mounts) as http:
            source = TokenSource(http, secret, TRACKER, ["tracker:read"], clock)
            await call(http, source, "https://tracker.acme-freight.example.evil.example/lorries/late")

    with pytest.raises(WrongSystem) as raised:
        run(go())
    assert elsewhere == []
    assert str(raised.value) == (
        "https://tracker.acme-freight.example.evil.example/lorries/late is not on "
        "https://tracker.acme-freight.example, so its token is not sent there."
    )
    assert idp.requests == [] and tracker.seen == 0
