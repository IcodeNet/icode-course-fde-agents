"""Each lesson's tests catch the mistakes a learner is likely to make.

Every case copies a step's solution, plants one bug in its main.py, runs the step's own tests on the copy and expects
them to fail on a check of their own. A planted bug that the tests do not catch is a gap in the specification.
"""

import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

EXERCISES = Path(__file__).resolve().parents[1] / "course" / "exercises"
# A line of pytest's report for a test that failed on its own check (an assert, pytest.fail or pytest.raises), not
# on an exception from the code: "E   assert ...", "E   AssertionError: ..." or "E   Failed: ...".
CAUGHT = re.compile(r"^E\s+(assert\b|AssertionError\b|Failed:)", re.MULTILINE)

# (step, what the bug is, text in the solution's main.py, the text that replaces it)
PLANTED = [
    ("01", "an unknown job is skipped", 'raise ValueError(f"Unknown job: {job}.")', "continue"),
    ("01", "scopes are not sorted", "    return sorted(needed)", "    return list(needed)"),
    (
        "01",
        "a change scope is also reported as too wide",
        "for scope in sorted(known - changes - needed_set)]",
        "for scope in sorted(known - needed_set)]",
    ),
    (
        "01",
        "a change scope that a job needs is let through",
        "for scope in sorted(known & changes)",
        "for scope in sorted(known & changes - needed_set)",
    ),
    (
        "01",
        "an unknown scope is ignored",
        "for scope in sorted(granted_set - set(scopes))",
        "for scope in sorted(granted_set - set(scopes) - granted_set)",
    ),
    (
        "02",
        "a parameter's type is not checked",
        'if name in FREE_FORM_NAMES and schema.get("type") == "string":',
        "if name in FREE_FORM_NAMES:",
    ),
    (
        "02",
        "only a tool with no annotations is a finding",
        "if hints is None or (hints.read_only_hint is None and hints.destructive_hint is None):",
        "if hints is None:",
    ),
    (
        "02",
        "a destructive tool counts as undeclared",
        "if hints is None or (hints.read_only_hint is None and hints.destructive_hint is None):",
        "if hints is None or not hints.read_only_hint:",
    ),
    (
        "02",
        "the detail quotes the secret",
        'f"{name} shows a connection string or password in its result."',
        'f"{name} shows a connection string or password in its result: {text}"',
    ),
    (
        "02",
        "a result of exactly the limit is too much",
        "if len(text) > MAX_RESULT_CHARS:",
        "if len(text) >= MAX_RESULT_CHARS:",
    ),
    (
        "02",
        "probes are called before they are checked",
        "        if not unknown:\n",
        "        if True:\n",
    ),
    (
        "02",
        "the error is raised inside the client's block",
        "        unknown = [name for name in probes if name not in listed]\n",
        "        unknown = [name for name in probes if name not in listed]\n"
        "        if unknown:\n"
        '            raise ValueError(f"No tool {unknown[0]} to probe.")\n',
    ),
    (
        "02",
        "the sign-in check is left out",
        "    if server.settings.auth is None:\n        findings.append(",
        "    if server.settings.auth is not None:\n        findings.append(",
    ),
    (
        "10",
        "the plan shows every depot",
        "for b in yard.at(depot))",
        "for b in sorted(yard.bookings.values(), key=lambda b: b.bay))",
    ),
    (
        "10",
        "the plan shows the driver",
        'f"{b.booking_id}: bay {b.bay}, {b.vehicle}, due {b.arrives}"',
        'f"{b.booking_id}: bay {b.bay}, {b.vehicle}, due {b.arrives}, {b.driver}"',
    ),
    (
        "10",
        "a proposal moves the booking",
        "    yard.proposals.append(proposal)\n",
        "    yard.proposals.append(proposal)\n    booking.bay = bay\n",
    ),
    (
        "10",
        "a move to the same bay is recorded",
        "    if booking.bay == bay:\n",
        "    if booking.bay == bay and False:\n",
    ),
    (
        "10",
        "the draft tool says it is read-only",
        '@server.tool(name="propose_move", annotations=DRAFT)',
        '@server.tool(name="propose_move", annotations=READ)',
    ),
    (
        "10",
        "the depot is any text",
        "    async def bay_plan_tool(depot: DepotId) -> str:",
        "    async def bay_plan_tool(depot: str) -> str:",
    ),
    (
        "10",
        "the bay has no limits",
        "    async def propose_move_tool(booking_id: BookingId, bay: BayNumber) -> str:",
        "    async def propose_move_tool(booking_id: BookingId, bay: int) -> str:",
    ),
    (
        "12",
        "the yard's own message reaches the model",
        "    return ToolError(UNEXPECTED)",
        "    return ToolError(str(error))",
    ),
    (
        "12",
        "a closed depot is the plain message",
        "    if isinstance(error, DepotClosed):",
        "    if isinstance(error, DepotClosed) and False:",
    ),
    (
        "12",
        "the plan returns text, with no output schema",
        "    async def bay_plan_tool(depot: DepotId) -> BayPlan:\n"
        '        """Today\'s bookings and free bays at one depot."""\n'
        "        try:\n"
        "            return plan_for(yard, depot)",
        "    async def bay_plan_tool(depot: DepotId) -> str:\n"
        '        """Today\'s bookings and free bays at one depot."""\n'
        "        try:\n"
        "            return plan_for(yard, depot).model_dump_json()",
    ),
    (
        "12",
        "the yard's errors escape the plan tool",
        "        try:\n            return plan_for(yard, depot)\n        except Exception as error:",
        "        try:\n            return plan_for(yard, depot)\n        except KeyError as error:",
    ),
    (
        "14",
        "an unknown depot is read as an empty config",
        '        raise ResourceError(f"No depot {depot}. Read depot://list for the depots.")',
        '        return "{}"',
    ),
    (
        "14",
        "the prompt's vehicle is any text",
        "    def late_lorry_prompt(depot: DepotId, vehicle: VehicleId) -> list[UserMessage]:",
        "    def late_lorry_prompt(depot: DepotId, vehicle: str) -> list[UserMessage]:",
    ),
    (
        "14",
        "the config is offered as a tool",
        '    @server.resource("depot://{depot}/config", name="depot_config", mime_type="application/json")',
        '    @server.tool(name="depot_config")',
    ),
    (
        "16",
        "the page asks for the API's whole limit",
        '    params: dict[str, str | int] = {"limit": PAGE_SIZE}',
        '    params: dict[str, str | int] = {"limit": 50}',
    ),
    (
        "16",
        "the key changes on every call",
        '    return "acme-dock-" + hashlib.sha256(f"{day}:{booking_id}:{bay}".encode()).hexdigest()',
        '    return "acme-dock-" + hashlib.sha256(f"{day}:{booking_id}:{bay}:{id(object())}".encode()).hexdigest()',
    ),
    (
        "16",
        "Retry-After is not read",
        "        wait = int(header) if header.isdigit() else DEFAULT_WAIT",
        "        wait = DEFAULT_WAIT",
    ),
    (
        "16",
        "a refused connection escapes the tool",
        "        try:\n            return await bookings_page(client, depot, cursor)\n        except (httpx2.HTTPError, KeyError, ValueError):",
        "        try:\n            return await bookings_page(client, depot, cursor)\n        except (httpx2.HTTPStatusError, KeyError, ValueError):",
    ),
    (
        "16",
        "the cursor is any text",
        "    async def bay_plan_tool(depot: DepotId, cursor: Cursor | None = None) -> BookingPage:",
        "    async def bay_plan_tool(depot: DepotId, cursor: str | None = None) -> BookingPage:",
    ),
    (
        "18",
        "a narrower enum is missed",
        '                lines += [f"{name}.{p} no longer accepts {v}." for v in sorted(was - (now or set()), key=str)]',
        "                pass",
    ),
    (
        "18",
        "a read-only hint of None counts as read-only",
        '        if before["annotations"]["read_only_hint"] is True and after["annotations"]["read_only_hint"] is not True:',
        '        if before["annotations"]["read_only_hint"] is True and after["annotations"]["read_only_hint"] is False:',
    ),
    (
        "18",
        "a removed output field is missed",
        '        lines += [f"{name} no longer returns {field}." for field in sorted(set(old_out) - set(new_out))]',
        "        pass",
    ),
    (
        "18",
        "an optional argument made required is missed",
        '            before["input_schema"].get("required", [])\n',
        "            old_params\n",
    ),
    (
        "18",
        "a new output field needs only a patch",
        '        if set(new_out) - set((before["output_schema"] or {}).get("properties", {})):\n            return "minor"',
        '        if False:\n            return "minor"',
    ),
    (
        "10",
        "a read tool says it reaches outside systems",
        "READ = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)",
        "READ = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=True)",
    ),
    (
        "12",
        "a booking view accepts fields it does not have",
        '    """One booking as a tool shows it: the fields a bay question needs, and nothing personal."""\n\n'
        '    model_config = ConfigDict(extra="forbid")',
        '    """One booking as a tool shows it: the fields a bay question needs, and nothing personal."""\n\n'
        '    model_config = ConfigDict(extra="allow")',
    ),
    (
        "16",
        "the tool retries a busy dock system",
        "    if response.status_code not in (200, 201):\n        raise api_error(response, booking_id)",
        "    if response.status_code in (429, 503):\n"
        "        response = await client.post(\n"
        '            "/v2/proposals",\n'
        '            json={"booking_id": booking_id, "to_bay": bay},\n'
        '            headers={"Idempotency-Key": proposal_key(booking_id, bay, day)},\n'
        "        )\n"
        "    if response.status_code not in (200, 201):\n        raise api_error(response, booking_id)",
    ),
    (
        "12",
        "free_bays is missing from the server",
        '    @server.tool(name="free_bays", annotations=READ)\n    async def free_bays_tool',
        "    async def free_bays_tool",
    ),
    (
        "20",
        "the server keeps the SDK's localhost-only hosts",
        'enable_dns_rebinding_protection=True, allowed_hosts=[host, f"{host}:*"], allowed_origins=list(origins)',
        'enable_dns_rebinding_protection=True, allowed_hosts=[host, f"{host}:*", "127.0.0.1:8000"], allowed_origins=list(origins)',
    ),
    (
        "20",
        "DNS rebinding protection is off",
        'enable_dns_rebinding_protection=True, allowed_hosts=[host, f"{host}:*"], allowed_origins=list(origins)',
        'enable_dns_rebinding_protection=False, allowed_hosts=[host, f"{host}:*"], allowed_origins=list(origins)',
    ),
    (
        "20",
        "every origin is allowed",
        'enable_dns_rebinding_protection=True, allowed_hosts=[host, f"{host}:*"], allowed_origins=list(origins)',
        'enable_dns_rebinding_protection=True, allowed_hosts=[host, f"{host}:*"], allowed_origins=[*origins, "https://evil.example"]',
    ),
    (
        "20",
        "no size limit",
        "        max_request_body_size=MAX_BODY_BYTES,\n",
        "",
    ),
    (
        "22",
        "the token chooses its own algorithm",
        "            algorithms=ALGORITHMS,\n",
        '            algorithms=["RS256", "HS256"],\n',
    ),
    (
        "22",
        "the audience is not checked",
        '            options={"require": REQUIRED_CLAIMS},\n',
        '            options={"require": REQUIRED_CLAIMS, "verify_aud": False},\n',
    ),
    (
        "22",
        "the issuer is not checked",
        '            options={"require": REQUIRED_CLAIMS},\n',
        '            options={"require": REQUIRED_CLAIMS, "verify_iss": False},\n',
    ),
    (
        "22",
        "an hour of leeway",
        "            leeway=LEEWAY_SECONDS,\n",
        "            leeway=3600,\n",
    ),
    (
        "22",
        "the required claims are not required",
        '            options={"require": REQUIRED_CLAIMS},\n',
        '            options={"require": ["exp"]},\n',
    ),
    (
        "22",
        "the scope is one string",
        '        scopes=str(claims["scope"]).split(),',
        '        scopes=[str(claims["scope"])],',
    ),
    (
        "22",
        "no scope is required",
        '            "required_scopes": [READ_SCOPE],\n',
        '            "required_scopes": [],\n',
    ),
    (
        "22",
        "the token's resource is not checked",
        '            "validate_token_resource": True,\n',
        '            "validate_token_resource": False,\n',
    ),
    (
        "24",
        "a token with no depot is for every depot",
        '    if caller.depot is None:\n        raise ToolError(f"Your sign-in is for no depot. {ASK_IT}")',
        "    if caller.depot is None:\n        return",
    ),
    (
        "24",
        "the plan does not check the depot",
        '        """Today\'s bookings and free bays at your depot."""\n        caller = current_caller()\n        require_scope(caller, "dock:read")\n        require_depot(caller, depot)',
        '        """Today\'s bookings and free bays at your depot."""\n        caller = current_caller()\n        require_scope(caller, "dock:read")',
    ),
    (
        "24",
        "the plan does not check its scope",
        '        """Today\'s bookings and free bays at your depot."""\n        caller = current_caller()\n        require_scope(caller, "dock:read")',
        '        """Today\'s bookings and free bays at your depot."""\n        caller = current_caller()',
    ),
    (
        "24",
        "a proposal needs only the read scope",
        '        require_scope(caller, "dock:propose")',
        '        require_scope(caller, "dock:read")',
    ),
    (
        "24",
        "the yard is looked at before the depot",
        '        require_depot(caller, DEPOT_OF[booking_id.split("-")[1]])\n        return propose(yard, booking_id, bay, proposed_by=caller.client_id)',
        '        result = propose(yard, booking_id, bay, proposed_by=caller.client_id)\n        require_depot(caller, DEPOT_OF[booking_id.split("-")[1]])\n        return result',
    ),
    (
        "24",
        "the proposal does not say who asked",
        "        return propose(yard, booking_id, bay, proposed_by=caller.client_id)",
        "        return propose(yard, booking_id, bay)",
    ),
    (
        "26",
        "a refusal is logged as a failure",
        '        except Refused:\n            audit.write(audit_line(caller.client_id, tool, arguments, "refused", now))\n            raise\n',
        "",
    ),
    (
        "26",
        "every argument is logged",
        '        "arguments": {key: arguments[key] for key in LOGGED_ARGUMENTS if key in arguments},',
        '        "arguments": dict(arguments),',
    ),
    (
        "26",
        "a limited call counts against the caller",
        "    if len(history) < limit:\n        history.append(now)\n        return True\n    return False",
        "    history.append(now)\n    return len(history) <= limit",
    ),
    (
        "26",
        "a call stays in the window one second too long",
        "    while history and now - history[0] >= window:",
        "    while history and now - history[0] > window + 1:",
    ),
    (
        "26",
        "a call with nobody signed in is not logged",
        '            audit.write(audit_line("unknown", tool, arguments, "refused", now))\n',
        "",
    ),
    (
        "26",
        "the limit is checked after the work",
        "        if not allow(history, now):",
        "        if False:",
    ),
    (
        "20",
        "a host with a port is refused",
        'allowed_hosts=[host, f"{host}:*"]',
        "allowed_hosts=[host]",
    ),
    (
        "22",
        "the SDK's own expiry check gets no leeway",
        '        expires_at=int(claims["exp"]) + LEEWAY_SECONDS,',
        '        expires_at=int(claims["exp"]),',
    ),
    (
        "22",
        "a scope that is not a string is read",
        '    if not isinstance(claims["scope"], str):\n        return None\n',
        "",
    ),
    (
        "22",
        "the metadata lists only the read scope",
        '            "scopes_supported": SCOPES_SUPPORTED,\n',
        "",
    ),
    (
        "22",
        "an audience list is taken as text",
        '        resource=AUDIENCE if isinstance(claims["aud"], list) and AUDIENCE in claims["aud"] else str(claims["aud"]),',
        '        resource=str(claims["aud"]),',
    ),
    (
        "24",
        "whoami is dropped",
        '    @server.tool(name="whoami", annotations=READ)\n    async def whoami() -> Caller:\n        """Who this server thinks you are: your client id, your scopes and your depot."""\n        return current_caller()\n',
        "",
    ),
    (
        "26",
        "an unexpected failure writes no line",
        "        except Exception:\n",
        "        except ToolError:\n",
    ),
    (
        "26",
        "whoami skips the guard",
        '        return await guard("whoami", {}, work)',
        "        return current_caller()",
    ),
    (
        "30",
        "an approval is given to the agent",
        '    if job.approves:\n        reason = f"Approving is a person\'s decision, so the agent never does \'{job.name}\'."\n        return Decision(job=job.name, identity="nobody", reason=reason)\n',
        "",
    ),
    (
        "30",
        "a night job tries to act for a person",
        '    if job.trigger == "schedule":',
        '    if job.trigger == "schedule" and not system.per_person:',
    ),
    (
        "30",
        "a person's scope goes on the service account",
        'whose_rights(job, systems).identity == "agent" for scope',
        'whose_rights(job, systems).identity != "nobody" for scope',
    ),
    (
        "30",
        "an approval scope is allowed on the service account",
        '        elif scope in by_identity["nobody"]:',
        '        elif scope in by_identity["nobody"] and False:',
    ),
    (
        "30",
        "a person's scope is called unneeded",
        '        elif scope in by_identity["user"]:',
        '        elif scope in by_identity["user"] and False:',
    ),
    (
        "30",
        "a missing scope is not reported",
        "            if scope not in granted:",
        "            if scope not in granted and False:",
    ),
    (
        "32",
        "the secret travels in the form",
        '        data={"grant_type": CLIENT_CREDENTIALS, "resource": resource, "scope": " ".join(scopes)},\n        auth=httpx2.BasicAuth(CLIENT_ID, secret.get_secret_value()),',
        '        data={\n            "grant_type": CLIENT_CREDENTIALS,\n            "resource": resource,\n            "scope": " ".join(scopes),\n            "client_id": CLIENT_ID,\n            "client_secret": secret.get_secret_value(),\n        },',
    ),
    (
        "32",
        "the refusal repeats the answer",
        'refused {CLIENT_ID}: {error_of(answer)}.")',
        'refused {CLIENT_ID}: {answer.text}.")',
    ),
    (
        "32",
        "a blank secret is accepted",
        '    value = environ.get(SECRET_VARIABLE, "").strip()',
        '    value = environ.get(SECRET_VARIABLE, "")',
    ),
    (
        "32",
        "the token is logged",
        '    log.info("Got a token for %s, valid for %d s", resource, body["expires_in"])',
        '    log.info("Got a token for %s, valid for %d s: %s", resource, body["expires_in"], body["access_token"])',
    ),
    (
        "32",
        "no margin before the expiry",
        "now < token.expires_at - MARGIN_SECONDS",
        "now < token.expires_at",
    ),
    (
        "32",
        "no retry on 401",
        "    if answer.status_code == 401:\n",
        "    if False:\n",
    ),
    (
        "32",
        "the retry never stops",
        '    if answer.status_code == 401:\n        source.forget(sent)\n        answer = await http.get(url, headers={"Authorization": f"Bearer {await source.token()}"})\n',
        '    while answer.status_code == 401:\n        source.forget(sent)\n        sent = await source.token()\n        answer = await http.get(url, headers={"Authorization": f"Bearer {sent}"})\n',
    ),
    (
        "34",
        "a scope she lacks is asked for anyway",
        "        raise NotHeld(f\"The person does not hold {', '.join(missing)}, so the agent cannot get it for them.\")\n",
        "        pass\n",
    ),
    (
        "34",
        "the wrong token type",
        '        "subject_token_type": ACCESS_TOKEN_TYPE,',
        '        "subject_token_type": "urn:ietf:params:oauth:token-type:id_token",',
    ),
    (
        "34",
        "a wider token is used",
        "        or not set(given) <= set(scopes)\n",
        "",
    ),
    (
        "34",
        "the actor is not checked",
        "        or actor != CLIENT_ID\n",
        "",
    ),
    (
        "34",
        "another person's token is used",
        '        or claims["sub"] != person["sub"]\n',
        "",
    ),
    (
        "30",
        "a missing-scope finding leaves out the job that needs it",
        """findings.append(f"{scope} is missing: '{by_identity['agent'][scope]}' needs it.")""",
        """findings.append(f"{scope} is missing.")""",
    ),
    (
        "32",
        "an error reply that is not JSON crashes the refusal",
        'refused {CLIENT_ID}: {error_of(answer)}.")',
        "refused {CLIENT_ID}: {answer.json().get('error', 'no reason')}.\")",
    ),
    (
        "32",
        "the secret travels in the form as well as the header",
        '        data={"grant_type": CLIENT_CREDENTIALS, "resource": resource, "scope": " ".join(scopes)},\n',
        '        data={"grant_type": CLIENT_CREDENTIALS, "resource": resource, "scope": " ".join(scopes),\n'
        '              "client_secret": secret.get_secret_value()},\n',
    ),
    (
        "34",
        "an error reply that is not JSON crashes the refusal",
        'refused the exchange: {error_of(answer)}.")',
        "refused the exchange: {answer.json().get('error', 'no reason')}.\")",
    ),
    (
        "34",
        "a 200 with no token in it crashes the exchange",
        '    token = body.get("access_token") if isinstance(body, dict) else None\n    if not isinstance(token, str):\n        raise refused\n',
        '    token = body["access_token"]\n',
    ),
    (
        "32",
        "a 401 clears the cache instead of forgetting the token that was sent",
        "        source.forget(sent)\n",
        "        source.current = None\n",
    ),
    (
        "34",
        "the issuer of the new token is not checked",
        "            audience=resource,\n            issuer=ISSUER,\n",
        "            audience=resource,\n",
    ),
    (
        "32",
        "a 200 with no token in it crashes the fetch",
        '        raise TokenRefused(f"The identity provider refused {CLIENT_ID}: no token in the answer.")\n',
        "        pass\n",
    ),
    (
        "32",
        "any refusal is retried with a new token",
        "    if answer.status_code == 401:\n",
        "    if answer.status_code >= 400:\n",
    ),
    (
        "32",
        "the token is sent to any url",
        '    if url != source.resource and not url.startswith(source.resource + "/"):\n',
        "    if False:\n",
    ),
    (
        "36",
        "metadata on another host is fetched",
        '    if where.scheme != "https" or where.netloc != urlsplit(server_url).netloc:\n',
        "    if False:\n",
    ),
    (
        "36",
        "metadata that cannot be read crashes discovery",
        "    if answer.status_code != 200 or not isinstance(body, dict):\n        raise unreadable\n",
        "",
    ),
    (
        "34",
        "the signature of the new token is not checked",
        '            options={"require": REQUIRED_CLAIMS},\n        )\n    except jwt.PyJWTError',
        '            options={"require": REQUIRED_CLAIMS, "verify_signature": False},\n        )\n    except jwt.PyJWTError',
    ),
    (
        "34",
        "the audience of the new token is not checked",
        '            audience=resource,\n            issuer=ISSUER,\n            options={"require": REQUIRED_CLAIMS},\n        )\n    except jwt.PyJWTError as error:\n        raise refused from error\n    act = claims.get("act")\n    actor = str(act.get("sub", "")) if isinstance(act, dict) else ""\n    given = str(claims.get("scope", "")).split()\n    if (\n        claims["aud"] != resource\n        or claims["sub"]',
        '            issuer=ISSUER,\n            options={"require": REQUIRED_CLAIMS, "verify_aud": False},\n        )\n    except jwt.PyJWTError as error:\n        raise refused from error\n    act = claims.get("act")\n    actor = str(act.get("sub", "")) if isinstance(act, dict) else ""\n    given = str(claims.get("scope", "")).split()\n    if (\n        claims["sub"]',
    ),
    (
        "34",
        "a token for two audiences is used",
        '        claims["aud"] != resource\n        or ',
        "        ",
    ),
    (
        "34",
        "a token that outlives the person's is used",
        '        or int(claims["exp"]) > int(person["exp"])\n',
        "",
    ),
    (
        "34",
        "an actor given as text is taken as the actor's name",
        '    actor = str(act.get("sub", "")) if isinstance(act, dict) else ""\n',
        '    actor = str(act.get("sub", "")) if isinstance(act, dict) else str(act or "")\n',
    ),
    (
        "36",
        "discovery sends a token",
        "    first = await http.post(server_url, json={})\n",
        '    first = await http.post(server_url, json={}, headers={"Authorization": "Bearer leaked-token"})\n',
    ),
    (
        "36",
        "ask_all signs in without a preflight",
        '        if problems:\n            raise SignInProblem(" ".join(problems))\n',
        "",
    ),
    (
        "36",
        "an unprotected server is trusted",
        "    if first.status_code != 401:\n",
        "    if first.status_code not in (200, 401):\n",
    ),
    (
        "36",
        "any identity provider is trusted",
        "    if ISSUER not in found.authorization_servers:",
        "    if False:",
    ),
    (
        "36",
        "the metadata's address is not compared",
        "    if found.resource != server_url:",
        "    if False:",
    ),
    (
        "36",
        "every scope is asked of every server",
        "        scopes=SCOPES[server_url],",
        "        scopes=sorted({scope for wanted in SCOPES.values() for scope in wanted}),",
    ),
    (
        "36",
        "one sign-in for every server",
        "                auth = make_auth(server_url, secret, factory)",
        "                auth = make_auth(calls[0][0], secret, factory)",
    ),
    (
        "40",
        "the version does not go up",
        '    booking.bay = proposal.to_bay\n    booking.version += 1\n    proposal.status = "done"\n    return booking',
        '    booking.bay = proposal.to_bay\n    proposal.status = "done"\n    return booking',
    ),
    (
        "40",
        "a program may decide",
        '    if not caller.name:\n        raise Refused("A decision needs a named person. Sign in as yourself, not as a program.")\n',
        "",
    ),
    (
        "40",
        "a supervisor of another depot may decide",
        "    require_depot(caller, yard.bookings[proposal.booking_id].depot)\n    if caller.subject == proposal.proposer:",
        "    if caller.subject == proposal.proposer:",
    ),
    (
        "40",
        "whoever proposed may decide",
        '    if caller.subject == proposal.proposer:\n        raise Refused(f"You proposed {proposal_id}; another person decides it.")\n',
        "",
    ),
    (
        "40",
        "four-eyes compares programs, not people",
        "    if caller.subject == proposal.proposer:",
        "    if caller.client_id == proposal.proposed_by:",
    ),
    (
        "40",
        "a proposal is decided twice",
        '    if proposal.status != "waiting":\n        raise ToolError(f"{proposal_id} is already {proposal.status}.")\n',
        "",
    ),
    (
        "40",
        "who decided is not recorded",
        "    proposal.decider = caller.subject\n",
        "",
    ),
    (
        "40",
        "when it was decided is not recorded",
        "    proposal.decided_at = at\n",
        "",
    ),
    (
        "40",
        "decide is not marked destructive",
        '    @server.tool(name="decide", annotations=ACT)',
        '    @server.tool(name="decide", annotations=DRAFT)',
    ),
    (
        "40",
        "waiting shows every status",
        'for p in sorted(here, key=lambda p: p.proposal_id) if p.status == "waiting"]',
        "for p in sorted(here, key=lambda p: p.proposal_id)]",
    ),
    (
        "40",
        "anyone may propose",
        '            require_scope(caller, "dock:propose")\n',
        "",
    ),
    (
        "40",
        "a proposal for another depot is let through",
        '            require_depot(caller, DEPOT_OF[booking_id.split("-")[1]])\n',
        "",
    ),
    (
        "40",
        "the proposing program is fixed",
        "propose(yard, booking_id, bay, caller.client_id, caller.subject, at=now())",
        'propose(yard, booking_id, bay, "acme-coordinator", caller.subject, at=now())',
    ),
    (
        "40",
        "the proposer is the program, not the person",
        "propose(yard, booking_id, bay, caller.client_id, caller.subject, at=now())",
        "propose(yard, booking_id, bay, caller.client_id, caller.client_id, at=now())",
    ),
    (
        "40",
        "a decision writes no audit line",
        'await run("decide", {"proposal_id": proposal_id, "decision": decision}, work)',
        'await guard(AuditLog(), now)("decide", {"proposal_id": proposal_id, "decision": decision}, work)',
    ),
    (
        "42",
        "the fingerprint ignores the order of keys",
        '    return hashlib.sha256(json.dumps(change, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()',
        '    return hashlib.sha256(json.dumps(change).encode("utf-8")).hexdigest()',
    ),
    (
        "42",
        "a changed booking is not noticed",
        "    if booking.version != proposal.booking_version:\n",
        "    if False:\n",
    ),
    (
        "42",
        "a taken bay is not noticed",
        "    if proposal.to_bay not in yard.free_bays(booking.depot):\n",
        "    if False:\n",
    ),
    (
        "42",
        "a proposal never expires",
        "    if now - proposal.proposed_at > PROPOSAL_TTL_SECONDS:\n",
        "    if False:\n",
    ),
    (
        "42",
        "exactly an hour is too late",
        "    if now - proposal.proposed_at > PROPOSAL_TTL_SECONDS:\n",
        "    if now - proposal.proposed_at >= PROPOSAL_TTL_SECONDS:\n",
    ),
    (
        "42",
        "the fingerprint is not compared",
        "    if approved_fingerprint != fingerprint(change_of(yard, proposal)):\n",
        "    if not approved_fingerprint:\n",
    ),
    (
        "42",
        "a stale proposal keeps waiting",
        '    if reason is not None:\n        proposal.status = "expired"\n',
        "    if reason is not None:\n",
    ),
    (
        "42",
        "a rejection does not record who decided",
        "        proposal.decided_by, proposal.decider, proposal.decided_at = caller.name, caller.subject, now\n        return",
        "        proposal.decided_by = caller.name\n        return",
    ),
    (
        "42",
        "an approval does not record when",
        "    proposal.decided_by, proposal.decider, proposal.decided_at = caller.name, caller.subject, now\n    carry_out",
        "    proposal.decided_by, proposal.decider = caller.name, caller.subject\n    carry_out",
    ),
    (
        "42",
        "an approval without a fingerprint reaches decide_exact",
        '            if decision == "approve" and fingerprint is None:\n                raise ToolError("An approval needs the fingerprint that show_change gives. Call show_change first.")\n',
        "",
    ),
    (
        "40",
        "the read tools are not audited",
        'await run("free_bays", {"depot": depot}, work)',
        'await guard(AuditLog(), time.time)("free_bays", {"depot": depot}, work)',
    ),
    (
        "44",
        "the question adds the model's words",
        "        f\"to bay {change['to_bay']}? Yes moves it now; no rejects it.\"",
        "        f\"to bay {change['to_bay']}? Yes moves it now; no rejects it. {change.get('note', '')}\"",
    ),
    (
        "44",
        "a closed form is a no",
        '    if isinstance(answer, CancelledElicitation):\n        return "unanswered"\n',
        "",
    ),
    (
        "44",
        "a declined form is no answer",
        '    return "rejected"\n\n\ndef make_dock_server',
        '    return "unanswered"\n\n\ndef make_dock_server',
    ),
    (
        "44",
        "a client that cannot ask is asked anyway",
        "            if capabilities is None or capabilities.elicitation is None:\n                raise ToolError(NO_FORM)\n",
        "",
    ),
    (
        "44",
        "the person is asked before the checks",
        "            proposal = check_decider(yard, proposal_id, caller, now())\n        except",
        "            proposal = yard.proposals[proposal_id]\n        except",
    ),
    (
        "44",
        "the body does not check who decides again",
        "            proposal = check_decider(yard, proposal_id, caller, now())\n            outcome",
        "            proposal = yard.proposals[proposal_id]\n            outcome",
    ),
    (
        "44",
        "a yes is carried out on a yard that has moved",
        "                reason = no_longer_true(yard, proposal, now())",
        "                reason = None",
    ),
    (
        "44",
        "an expired proposal keeps waiting",
        '                    proposal.status = "expired"\n',
        "",
    ),
    (
        "44",
        "a refusal before the form writes no audit line",
        '            audit.write(audit_line(caller, "confirm_move", {"proposal_id": proposal_id}, outcome, now()))\n',
        "",
    ),
    (
        "44",
        "who decided is not recorded",
        "caller.name, caller.subject, now()",
        "caller.name, None, now()",
    ),
    (
        "46",
        "a timeout at level 2 escalates again",
        '            return "escalate" if run["level"] == 1 else "expire"',
        '            return "escalate"',
    ),
    (
        "46",
        "the escalation keeps the old deadline",
        '        return {"level": 2, "deadline": run["deadline"] + DEADLINE_SECONDS}',
        '        return {"level": 2, "deadline": run["deadline"]}',
    ),
    (
        "46",
        "the deadline check fires a minute early",
        '        if run is not None and run["deadline"] <= now:',
        '        if run is not None and run["deadline"] <= now + 60:',
    ),
    (
        "46",
        "the regional manager is not told",
        "        outbox.send(REGIONAL_MANAGER, text, event=event)\n",
        "",
    ),
    (
        "46",
        "an answer is not checked for a named person",
        '        if not caller.name:\n            raise Refused("A decision needs a named person. Sign in as yourself, not as a program.")\n',
        "",
    ),
    (
        "46",
        "the proposer may answer",
        '        if caller.subject == proposal.proposer:\n            raise Refused(f"You proposed {proposal_id}; another person decides it.")\n',
        "",
    ),
    (
        "46",
        "four-eyes compares programs, not people",
        "        if caller.subject == proposal.proposer:",
        "        if caller.client_id == proposal.proposed_by:",
    ),
    (
        "46",
        "an expired proposal keeps waiting",
        '        yard.proposals[proposal_id].status = "expired"  # last, after the notice and the line\n',
        "",
    ),
    (
        "46",
        "a late answer is let through",
        '        if now > run["deadline"]:\n            raise ToolError(f"{proposal_id} passed its deadline; the deadline check passes it on.")\n',
        "",
    ),
    (
        "46",
        "a depot supervisor decides after the escalation",
        "        require_scope(caller, proposal.needs)\n        reply",
        "        reply",
    ),
    (
        "46",
        "the approved node trusts the yard",
        "        reason = still_true(yard, proposal)\n",
        "        reason = None\n",
    ),
    (
        "46",
        "approved overwrites a decision made on the screen",
        "        elsewhere = decided_elsewhere(proposal)\n        if elsewhere is not None:\n            return elsewhere\n        reason = still_true",
        "        reason = still_true",
    ),
    (
        "46",
        "rejected overwrites a decision made on the screen",
        '        elsewhere = decided_elsewhere(proposal)\n        if elsewhere is not None:\n            return elsewhere\n        proposal.status = "rejected"',
        '        proposal.status = "rejected"',
    ),
    (
        "46",
        "escalate ignores a decision made on the screen",
        '        elsewhere = decided_elsewhere(yard.proposals[proposal_id])\n        if elsewhere is not None:\n            return elsewhere\n        event = f"{proposal_id}:1:escalated"',
        '        event = f"{proposal_id}:1:escalated"',
    ),
    (
        "46",
        "expire overwrites a decision made on the screen",
        '        elsewhere = decided_elsewhere(yard.proposals[proposal_id])\n        if elsewhere is not None:\n            return elsewhere\n        event = f"{proposal_id}:expired"',
        '        event = f"{proposal_id}:expired"',
    ),
    (
        "46",
        "the approved node is not safe to run twice",
        '        if proposal.status == "done" and by_this_run(proposal, run):\n            return {"outcome": "done"}\n',
        "",
    ),
    (
        "46",
        "a retried escalation tells the regional manager again",
        "        outbox.send(REGIONAL_MANAGER, text, event=event)",
        "        outbox.send(REGIONAL_MANAGER, text)",
    ),
    (
        "46",
        "a retried escalation writes a second audit line",
        "        audit.write(line, event=event)\n        proposal = yard.proposals[proposal_id]",
        "        audit.write(line)\n        proposal = yard.proposals[proposal_id]",
    ),
    (
        "46",
        "a retried expiry tells the coordinator again",
        "        outbox.send(COORDINATOR, text, event=event)",
        "        outbox.send(COORDINATOR, text)",
    ),
    (
        "46",
        "an escalation writes no audit line",
        "        audit.write(line, event=event)\n        proposal = yard.proposals[proposal_id]",
        "        proposal = yard.proposals[proposal_id]",
    ),
    (
        "46",
        "an expiry writes no audit line",
        '        audit.write(line, event=event)\n        yard.proposals[proposal_id].status = "expired"',
        '        yard.proposals[proposal_id].status = "expired"',
    ),
    (
        "46",
        "an answer writes no audit line",
        '    return audited(audit, caller, {"proposal_id": proposal_id, "decision": decision}, now, work)',
        "    return work()",
    ),
    (
        "46",
        "the answer does not say who decided",
        '"decider": caller.subject, "at": now}',
        '"decider": None, "at": now}',
    ),
    (
        "46",
        "a run stopped midway is never carried on",
        '        if stopped_midway(app, proposal_id):\n            app.invoke(None, thread(proposal_id), durability="sync")\n            resumed.append(proposal_id)\n            continue\n',
        "",
    ),
    (
        "46",
        "an answer resumes without durability sync",
        'thread(proposal_id), durability="sync"))',
        "thread(proposal_id)))",
    ),
    (
        "40",
        "the escalated scope is not checked on the screen",
        "    require_scope(caller, proposal.needs)\n    if proposal.decide_by",
        "    if proposal.decide_by",
    ),
    (
        "40",
        "a decision after the deadline counts on the screen",
        '    if proposal.decide_by is not None and at > proposal.decide_by:\n        raise ToolError(f"{proposal_id} passed its deadline; the deadline check passes it on.")\n    proposal.decided_by',
        "    proposal.decided_by",
    ),
    (
        "42",
        "decide_exact ignores the escalated scope",
        "    require_scope(caller, proposal.needs)\n",
        "",
    ),
    (
        "42",
        "decide_exact ignores the proposal's deadline",
        '    if proposal.decide_by is not None and at > proposal.decide_by:\n        raise ToolError(f"{proposal_id} passed its deadline; the deadline check passes it on.")\n',
        "",
    ),
    (
        "44",
        "confirm_move ignores the escalated scope",
        "    require_scope(caller, proposal.needs)\n",
        "",
    ),
    (
        "44",
        "confirm_move ignores the proposal's deadline",
        '    if proposal.decide_by is not None and at > proposal.decide_by:\n        raise ToolError(f"{proposal_id} passed its deadline; the deadline check passes it on.")\n',
        "",
    ),
    (
        "46",
        "the escalation does not hand the decision on",
        '        proposal.needs, proposal.decide_by = REGIONAL_SCOPE, run["deadline"] + DEADLINE_SECONDS\n',
        "",
    ),
    (
        "46",
        "an answer checked at an older level counts",
        '        if run.get("checked_level") != run["level"]:',
        "        if False:",
    ),
    (
        "46",
        "expire sets the status before the notice",
        '        event = f"{proposal_id}:expired"\n        text = f"{proposal_id} expired: nobody decided in 30 minutes.',
        '        yard.proposals[proposal_id].status = "expired"\n        event = f"{proposal_id}:expired"\n        text = f"{proposal_id} expired: nobody decided in 30 minutes.',
    ),
    (
        "46",
        "rejected is not safe to run twice",
        '        if proposal.status == "rejected" and by_this_run(proposal, run):\n            return {"outcome": "rejected"}\n',
        "",
    ),
    (
        "46",
        "the carry-on resume is not durable",
        '            app.invoke(None, thread(proposal_id), durability="sync")',
        "            app.invoke(None, thread(proposal_id))",
    ),
    (
        "46",
        "an approval that expires writes no audit line",
        '            audit.write(\n                audit_line(by, "approved", {"proposal_id": proposal.proposal_id}, "expired", run["at"]), event=event\n            )\n',
        "",
    ),
    (
        "50",
        "Claude Code's own tools are left on",
        "        tools=[],\n        allowed_tools=[],\n",
        "        allowed_tools=[],\n",
    ),
    (
        "50",
        "every tool runs without a check",
        '        permission_mode="dontAsk",',
        '        permission_mode="bypassPermissions",',
    ),
    ("50", "settings files on the computer are read", "        setting_sources=[],\n", ""),
    (
        "50",
        "a run that hits a limit is lost",
        "    except ResultError:\n        if not run.outcome:\n            raise\n",
        "    except ResultError:\n        raise\n",
    ),
    (
        "50",
        "a crash is reported as a run",
        "    except ResultError:\n        if not run.outcome:\n            raise\n",
        "    except Exception:\n        pass\n",
    ),
    (
        "50",
        "the model's words are logged",
        '        "tools_called": list(run.tools_called),\n',
        '        "tools_called": list(run.tools_called),\n        "texts": run.texts,\n',
    ),
    ("50", "an error result is reported as a success", "                run.is_error = message.is_error\n", ""),
    (
        "50",
        "the cost is not rounded",
        '        "cost_usd": round(run.cost_usd, 4),',
        '        "cost_usd": run.cost_usd,',
    ),
    (
        "52",
        "the server's own name is its key",
        'mcp_servers={"telematics": make_telematics_server(feed), "dock": in_process(dock)},',
        'mcp_servers={"telematics": make_telematics_server(feed), "acme-dock": in_process(dock)},',
    ),
    (
        "52",
        "the driver is in the result",
        '            "minutes_late": position.minutes_late,\n',
        '            "minutes_late": position.minutes_late,\n            "driver": position.driver,\n',
    ),
    ("52", "an unknown lorry is not an error", ', "is_error": True}', "}"),
    (
        "52",
        "decide is left in the model's view",
        'disallowed_tools=[full_name("dock", "waiting"), full_name("dock", "decide")]',
        'disallowed_tools=[full_name("dock", "waiting")]',
    ),
    (
        "52",
        "the token file is written in place",
        '    descriptor, temporary = tempfile.mkstemp(dir=folder, prefix=".mcp-", suffix=".json")\n    try:\n        with os.fdopen(descriptor, "w", encoding="utf-8") as file:\n            json.dump(config, file)\n        os.replace(temporary, path)\n    except BaseException:\n        Path(temporary).unlink(missing_ok=True)\n        raise\n',
        '    path.write_text(json.dumps(config), encoding="utf-8")\n',
    ),
    (
        "52",
        "the set-up in a log shows the servers' configs",
        '{name: config.get("type", "stdio") for name, config in options.mcp_servers.items()}',
        '{name: {k: v for k, v in config.items() if k != "instance"} for name, config in options.mcp_servers.items()}',
    ),
    (
        "52",
        "servers given as a string of JSON are logged",
        'or not options.mcp_servers.lstrip().startswith("{")',
        "or True",
    ),
    (
        "52",
        "the token file is left behind when the write fails",
        "        Path(temporary).unlink(missing_ok=True)\n",
        "        pass\n",
    ),
    (
        "54",
        "the act tier is refused only in the callback",
        "        if tool not in ACT_TOOLS:\n            return {}\n",
        "        return {}\n",
    ),
    ("54", "the refusing hook fails open", ', on_failure="block")]', ")]"),
    (
        "54",
        "the callback refuses with no line",
        '        log.write(agent_line(tool, context.tool_use_id or "", tool_input, "refused", now()))\n',
        "",
    ),
    (
        "54",
        "a failure is logged as done",
        '"failed" if hook_input["hook_event_name"] == "PostToolUseFailure" else "done"',
        '"done"',
    ),
    (
        "54",
        "an error result delivered as PostToolUse is logged as done",
        '        if isinstance(response, dict) and (response.get("isError") or response.get("is_error")):\n            outcome = "failed"  # an MCP error result, delivered as PostToolUse\n',
        "",
    ),
    (
        "54",
        "a repeated event is logged twice",
        '        if line["tool_use_id"] in self.seen:\n            return\n',
        "",
    ),
    (
        "54",
        "every argument is logged",
        "            for key, valid in LOGGED_ARGUMENTS.items()\n            if key in tool_input and valid(tool_input[key])\n",
        "            for key in tool_input\n",
    ),
    (
        "54",
        "a value that is not of its type is logged",
        "            if key in tool_input and valid(tool_input[key])\n",
        "            if key in tool_input\n",
    ),
    (
        "54",
        "proposals run without asking",
        "        allowed_tools=list(READ_TOOLS),",
        "        allowed_tools=[*READ_TOOLS, *DRAFT_TOOLS],",
    ),
    (
        "56",
        "the graph calls a refused tool",
        '            if reason is not None:\n                results.append({**found, "is_error": True, "text": reason})\n                continue\n',
        "",
    ),
    (
        "56",
        "the turn limit is off by one",
        '        if state.get("turns", 0) >= max_turns:',
        '        if state.get("turns", 0) > max_turns:',
    ),
    (
        "56",
        "a recording that ends on a tool call is an error",
        'return {"outcome": "success"}  # the recording ends on a tool call',
        'return {"outcome": "error_max_turns"}  # the recording ends on a tool call',
    ),
    ("56", "a call with no result counts as done", "errors.get(use.id, True)", "errors.get(use.id, False)"),
    (
        "56",
        "the graph's arguments keep their own order",
        'Call(found["tool"], as_json(found["input"]), bool(found["is_error"]))',
        'Call(found["tool"], json.dumps(found["input"]), bool(found["is_error"]))',
    ),
    (
        "56",
        "the price is per thousand tokens",
        "for kind, price in PRICE_PER_MILLION.items()) / 1_000_000",
        "for kind, price in PRICE_PER_MILLION.items()) / 1_000",
    ),
    ("60", "the analyst can propose", "        tools=list(READ_TOOLS),", "        tools=[*READ_TOOLS, *DRAFT_TOOLS],"),
    ("60", "the analyst has no turn limit", "        maxTurns=ANALYST_TURNS,\n", ""),
    ("60", "the coordinator has no Agent tool", "        tools=[AGENT_TOOL],", "        tools=[],"),
    (
        "60",
        "the analyst's results are counted as the coordinator's",
        "if isinstance(message, UserMessage) and message.parent_tool_use_id is None and isinstance(message.content, list)",
        "if isinstance(message, UserMessage) and isinstance(message.content, list)",
    ),
    (
        "60",
        "the coordinator's calls are counted as the analyst's",
        "        if isinstance(message, AssistantMessage) and message.parent_tool_use_id == agent_call_id:",
        "        if isinstance(message, AssistantMessage):",
    ),
    (
        "60",
        "a sub-agent call with no report counts as a success",
        "    run = AnalystRun()\n",
        "    run = AnalystRun(is_error=False)\n",
    ),
    (
        "62",
        "the earliest free bay is chosen, not the earliest start",
        "    options = [(max(arrival, minutes(time)), bay) for bay, time in free_from.items()]",
        "    options = [(minutes(time), bay) for bay, time in free_from.items()]",
    ),
    (
        "62",
        "a tie goes to the highest bay",
        "    start, bay = min(options)",
        "    start, bay = min(options, key=lambda o: (o[0], -o[1]))",
    ),
    (
        "62",
        "a negative delay is accepted",
        '        raise ValueError("minutes_late cannot be negative.")',
        "        pass",
    ),
    (
        "62",
        "the front matter has no closing line",
        '    return f"---\\nname: {name}\\ndescription: {description}\\n---\\n\\n',
        '    return f"---\\nname: {name}\\ndescription: {description}\\n\\n',
    ),
    ("62", "a description on two lines is accepted", ' or "\\n" in description', ""),
    ("62", "the skill is read from the settings folders", "        setting_sources=[],\n", ""),
    ("62", "every skill is turned on", "        skills=[SKILL],", '        skills="all",'),
    ("64", "the name is not compared with the folder", "    if name != folder.name:\n", "    if False:\n"),
    (
        "64",
        "a description that does not say when passes",
        '    elif not description.startswith("Use when"):\n',
        "    elif False:\n",
    ),
    ("64", "a missing file is not reported", "        if not (folder / file).is_file():\n", "        if False:\n"),
    ("64", "a forbidden tool is not reported", "        if tool not in tools:\n", "        if False:\n"),
    (
        "64",
        "a finding is reported twice",
        "    for tool in sorted(set(TOOL_MENTION.findall(body))):",
        "    for tool in TOOL_MENTION.findall(body):",
    ),
    (
        "64",
        "folders are checked out of order",
        "    folders = sorted(path for path in skills.iterdir() if path.is_dir()) if skills.is_dir() else []",
        "    folders = sorted((path for path in skills.iterdir() if path.is_dir()), reverse=True) if skills.is_dir() else []",
    ),
    ("64", "a refused skill is counted as chosen", "if failed.get(call.id) is False]", "if call.id in failed]"),
]


# Bugs that only a POSIX file mode shows: Windows keeps no such mode, so their tests are skipped there, and so are they.
POSIX_ONLY = {("52", "the token file is written in place")}


@pytest.mark.parametrize(("step", "bug", "old", "new"), PLANTED, ids=[f"{step}: {bug}" for step, bug, _, _ in PLANTED])
def test_the_steps_tests_catch_the_planted_bug(step, bug, old, new, tmp_path):
    if (step, bug) in POSIX_ONLY and sys.platform == "win32":
        pytest.skip("the tests that catch this bug check a POSIX file mode")
    copy = tmp_path / step
    shutil.copytree(
        EXERCISES / step / "solution",
        copy,
        ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"),
    )
    source = (copy / "main.py").read_text(encoding="utf-8")
    assert source.count(old) == 1, f"the text to replace is not in the solution once: {old!r}"
    (copy / "main.py").write_text(source.replace(old, new), encoding="utf-8")
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--tb=short"],
        cwd=copy,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert result.returncode == 1, f"{step}: the tests pass with the bug '{bug}':\n{result.stdout[-2000:]}"
    # Caught means a test's own check failed. A test that only crashes on the bug proves nothing about the
    # specification.
    assert CAUGHT.search(result.stdout), f"{step}: the bug '{bug}' only crashes the tests:\n{result.stdout[-2000:]}"
