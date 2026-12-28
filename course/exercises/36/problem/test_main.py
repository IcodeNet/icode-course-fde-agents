"""Tests for step 3.4. The identity provider and both MCP servers run in-process; each test makes its own secret."""

import asyncio
import secrets

import httpx2
import pytest
from mcp.client.oauth import ClientCredentialsAuth, OAuthError
from pydantic import SecretStr

from idp import ISSUER, FakeIdP
from main import (
    CLIENT_ID,
    SCOPES,
    Discovered,
    SignInProblem,
    ask_all,
    discover,
    make_auth,
    network,
    preflight,
    running,
)
from servers import DOCK, TRACKER, make_app

OTHER_ISSUER = "https://login.other.example"


def world(dock_issuer: str = ISSUER):
    secret = SecretStr(secrets.token_urlsafe(24))
    idp = FakeIdP({CLIENT_ID: (secret.get_secret_value(), {"dock:read", "tracker:read"})})
    received: dict[str, list[str]] = {DOCK: [], TRACKER: []}  # the audience of each token each server accepted
    apps = {
        DOCK: make_app(DOCK, "dock:read", received[DOCK], issuer=dock_issuer),
        TRACKER: make_app(TRACKER, "tracker:read", received[TRACKER]),
    }
    return secret, idp, received, apps


def found_at(apps, idp, url, sent=None):
    async def record(request):
        if sent is not None:
            sent.append(request.headers.get("authorization"))  # what each discovery request carried

    async def go():
        async with running(apps), network(idp, apps)(event_hooks={"request": [record]}) as http:
            return await discover(http, url)

    return asyncio.run(go())


def asked(secret, idp, apps, calls, expect_ok=True):
    async def go():
        async with running(apps):
            return await ask_all(secret, network(idp, apps), calls)

    if not expect_ok:
        return asyncio.run(go())
    try:
        return asyncio.run(go())
    except BaseException as error:  # a refused sign-in leaves the client's block inside an ExceptionGroup
        pytest.fail(f"the calls failed: {error!r}")


def sign_in_problem(go) -> str:
    """The SignInProblem that `go` raises, as text. It may leave the servers' block inside an ExceptionGroup."""
    try:
        asyncio.run(go())
    except BaseException as error:
        while isinstance(error, BaseExceptionGroup) and len(error.exceptions) == 1:
            error = error.exceptions[0]
        if isinstance(error, SignInProblem):
            return str(error)
        pytest.fail(f"another error: {error!r}")
    pytest.fail("the coordinator signed in")


# discover


def test_the_metadata_names_the_server_its_identity_provider_and_its_scopes():
    _, idp, _, apps = world()
    assert found_at(apps, idp, DOCK) == Discovered(
        resource=DOCK, authorization_servers=[ISSUER], scopes_supported=["dock:read"]
    )
    _, idp, _, apps = world()  # a server app starts once, so each check gets its own
    assert found_at(apps, idp, TRACKER).scopes_supported == ["tracker:read"]


def test_discovery_sends_no_token_and_asks_the_identity_provider_nothing():
    _, idp, received, apps = world()
    sent: list[str | None] = []
    found_at(apps, idp, DOCK, sent)
    assert sent == [None, None]  # the call to the server and the read of its metadata, neither with a token
    assert idp.requests == [] and received == {DOCK: [], TRACKER: []}


def test_a_server_that_answers_without_a_token_is_not_protected():
    _, idp, _, apps = world()

    async def go():
        transport = httpx2.MockTransport(lambda request: httpx2.Response(200, json={}))
        async with httpx2.AsyncClient(transport=transport) as http:
            await discover(http, DOCK)

    with pytest.raises(SignInProblem) as raised:
        asyncio.run(go())
    assert str(raised.value) == f"{DOCK} answered 200 without a token, so it is not protected."


def test_a_401_that_does_not_point_to_metadata_is_a_problem():
    async def go():
        transport = httpx2.MockTransport(lambda request: httpx2.Response(401, headers={"WWW-Authenticate": "Bearer"}))
        async with httpx2.AsyncClient(transport=transport) as http:
            await discover(http, DOCK)

    with pytest.raises(SignInProblem, match=r"does not say where its metadata is\.$"):
        asyncio.run(go())


PROTECTED = httpx2.Response(
    401, headers={"WWW-Authenticate": 'Bearer resource_metadata="https://dock.acme-freight.example/.well-known/x"'}
)


@pytest.mark.parametrize(
    "metadata",
    [
        httpx2.Response(200, text="<html>Not here</html>"),
        httpx2.Response(404, json={"error": "not_found"}),
        httpx2.Response(200, json=[DOCK]),
        httpx2.Response(200, json={"authorization_servers": [ISSUER]}),
        httpx2.Response(200, json={"resource": DOCK, "authorization_servers": ISSUER}),
    ],
)
def test_metadata_that_cannot_be_read_is_a_problem(metadata):
    def answer(request):
        return PROTECTED if request.method == "POST" else metadata

    async def go():
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(answer)) as http:
            await discover(http, DOCK)

    with pytest.raises(Exception) as raised:  # a crash on the reply is a bug too
        asyncio.run(go())
    assert isinstance(raised.value, SignInProblem)
    assert str(raised.value) == f"{DOCK}'s metadata could not be read."


def test_metadata_on_another_host_is_not_fetched():
    # A server could point the client at an internal address, such as a cloud machine's own metadata service.
    fetched: list[str] = []

    def answer(request):
        if request.method == "POST":
            return httpx2.Response(
                401, headers={"WWW-Authenticate": 'Bearer resource_metadata="https://169.254.169.254/x"'}
            )
        fetched.append(str(request.url))
        return httpx2.Response(200, json={})

    async def go():
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(answer)) as http:
            await discover(http, DOCK)

    with pytest.raises(SignInProblem) as raised:
        asyncio.run(go())
    assert str(raised.value) == f"{DOCK} points to metadata on another host, 169.254.169.254."
    assert fetched == []


# preflight


def test_a_server_as_expected_has_no_problems():
    found = Discovered(resource=DOCK, authorization_servers=[ISSUER], scopes_supported=["dock:read"])
    assert preflight(found, DOCK, ["dock:read"]) == []


def test_every_problem_in_order():
    found = Discovered(resource=TRACKER, authorization_servers=[OTHER_ISSUER, "https://b.example"], scopes_supported=[])
    assert preflight(found, DOCK, ["dock:read", "dock:propose"]) == [
        f"The metadata is for {TRACKER}, not {DOCK}.",
        f"{DOCK} sends clients to {OTHER_ISSUER}, https://b.example, not to Acme Freight's identity provider.",
        f"{DOCK} does not offer dock:propose.",
        f"{DOCK} does not offer dock:read.",
    ]


def test_a_server_that_sends_clients_elsewhere_is_found_before_signing_in():
    _, idp, _, apps = world(dock_issuer=OTHER_ISSUER)
    assert preflight(found_at(apps, idp, DOCK), DOCK, ["dock:read"]) == [
        f"{DOCK} sends clients to {OTHER_ISSUER}, not to Acme Freight's identity provider."
    ]


# make_auth


def test_the_sign_in_is_the_sdks_client_credentials_for_one_server():
    secret, idp, _, apps = world()
    assert isinstance(make_auth(DOCK, secret, network(idp, apps)), ClientCredentialsAuth)


# ask_all


def test_each_server_gets_its_own_token_once():
    secret, idp, received, apps = world()
    results = asked(secret, idp, apps, [(DOCK, "whoami"), (TRACKER, "whoami"), (DOCK, "whoami"), (TRACKER, "whoami")])
    assert [r["server"] for r in results] == [
        "dock.acme-freight.example",
        "tracker.acme-freight.example",
        "dock.acme-freight.example",
        "tracker.acme-freight.example",
    ]
    assert [r["scopes"] for r in results[:2]] == [["dock:read"], ["tracker:read"]]
    assert [claims["aud"] for claims in idp.issued] == [DOCK, TRACKER]
    assert [request["resource"] for request in idp.requests] == [DOCK, TRACKER]


def test_each_token_goes_only_to_the_server_it_is_for():
    secret, idp, received, apps = world()
    asked(secret, idp, apps, [(TRACKER, "whoami"), (DOCK, "whoami"), (TRACKER, "whoami")])
    assert received[DOCK] and set(received[DOCK]) == {DOCK}
    assert received[TRACKER] and set(received[TRACKER]) == {TRACKER}


def test_each_server_is_asked_for_its_least_scopes():
    secret, idp, _, apps = world()
    asked(secret, idp, apps, [(DOCK, "whoami"), (TRACKER, "whoami")])
    assert [request["scope"] for request in idp.requests] == [" ".join(SCOPES[DOCK]), " ".join(SCOPES[TRACKER])]


def test_a_server_that_sends_clients_elsewhere_stops_every_sign_in_before_any_secret_is_sent():
    # The tracker is fine and comes first; the dock server names another identity provider. The preflight of every
    # server runs before the first sign-in, so neither server gets a token and the secret goes nowhere.
    secret, idp, received, apps = world(dock_issuer=OTHER_ISSUER)
    seen_elsewhere: list[str] = []

    def record(request: httpx2.Request) -> httpx2.Response:
        seen_elsewhere.append(str(request.url))
        return httpx2.Response(404)

    recording = network(idp, apps, {OTHER_ISSUER: httpx2.MockTransport(record)})

    async def go():
        async with running(apps):
            return await ask_all(secret, recording, [(TRACKER, "whoami"), (DOCK, "whoami")])

    problem = sign_in_problem(go)
    assert problem == f"{DOCK} sends clients to {OTHER_ISSUER}, not to Acme Freight's identity provider."
    assert seen_elsewhere == [] and idp.requests == [] and received == {DOCK: [], TRACKER: []}


def test_a_server_that_does_not_offer_a_needed_scope_is_not_signed_in_to():
    secret, idp, received, apps = world()
    apps[DOCK] = make_app(DOCK, "dock:propose", received[DOCK])  # offers dock:propose, not the dock:read the job needs

    async def go():
        async with running(apps):
            return await ask_all(secret, network(idp, apps), [(DOCK, "whoami")])

    assert sign_in_problem(go) == f"{DOCK} does not offer dock:read."
    assert idp.requests == []


def test_a_wrong_secret_reaches_no_tool():
    _, idp, received, apps = world()
    with pytest.raises(BaseExceptionGroup) as raised:  # it leaves the client's block inside an ExceptionGroup
        asked(SecretStr(secrets.token_urlsafe(24)), idp, apps, [(DOCK, "whoami")], expect_ok=False)
    refused = raised.value.subgroup(OAuthError)
    assert refused is not None and "invalid_client" in str(refused.exceptions[0].exceptions[0])
    assert received == {DOCK: [], TRACKER: []} and idp.issued == []


@pytest.mark.parametrize("pointer", ["", "metadata.json", "http://dock.acme-freight.example/x", "https://["])
def test_metadata_that_is_not_an_https_url_on_the_servers_host_is_not_fetched(pointer):
    fetched: list[str] = []

    def answer(request):
        if request.method == "POST":
            return httpx2.Response(401, headers={"WWW-Authenticate": f'Bearer resource_metadata="{pointer}"'})
        fetched.append(str(request.url))
        return httpx2.Response(200, json={})

    async def go():
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(answer)) as http:
            await discover(http, DOCK)

    with pytest.raises(Exception) as raised:  # a crash on the header is a bug too
        asyncio.run(go())
    assert isinstance(raised.value, SignInProblem)
    assert str(raised.value).startswith(f"{DOCK} points to metadata on another host, ") and fetched == []
