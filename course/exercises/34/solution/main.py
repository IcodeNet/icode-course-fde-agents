"""Step 3.3: acting for a user. When a supervisor asks the coordinator about a load, the coordinator swaps the
supervisor's token for a narrower one, for the manifest system only, that says who asked and who acts for them.

Everything runs offline: the identity provider and the manifest system are pretend copies, called in-process. Run it
with `python main.py`.
"""

import asyncio
import secrets
from typing import Any

import httpx2
import jwt
from pydantic import BaseModel, SecretStr

from idp import (
    ACCESS_TOKEN_TYPE,
    COORDINATOR_API,
    ISSUER,
    PUBLIC_KEY,
    REQUIRED_CLAIMS,
    TOKEN_EXCHANGE,
    TOKEN_URL,
    FakeIdP,
)
from manifests_api import MANIFESTS, ManifestsApi

CLIENT_ID = "acme-coordinator"


class NotHeld(Exception):
    """The person does not hold a scope the job needs."""


class ExchangeRefused(Exception):
    """The identity provider refused the exchange, or gave a token the coordinator must not use."""


class Exchanged(BaseModel):
    """The narrower token, and what it says: for whom (sub), through whom (actor), which scopes, until when."""

    token: SecretStr
    sub: str
    actor: str
    scopes: list[str]
    expires_at: int


def person_of(person_token: str) -> dict[str, Any]:
    """The claims of a person's token for the coordinator, checked as step 2.2 checks a token, with every claim in
    REQUIRED_CLAIMS. Given."""
    claims: dict[str, Any] = jwt.decode(
        person_token,
        PUBLIC_KEY,
        algorithms=["RS256"],
        audience=COORDINATOR_API,
        issuer=ISSUER,
        options={"require": REQUIRED_CLAIMS},
    )
    return claims


def error_of(answer: httpx2.Response) -> str:
    """The "error" code of an OAuth error answer, or "no reason" when the answer is not a JSON object that names one,
    such as a proxy's HTML page for a 502. Given."""
    try:
        body = answer.json()
    except ValueError:  # not JSON at all
        return "no reason"
    return str(body.get("error") or "no reason") if isinstance(body, dict) else "no reason"


def scopes_to_ask(person_scopes: list[str], job_scopes: list[str]) -> list[str]:
    """The scopes to ask for when acting for this person: the job's scopes, once each, sorted. Any the person does
    not hold raises NotHeld("The person does not hold <scopes, sorted, joined by ", ">, so the agent cannot get it
    for them."), before any request is made."""
    missing = sorted(set(job_scopes) - set(person_scopes))
    if missing:
        raise NotHeld(f"The person does not hold {', '.join(missing)}, so the agent cannot get it for them.")
    return sorted(set(job_scopes))


def exchange_form(person_token: str, resource: str, scopes: list[str]) -> dict[str, str]:
    """The form of a token exchange request (RFC 8693): grant_type TOKEN_EXCHANGE; subject_token, the person's
    token; subject_token_type and requested_token_type ACCESS_TOKEN_TYPE; resource; scope, the scopes joined by
    spaces."""
    return {
        "grant_type": TOKEN_EXCHANGE,
        "subject_token": person_token,
        "subject_token_type": ACCESS_TOKEN_TYPE,
        "requested_token_type": ACCESS_TOKEN_TYPE,
        "resource": resource,
        "scope": " ".join(scopes),
    }


async def exchange(
    http: httpx2.AsyncClient,
    secret: SecretStr,
    person_token: str,
    resource: str,
    scopes: list[str],
) -> Exchanged:
    """Swap the person's token for one for `resource` with `scopes`, and check what comes back before using it.

    POST TOKEN_URL with exchange_form(...) and the coordinator's client id and secret (httpx2.BasicAuth).
    - Any status but 200: ExchangeRefused("The identity provider refused the exchange: <error_of(answer)>.").
    - The new token, decoded with PUBLIC_KEY, RS256, issuer ISSUER, audience `resource` and every claim in
      REQUIRED_CLAIMS, must have: an aud that is exactly `resource` (one string: PyJWT also accepts a list that holds
      it), the person's sub (person_of), an act that is an object whose sub is CLIENT_ID, no scope beyond `scopes`,
      and an exp no later than the person's own. A 200 whose body is not a JSON object with a string access_token,
      or a token that fails any check or cannot be decoded, raises
      ExchangeRefused("The token is not for <person's sub> through acme-coordinator with <scopes joined by spaces>;
      not using it.").
    Returns the Exchanged token, with its scopes sorted.
    """
    answer = await http.post(
        TOKEN_URL,
        data=exchange_form(person_token, resource, scopes),
        auth=httpx2.BasicAuth(CLIENT_ID, secret.get_secret_value()),
    )
    if answer.status_code != 200:
        raise ExchangeRefused(f"The identity provider refused the exchange: {error_of(answer)}.")
    person = person_of(person_token)
    refused = ExchangeRefused(
        f"The token is not for {person['sub']} through {CLIENT_ID} with {' '.join(scopes)}; not using it."
    )
    try:
        body = answer.json()
    except ValueError as error:  # a 200 that is not JSON
        raise refused from error
    token = body.get("access_token") if isinstance(body, dict) else None
    if not isinstance(token, str):
        raise refused
    try:
        claims = jwt.decode(
            token,
            PUBLIC_KEY,
            algorithms=["RS256"],
            audience=resource,
            issuer=ISSUER,
            options={"require": REQUIRED_CLAIMS},
        )
    except jwt.PyJWTError as error:
        raise refused from error
    act = claims.get("act")
    actor = str(act.get("sub", "")) if isinstance(act, dict) else ""
    given = str(claims.get("scope", "")).split()
    if (
        claims["aud"] != resource
        or claims["sub"] != person["sub"]
        or actor != CLIENT_ID
        or not set(given) <= set(scopes)
        or int(claims["exp"]) > int(person["exp"])
    ):
        raise refused
    return Exchanged(
        token=SecretStr(token),
        sub=claims["sub"],
        actor=actor,
        scopes=sorted(given),
        expires_at=claims["exp"],
    )


def in_process(idp: FakeIdP, manifests: ManifestsApi) -> httpx2.AsyncClient:
    """An HTTP client that reaches the pretend identity provider and manifest system in-process. Given."""
    mounts = {
        ISSUER: httpx2.ASGITransport(app=idp.app),
        MANIFESTS: httpx2.ASGITransport(app=manifests.app),
    }
    return httpx2.AsyncClient(mounts=mounts)


async def show() -> None:
    secret = SecretStr(secrets.token_urlsafe(24))  # in production, step 3.2's client_secret reads it
    idp, manifests = (
        FakeIdP(
            {CLIENT_ID: (secret.get_secret_value(), {"tracker:read", "dock:read"})},
            exchanges={CLIENT_ID: {MANIFESTS}},  # who may exchange what, as the customer's administrator sets it
        ),
        ManifestsApi(),
    )
    # A. Supervisor (emp-2214, her employee id) signs in to the supervisors' chat and asks about a load.
    person_token = idp.person_token("emp-2214", "A. Supervisor", "dock:read manifests:read", "DEP-MID")
    async with in_process(idp, manifests) as http:
        print(
            "Her own token at the manifest system:",
            (
                await http.get(
                    f"{MANIFESTS}/loads",
                    headers={"Authorization": f"Bearer {person_token}"},
                )
            ).status_code,
        )
        scopes = scopes_to_ask(person_of(person_token)["scope"].split(), ["manifests:read"])
        narrow = await exchange(http, secret, person_token, MANIFESTS, scopes)
        print("Exchanged:", narrow.sub, "through", narrow.actor, "with", narrow.scopes)
        loads = await http.get(
            f"{MANIFESTS}/loads",
            headers={"Authorization": f"Bearer {narrow.token.get_secret_value()}"},
        )
        print("Loads she may see:", [load["booking_id"] for load in loads.json()])
    print("The manifest system's log:", manifests.log)


if __name__ == "__main__":
    asyncio.run(show())
