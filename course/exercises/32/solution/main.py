"""Step 3.2: tokens from the identity provider. The coordinator signs in as itself with the client credentials grant,
keeps its token until shortly before it expires, and asks again once when an API turns it away.

Everything runs offline: the identity provider and the tracker API are pretend copies, called in-process. Run it
with `python main.py`.
"""

import asyncio
import logging
import os
import secrets
import time
from collections.abc import Callable, Mapping

import httpx2
from pydantic import BaseModel, SecretStr

from idp import CLIENT_CREDENTIALS, ISSUER, TOKEN_URL, FakeIdP
from tracker_api import TRACKER, TrackerApi

CLIENT_ID = "acme-coordinator"
SECRET_VARIABLE = "ACME_COORDINATOR_CLIENT_SECRET"  # where the secret store puts the coordinator's client secret
MARGIN_SECONDS = 60  # get a new token this long before the old one expires, so no request carries a dying token
log = logging.getLogger("acme.coordinator")


class MissingSecret(Exception):
    """The client secret is not in the environment."""


class TokenRefused(Exception):
    """The identity provider would not give a token."""


class CachedToken(BaseModel):
    """A token and when it expires. SecretStr shows "**********" when printed or logged, never the token."""

    value: SecretStr
    expires_at: float  # seconds since 1 January 1970
    scope: str


def client_secret(environ: Mapping[str, str]) -> SecretStr:
    """The client secret from environ[SECRET_VARIABLE], as a SecretStr. A missing or blank one raises
    MissingSecret("Set ACME_COORDINATOR_CLIENT_SECRET in the environment, from the secret store. It is never kept
    in a file.")."""
    value = environ.get(SECRET_VARIABLE, "").strip()
    if not value:
        raise MissingSecret(
            f"Set {SECRET_VARIABLE} in the environment, from the secret store. It is never kept in a file."
        )
    return SecretStr(value)


async def fetch_token(
    http: httpx2.AsyncClient, secret: SecretStr, resource: str, scopes: list[str], now: float
) -> CachedToken:
    """A new token from the identity provider, by the client credentials grant:

    POST TOKEN_URL with the form grant_type CLIENT_CREDENTIALS, resource and scope (the scopes joined by spaces),
    and the client id and secret in the Authorization header (HTTP Basic, as httpx2.BasicAuth sends it).
    - Any status but 200: TokenRefused("The identity provider refused acme-coordinator: <the answer's "error">.").
    - 200: CachedToken with the access_token, expires_at now + expires_in, and the answer's scope; then log at INFO
      "Got a token for <resource>, valid for <expires_in> s" (never the token or the secret).
    """
    answer = await http.post(
        TOKEN_URL,
        data={"grant_type": CLIENT_CREDENTIALS, "resource": resource, "scope": " ".join(scopes)},
        auth=httpx2.BasicAuth(CLIENT_ID, secret.get_secret_value()),
    )
    if answer.status_code != 200:
        raise TokenRefused(f"The identity provider refused {CLIENT_ID}: {answer.json().get('error', 'no reason')}.")
    body = answer.json()
    log.info("Got a token for %s, valid for %d s", resource, body["expires_in"])
    return CachedToken(value=SecretStr(body["access_token"]), expires_at=now + body["expires_in"], scope=body["scope"])


def still_good(token: CachedToken | None, now: float) -> bool:
    """True when there is a token and `now` is more than MARGIN_SECONDS before it expires."""
    return token is not None and now < token.expires_at - MARGIN_SECONDS


class TokenSource:
    """The coordinator's token for one system, fetched when needed and kept until still_good says no. Given."""

    def __init__(
        self,
        http: httpx2.AsyncClient,
        secret: SecretStr,
        resource: str,
        scopes: list[str],
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.http, self.secret, self.resource, self.scopes, self.clock = http, secret, resource, scopes, clock
        self.current: CachedToken | None = None

    async def token(self) -> str:
        current = self.current
        if current is None or not still_good(current, self.clock()):
            current = self.current = await fetch_token(self.http, self.secret, self.resource, self.scopes, self.clock())
        return current.value.get_secret_value()

    def forget(self) -> None:
        """Drop the token, so the next token() asks the identity provider again."""
        self.current = None

    def __repr__(self) -> str:
        return f"TokenSource({self.resource!r}, scopes={self.scopes!r})"


async def call(http: httpx2.AsyncClient, source: TokenSource, url: str) -> httpx2.Response:
    """GET `url` with "Authorization: Bearer <source.token()>". On a 401, forget the token, get a new one and try
    once more. Return the last answer, whatever it is: a second 401 is not retried again."""
    answer = await http.get(url, headers={"Authorization": f"Bearer {await source.token()}"})
    if answer.status_code == 401:
        source.forget()
        answer = await http.get(url, headers={"Authorization": f"Bearer {await source.token()}"})
    return answer


def in_process(idp: FakeIdP, tracker: TrackerApi) -> httpx2.AsyncClient:
    """An HTTP client that reaches the pretend identity provider and tracker in-process, by their names. Given."""
    mounts = {ISSUER: httpx2.ASGITransport(app=idp.app), TRACKER: httpx2.ASGITransport(app=tracker.app)}
    return httpx2.AsyncClient(mounts=mounts)


async def show() -> None:
    logging.basicConfig(level=logging.INFO, format="  log: %(message)s")
    os.environ.setdefault(SECRET_VARIABLE, secrets.token_urlsafe(24))  # the secret store's job, played here
    secret = client_secret(os.environ)
    idp, tracker = FakeIdP({CLIENT_ID: (secret.get_secret_value(), {"tracker:read", "dock:read"})}), TrackerApi()
    async with in_process(idp, tracker) as http:
        source = TokenSource(http, secret, TRACKER, ["tracker:read"])
        print("Late lorries:", (await call(http, source, f"{TRACKER}/lorries/late")).json())
        print("Again, with the same token:", (await call(http, source, f"{TRACKER}/lorries/late")).status_code)
        tracker.revoked.add(idp.issued[-1]["jti"])
        print("After the token is withdrawn:", (await call(http, source, f"{TRACKER}/lorries/late")).status_code)
    print("Token requests:", len(idp.requests), "| the secret, printed:", secret)


if __name__ == "__main__":
    asyncio.run(show())
