"""Tests for step 3.3. The identity provider and the manifest system run in-process; each test makes its own
secret."""

import asyncio
import secrets
import time

import httpx2
import jwt
import pytest
from pydantic import SecretStr

from idp import ACCESS_TOKEN_TYPE, SIGNING_KEY, TOKEN_EXCHANGE, TOKEN_URL, FakeIdP
from main import (
    CLIENT_ID,
    ExchangeRefused,
    NotHeld,
    exchange,
    exchange_form,
    in_process,
    person_of,
    scopes_to_ask,
)
from manifests_api import MANIFESTS, ManifestsApi

SUPERVISOR = ("emp-2214", "A. Supervisor", "dock:read manifests:read", "DEP-MID")


def world():
    secret = SecretStr(secrets.token_urlsafe(24))
    # Who may exchange what, set as the customer's administrator would: the coordinator, for the manifest system.
    idp = FakeIdP(
        {CLIENT_ID: (secret.get_secret_value(), {"tracker:read", "dock:read"})}, exchanges={CLIENT_ID: {MANIFESTS}}
    )
    return secret, idp, ManifestsApi()


def swap(idp, manifests, secret, person_token, scopes=("manifests:read",), resource=MANIFESTS):
    async def go():
        async with in_process(idp, manifests) as http:
            return await exchange(http, secret, person_token, resource, list(scopes))

    return asyncio.run(go())


def loads_with(idp, manifests, token):
    async def go():
        async with in_process(idp, manifests) as http:
            return await http.get(f"{MANIFESTS}/loads", headers={"Authorization": f"Bearer {token}"})

    return asyncio.run(go())


# scopes_to_ask


def test_the_job_asks_only_for_its_own_scopes():
    assert scopes_to_ask(["dock:read", "manifests:read"], ["manifests:read"]) == ["manifests:read"]


def test_each_scope_once_and_sorted():
    assert scopes_to_ask(["b", "a", "c"], ["b", "a", "b"]) == ["a", "b"]


def test_a_scope_the_person_does_not_hold_is_refused_before_any_request():
    with pytest.raises(NotHeld) as raised:
        scopes_to_ask(["dock:read"], ["manifests:read", "dock:read", "loads:write"])
    assert str(raised.value) == (
        "The person does not hold loads:write, manifests:read, so the agent cannot get it for them."
    )


# exchange_form


def test_the_form_is_rfc_8693s_token_exchange():
    assert exchange_form("the-person-token", MANIFESTS, ["manifests:read", "x:read"]) == {
        "grant_type": TOKEN_EXCHANGE,
        "subject_token": "the-person-token",
        "subject_token_type": ACCESS_TOKEN_TYPE,
        "requested_token_type": ACCESS_TOKEN_TYPE,
        "resource": MANIFESTS,
        "scope": "manifests:read x:read",
    }


# exchange


def test_the_exchanged_token_is_for_the_person_through_the_coordinator_for_one_system():
    secret, idp, manifests = world()
    person_token = idp.person_token(*SUPERVISOR)
    narrow = swap(idp, manifests, secret, person_token)
    assert (narrow.sub, narrow.actor, narrow.scopes) == ("emp-2214", CLIENT_ID, ["manifests:read"])
    claims = jwt.decode(narrow.token.get_secret_value(), options={"verify_signature": False})
    assert claims["aud"] == MANIFESTS and "dock:read" not in claims["scope"]
    assert idp.requests[-1]["grant_type"] == TOKEN_EXCHANGE and idp.requests[-1]["client_auth"] == "basic"


def test_the_exchanged_token_never_outlives_the_persons_own():
    secret, idp, manifests = world()
    person_token = idp.person_token("emp-2214", "A. Supervisor", "manifests:read", "DEP-MID", minutes=2)
    narrow = swap(idp, manifests, secret, person_token)
    assert narrow.expires_at <= person_of(person_token)["exp"]


def test_the_manifest_system_sees_who_asked_and_who_acts_and_shows_her_depot_only():
    secret, idp, manifests = world()
    narrow = swap(idp, manifests, secret, idp.person_token(*SUPERVISOR))
    answer = loads_with(idp, manifests, narrow.token.get_secret_value())
    assert answer.status_code == 200 and {load["depot"] for load in answer.json()} == {"DEP-MID"}
    assert manifests.log == [{"sub": "emp-2214", "act": CLIENT_ID}]


def test_the_persons_own_token_does_not_open_the_manifest_system():
    # Her token is for the coordinator: passing it on would be token passthrough, and the system refuses it.
    secret, idp, manifests = world()
    assert loads_with(idp, manifests, idp.person_token(*SUPERVISOR)).status_code == 401


def test_the_identity_provider_refuses_a_scope_the_person_lacks():
    secret, idp, manifests = world()
    person_token = idp.person_token("emp-2214", "A. Supervisor", "dock:read", "DEP-MID")
    with pytest.raises(ExchangeRefused) as raised:
        swap(idp, manifests, secret, person_token)
    assert str(raised.value) == "The identity provider refused the exchange: invalid_scope."


def test_an_expired_person_token_cannot_be_exchanged():
    secret, idp, manifests = world()
    idp.clock = lambda: time.time() - 2 * 3600  # she signed in two hours ago, for an hour
    person_token = idp.person_token(*SUPERVISOR)
    idp.clock = time.time
    with pytest.raises(ExchangeRefused, match=r"^The identity provider refused the exchange: invalid_request\.$"):
        swap(idp, manifests, secret, person_token)


def test_a_wrong_secret_is_refused():
    _, idp, manifests = world()
    person_token = idp.person_token(*SUPERVISOR)
    with pytest.raises(ExchangeRefused, match="invalid_client"):
        swap(idp, manifests, SecretStr(secrets.token_urlsafe(24)), person_token)


# Each fault plays a misconfigured identity provider: a scope too many, another person or none, no actor or an actor
# that is not an object, a token signed with another key, for another system, for two systems, one that outlives
# the person's own token, or one from another issuer signed with the same key.
FAULTS = [
    "wider",
    "other-subject",
    "no-subject",
    "no-actor",
    "actor-as-text",
    "other-key",
    "other-audience",
    "two-audiences",
    "longer",
    "other-issuer",
]


@pytest.mark.parametrize("fault", FAULTS)
def test_a_token_that_is_not_what_was_asked_for_is_not_used(fault):
    secret, idp, manifests = world()
    person_token = idp.person_token(*SUPERVISOR)
    idp.faults.add(fault)
    with pytest.raises(ExchangeRefused) as raised:
        swap(idp, manifests, secret, person_token)
    assert (
        str(raised.value) == "The token is not for emp-2214 through acme-coordinator with manifests:read; not using it."
    )


def test_a_registered_program_that_may_not_act_for_people_is_refused():
    # Registered is not the same as allowed to act for this person: the confused deputy.
    secret, idp, manifests = world()
    other_secret = secrets.token_urlsafe(24)
    idp.clients["some-other-app"] = (other_secret, {"manifests:read"})
    person_token = idp.person_token(*SUPERVISOR)

    async def go():
        async with in_process(idp, manifests) as http:
            return await http.post(
                TOKEN_URL,
                data=exchange_form(person_token, MANIFESTS, ["manifests:read"]),
                auth=httpx2.BasicAuth("some-other-app", other_secret),
            )

    answer = asyncio.run(go())
    assert (answer.status_code, answer.json()) == (400, {"error": "unauthorized_client"}) and idp.issued == []


def test_the_coordinator_may_exchange_only_for_the_manifest_system():
    secret, idp, manifests = world()
    person_token = idp.person_token("emp-2214", "A. Supervisor", "tracker:read", "DEP-MID")
    with pytest.raises(ExchangeRefused) as raised:
        swap(
            idp,
            manifests,
            secret,
            person_token,
            scopes=("tracker:read",),
            resource="https://tracker.acme-freight.example",
        )
    assert str(raised.value) == "The identity provider refused the exchange: invalid_target."


@pytest.mark.parametrize(
    "reply",
    [
        httpx2.Response(502, text="<html>Bad gateway</html>"),
        httpx2.Response(400, json=["invalid_grant"]),
        httpx2.Response(400, json={}),
    ],
)
def test_an_error_reply_that_names_no_error_is_refused_with_no_reason(reply):
    secret, idp, _ = world()
    person_token = idp.person_token(*SUPERVISOR)

    async def go():
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(lambda request: reply)) as http:
            await exchange(http, secret, person_token, MANIFESTS, ["manifests:read"])

    with pytest.raises(Exception) as raised:  # a crash on the reply is a bug too
        asyncio.run(go())
    assert isinstance(raised.value, ExchangeRefused)
    assert str(raised.value) == "The identity provider refused the exchange: no reason."


@pytest.mark.parametrize(
    "reply",
    [
        httpx2.Response(200, json={}),
        httpx2.Response(200, json=["a-token"]),
        httpx2.Response(200, json={"access_token": 42}),
        httpx2.Response(200, text="<html>Signed in</html>"),
    ],
)
def test_a_200_with_no_token_in_it_is_refused(reply):
    secret, idp, _ = world()
    person_token = idp.person_token(*SUPERVISOR)

    async def go():
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(lambda request: reply)) as http:
            await exchange(http, secret, person_token, MANIFESTS, ["manifests:read"])

    with pytest.raises(Exception) as raised:  # a crash on the reply is a bug too
        asyncio.run(go())
    assert isinstance(raised.value, ExchangeRefused)
    assert str(raised.value) == (
        "The token is not for emp-2214 through acme-coordinator with manifests:read; not using it."
    )


def test_a_subject_token_that_is_not_an_access_token_is_refused_with_invalid_request():
    # An ID token says who signed in to an app; it is not an access token, so it cannot be exchanged.
    secret, idp, manifests = world()
    claims = jwt.decode(idp.person_token(*SUPERVISOR), options={"verify_signature": False})
    id_token = jwt.encode(claims, SIGNING_KEY, algorithm="RS256", headers={"typ": "JWT"})
    with pytest.raises(ExchangeRefused) as raised:
        swap(idp, manifests, secret, id_token)
    assert str(raised.value) == "The identity provider refused the exchange: invalid_request." and idp.issued == []


def test_a_broken_basic_header_is_an_unknown_client():
    _, idp, manifests = world()

    async def go():
        async with in_process(idp, manifests) as http:
            return await http.post(TOKEN_URL, data={"grant_type": "client_credentials"},
                                   headers={"Authorization": "Basic !!!not-base64"})  # fmt: skip

    answer = asyncio.run(go())
    assert (answer.status_code, answer.json()) == (401, {"error": "invalid_client"})


def test_the_manifest_system_refuses_an_actor_that_is_not_an_object():
    _, idp, manifests = world()
    claims = {"iss": "https://login.acme-freight.example", "aud": MANIFESTS, "sub": "emp-2214",
              "exp": int(time.time()) + 60, "scope": "manifests:read", "depot": "DEP-MID",
              "act": "acme-coordinator"}  # fmt: skip
    assert loads_with(idp, manifests, idp.sign(claims)).status_code == 401 and manifests.log == []


def test_a_wrong_secret_with_other_characters_is_an_unknown_client():
    _, idp, manifests = world()
    person_token = idp.person_token(*SUPERVISOR)
    with pytest.raises(ExchangeRefused, match="invalid_client"):
        swap(idp, manifests, SecretStr("mot-de-passe-\u00e9t\u00e9"), person_token)
