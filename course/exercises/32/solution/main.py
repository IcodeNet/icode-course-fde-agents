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


class WrongSystem(Exception):
    """A call to a URL that is not on the system the token is for."""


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


def error_of(answer: httpx2.Response) -> str:
    """The "error" code of an OAuth error answer, or "no reason" when the answer is not a JSON object that names one,
    such as a proxy's HTML page for a 502. Given."""
    try:
        body = answer.json()
    except ValueError:  # not JSON at all
        return "no reason"
    return str(body.get("error") or "no reason") if isinstance(body, dict) else "no reason"


async def fetch_token(
    http: httpx2.AsyncClient, secret: SecretStr, resource: str, scopes: list[str], now: float
) -> CachedToken:
    """A new token from the identity provider, by the client credentials grant:

    POST TOKEN_URL with the form grant_type CLIENT_CREDENTIALS, resource and scope (the scopes joined by spaces),
    and the client id and secret in the Authorization header (HTTP Basic, as httpx2.BasicAuth sends it), never also
    in the form. RFC 6749 section 2.3.1 asks for the id and secret to be form-encoded before they go into the header;
    httpx2.BasicAuth does not do that, which is safe here because the id and a secret from secrets.token_urlsafe hold
    only letters, digits, "-" and "_", which form-encoding leaves as they are. A secret with other characters would
    need urllib.parse.quote(value, safe="") first.
    - Any status but 200: TokenRefused("The identity provider refused acme-coordinator: <error_of(answer)>.").
    - 200 whose body is not a JSON object with a string access_token, a whole number expires_in and a string scope:
      TokenRefused("The identity provider refused acme-coordinator: no token in the answer.").
    - 200: CachedToken with the access_token, expires_at now + expires_in, and the answer's scope; then log at INFO
      "Got a token for <resource>, valid for <expires_in> s" (never the token or the secret).
    """
    answer = await http.post(
        TOKEN_URL,
        data={"grant_type": CLIENT_CREDENTIALS, "resource": resource, "scope": " ".join(scopes)},
        auth=httpx2.BasicAuth(CLIENT_ID, secret.get_secret_value()),
    )
    if answer.status_code != 200:
        raise TokenRefused(f"The identity provider refused {CLIENT_ID}: {error_of(answer)}.")
    try:
        body = answer.json()
    except ValueError:  # a 200 that is not JSON
        body = None
    if not (
        isinstance(body, dict)
        and isinstance(body.get("access_token"), str)
        and type(body.get("expires_in")) is int
        and isinstance(body.get("scope"), str)
    ):
        raise TokenRefused(f"The identity provider refused {CLIENT_ID}: no token in the answer.")
    log.info("Got a token for %s, valid for %d s", resource, body["expires_in"])
    return CachedToken(value=SecretStr(body["access_token"]), expires_at=now + body["expires_in"], scope=body["scope"])


def still_good(token: CachedToken | None, now: float) -> bool:
    """True when there is a token and `now` is more than MARGIN_SECONDS before it expires. A token that lives less than
    MARGIN_SECONDS is never still good, so every call fetches a new one; this identity provider's tokens live
    five minutes, and a team whose tokens are that short sets a smaller margin."""
    return token is not None and now < token.expires_at - MARGIN_SECONDS


class TokenSource:
    """The coordinator's token for one system, fetched when needed and kept until still_good says no. A lock makes
    calls made at the same time wait for one fetch, instead of each asking the identity provider. Given."""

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
        self._lock = asyncio.Lock()

    async def token(self) -> str:
        async with self._lock:
            current = self.current
            if current is None or not still_good(current, self.clock()):
                now = self.clock()
                current = self.current = await fetch_token(self.http, self.secret, self.resource, self.scopes, now)
            return current.value.get_secret_value()

    def forget(self, token: str) -> None:
        """Drop `token`, so the next token() asks the identity provider again; but only if it is still the one kept.
        A 401 for an old token that arrives late must not throw away the new one that replaced it."""
        if self.current is not None and self.current.value.get_secret_value() == token:
            self.current = None

    def __repr__(self) -> str:
        return f"TokenSource({self.resource!r}, scopes={self.scopes!r})"


async def call(http: httpx2.AsyncClient, source: TokenSource, url: str) -> httpx2.Response:
    """GET `url` with "Authorization: Bearer <source.token()>". On a 401, forget the token that was sent
    (source.forget(token)), get a new one and try once more. Any other answer, a 403 or a 500 included, is returned
    as it is: a new token cannot fix it. A second 401 is not retried again.

    A url that is not source.resource or under it (source.resource + "/...") raises WrongSystem("<url> is not on
    <source.resource>, so its token is not sent there."), before any token is fetched or sent."""
    if url != source.resource and not url.startswith(source.resource + "/"):
        raise WrongSystem(f"{url} is not on {source.resource}, so its token is not sent there.")
    sent = await source.token()
    answer = await http.get(url, headers={"Authorization": f"Bearer {sent}"})
    if answer.status_code == 401:
        source.forget(sent)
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
