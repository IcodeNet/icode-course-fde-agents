"""Tests for step 2.2. Tokens are signed in the test with a key made in memory; the HTTP app runs in-process."""

import asyncio
import time
from typing import Any

import httpx2
import jwt
import pytest
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings

from dock import sample_yard
from identity import AUDIENCE, ISSUER, OTHER_KEY, SIGNING_KEY, issue
from main import (
    BASE_URL,
    LEEWAY_SECONDS,
    MCP_PATH,
    READ_SCOPE,
    DockTokenVerifier,
    auth_settings,
    make_app,
    make_secured_server,
    mcp_client,
    read_token,
    serving,
    to_access_token,
)

ACCEPT = {"accept": "application/json, text/event-stream", "content-type": "application/json"}
INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "acme-test", "version": "1"},
    },
}
HOUR = 3600


def post(token: str | None, extra: dict[str, str] | None = None, path: str = MCP_PATH) -> httpx2.Response:
    headers = {**ACCEPT, **({"Authorization": f"Bearer {token}"} if token else {}), **(extra or {})}

    async def run():
        async with serving(make_app(sample_yard())) as transport:
            async with httpx2.AsyncClient(transport=transport, base_url=BASE_URL) as http:
                return await http.post(path, json=INITIALIZE, headers=headers)

    return asyncio.run(run())


def without(claim: str) -> str:
    body = jwt.decode(issue(), options={"verify_signature": False})
    body.pop(claim)
    return jwt.encode(body, SIGNING_KEY, algorithm="RS256")


# read_token: every check a token must pass.


def test_a_good_token_gives_its_claims():
    claims = read_token(issue())
    assert claims is not None
    assert (claims["iss"], claims["aud"], claims["client_id"], claims["scope"], claims["depot"]) == (
        ISSUER,
        AUDIENCE,
        "acme-coordinator",
        "dock:read dock:propose",
        "DEP-MID",
    )


def test_an_expired_token_is_refused():
    assert read_token(issue(now=int(time.time()) - HOUR, minutes=5)) is None


def test_a_token_that_expired_within_the_leeway_is_accepted():
    assert LEEWAY_SECONDS == 30
    assert read_token(issue(now=int(time.time()) - 60 - 10, minutes=1)) is not None
    assert read_token(issue(now=int(time.time()) - 60 - 45, minutes=1)) is None


def test_a_token_for_another_server_is_refused():
    assert read_token(issue(aud="https://tms.acme-freight.example/mcp")) is None


def test_a_token_from_another_issuer_is_refused():
    assert read_token(issue(iss="https://login.evil.example")) is None


def test_a_token_signed_with_another_key_is_refused():
    assert read_token(issue(key=OTHER_KEY)) is None


def test_an_unsigned_token_is_refused():
    assert read_token(issue(key=None, algorithm="none")) is None


def test_a_token_signed_with_a_shared_secret_is_refused():
    token = issue(key="a-secret-anyone-could-guess-0000", algorithm="HS256")
    try:
        claims = read_token(token)
    except Exception as error:  # a check that crashes is not a check
        pytest.fail(f"read_token raised {type(error).__name__} instead of refusing the token")
    assert claims is None


def test_a_changed_token_is_refused():
    header, body, signature = issue().split(".")
    other_body = issue(depot="DEP-NW").split(".")[1]
    assert other_body != body
    assert read_token(".".join([header, other_body, signature])) is None


def test_a_token_with_no_scope_or_no_client_id_is_refused():
    assert read_token(without("scope")) is None
    assert read_token(without("client_id")) is None
    assert read_token(without("exp")) is None


def test_a_token_signed_with_another_rsa_algorithm_is_refused():
    assert read_token(issue(algorithm="RS384")) is None


def test_a_token_that_expired_35_seconds_ago_is_refused():
    assert read_token(issue(now=int(time.time()) - 60 - 35, minutes=1)) is None


def test_a_token_with_no_sub_or_no_iat_is_refused():
    assert read_token(without("sub")) is None
    assert read_token(without("iat")) is None


def test_an_issuer_with_a_trailing_slash_is_another_issuer():
    assert read_token(issue(iss=ISSUER + "/")) is None


def test_a_scope_claim_that_is_not_a_string_is_refused():
    assert read_token(issue(scope=["dock:read", "dock:propose"])) is None


def test_an_audience_list_that_holds_this_server_is_accepted_as_this_server():
    token = issue(aud=["https://tms.acme-freight.example/mcp", AUDIENCE])
    claims = read_token(token)
    assert claims is not None and to_access_token(token, claims).resource == AUDIENCE


def test_text_that_is_not_a_token_is_refused():
    assert read_token("not-a-token") is None and read_token("") is None


# to_access_token and the verifier.


def test_the_access_token_carries_the_callers_rights():
    token = issue(client_id="acme-ops-screen", scopes="dock:read", depot="DEP-NW")
    claims = read_token(token)
    assert claims is not None
    access = to_access_token(token, claims)
    assert isinstance(access, AccessToken)
    assert (access.client_id, access.scopes, access.subject, access.resource) == (
        "acme-ops-screen",
        ["dock:read"],
        "acme-ops-screen",
        AUDIENCE,
    )
    assert access.expires_at == claims["exp"] + LEEWAY_SECONDS and (access.claims or {})["depot"] == "DEP-NW"


def test_every_scope_in_the_claim_is_its_own_scope():
    token = issue(scopes="dock:read dock:propose")
    claims = read_token(token)
    assert claims is not None
    assert to_access_token(token, claims).scopes == ["dock:read", "dock:propose"]


def test_the_verifier_gives_none_for_a_bad_token():
    assert asyncio.run(DockTokenVerifier().verify_token(issue(key=OTHER_KEY))) is None
    assert asyncio.run(DockTokenVerifier().verify_token(issue())) is not None


# auth_settings: the server as a resource server.


def test_the_settings_name_the_issuer_the_server_and_the_scope():
    settings = auth_settings()
    assert isinstance(settings, AuthSettings)
    assert str(settings.issuer_url) == ISSUER and str(settings.resource_server_url) == AUDIENCE
    assert settings.required_scopes == [READ_SCOPE] == ["dock:read"]
    assert settings.validate_token_resource is True


# Through HTTP.


def test_a_request_with_no_token_is_refused_and_told_where_to_sign_in():
    answer = post(None)
    assert answer.status_code == 401
    assert answer.headers["www-authenticate"] == (
        'Bearer resource_metadata="https://dock.acme-freight.example/.well-known/oauth-protected-resource/mcp", '
        'scope="dock:read dock:propose"'
    )


def test_the_protected_resource_metadata_names_the_identity_provider():
    async def run():
        async with serving(make_app(sample_yard())) as transport:
            async with httpx2.AsyncClient(transport=transport, base_url=BASE_URL) as http:
                return (await http.get("/.well-known/oauth-protected-resource/mcp")).json()

    metadata: dict[str, Any] = asyncio.run(run())
    assert metadata["resource"] == AUDIENCE and metadata["authorization_servers"] == [ISSUER]
    assert metadata["scopes_supported"] == ["dock:read", "dock:propose"]


def test_a_bad_token_is_refused_over_http():
    for token in (
        issue(key=OTHER_KEY),
        issue(now=int(time.time()) - HOUR),
        issue(aud="https://tms.acme-freight.example/mcp"),
    ):
        assert post(token).status_code == 401


def test_the_leeway_holds_over_http_too():
    now = int(time.time())
    assert post(issue(now=now - 60 - 10, minutes=1)).status_code == 200
    assert post(issue(now=now - 60 - 35, minutes=1)).status_code == 401


def test_a_bad_tokens_401_says_invalid_token():
    answer = post(issue(key=OTHER_KEY))
    assert answer.status_code == 401 and 'error="invalid_token"' in answer.headers["www-authenticate"]


def test_a_token_in_the_query_string_is_not_read():
    # RFC 6750 allows a token in the URL, where it ends up in logs and browser history; this server reads only the
    # Authorization header.
    assert post(None, path=f"{MCP_PATH}?access_token={issue()}").status_code == 401


def test_a_signed_in_request_from_another_web_page_is_refused():
    assert post(issue(), {"Origin": "https://evil.example"}).status_code == 403
    assert post(issue(), {"Origin": "https://ops.acme-freight.example"}).status_code == 200


def test_step_2_1s_size_limit_still_holds():
    async def run():
        async with serving(make_app(sample_yard())) as transport:
            async with httpx2.AsyncClient(transport=transport, base_url=BASE_URL) as http:
                headers = {**ACCEPT, "Authorization": f"Bearer {issue()}"}
                return await http.post(MCP_PATH, content=b" " * (64 * 1024 + 1), headers=headers)

    assert asyncio.run(run()).status_code == 413


def test_a_good_token_without_the_read_scope_is_forbidden():
    answer = post(issue(scopes="tms:read"))
    assert answer.status_code == 403 and 'error="insufficient_scope"' in answer.headers["www-authenticate"]


def test_a_good_token_reaches_the_tools_and_whoami_knows_the_caller():
    async def run():
        async with serving(make_app(sample_yard())) as transport:
            async with mcp_client(
                transport, issue(client_id="acme-ops-screen", scopes="dock:read", depot="DEP-NW")
            ) as c:
                who = await c.call_tool("whoami", {})
                tools = sorted(t.name for t in (await c.list_tools()).tools)
                return who.structured_content, tools, c.server_info.version

    who, tools, version = asyncio.run(run())
    assert who == {"client_id": "acme-ops-screen", "scopes": ["dock:read"], "depot": "DEP-NW"}
    assert tools == ["bay_plan", "free_bays", "propose_move", "whoami"] and version == "1.4.0"


def test_whoami_is_read_only():
    async def run():
        async with serving(make_app(sample_yard())) as transport:
            async with mcp_client(transport, issue()) as c:
                return {t.name: t for t in (await c.list_tools()).tools}["whoami"].annotations

    assert asyncio.run(run()).read_only_hint is True


def test_the_secured_server_has_its_verifier_and_settings():
    server = make_secured_server(sample_yard())
    assert server.settings.auth is not None and server.settings.auth.required_scopes == ["dock:read"]
