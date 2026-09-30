"""The owner's domains: are they up, what do they point at, and - only when
confirmed and allow-listed - change where one points.

Phase 6, track 4. Three tools:

| tool             | permission | needs                                   |
|------------------|------------|-----------------------------------------|
| `domain_status`  | READ       | `KAI_DOMAINS` (no credentials)          |
| `dns_records`    | READ       | a Cloudflare token and zone             |
| `dns_set_record` | DANGEROUS  | the same, and `KAI_TOOLS_DANGEROUS`     |

`domain_status` asks the questions a person would: does the name resolve, does
HTTPS answer, and when does the certificate run out. It talks only to the
domains the owner listed - the model picks *which*, never a host of its own.

`dns_set_record` is DANGEROUS on purpose. A wrong record takes a site off the
internet for everyone, so it is refused outright unless the owner has put its
name in `KAI_TOOLS_DANGEROUS`, and even then each call stops for a confirmation
that names the exact record. It can only touch names inside the configured
zone, and only A, AAAA, CNAME and TXT records.

The Cloudflare token is read from the environment, sent only to Cloudflare, and
never shown to the model or written to a log.
"""

from __future__ import annotations

import json
import socket
import ssl
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import Any

from kai.config import CloudflareConfig
from kai.errors import ToolInputError
from kai.tools.base import Parameter, Permission, Result

TIMEOUT = 6.0
CLOUDFLARE = "https://api.cloudflare.com/client/v4"
RECORD_TYPES = ("A", "AAAA", "CNAME", "TXT")
SOON_DAYS = 14
"""A certificate with fewer days than this left is worth saying out loud."""


def probe(domain: str) -> dict[str, Any]:
    """Resolve it, open HTTPS, read the certificate's end date. Each step that
    fails says so and the rest still run where they can."""
    found: dict[str, Any] = {"domain": domain}
    try:
        infos = socket.getaddrinfo(domain, 443, type=socket.SOCK_STREAM)
        found["addresses"] = sorted({info[4][0] for info in infos})
    except OSError as error:
        found["error"] = f"does not resolve ({error})"
        return found
    try:
        context = ssl.create_default_context()
        with (
            socket.create_connection((domain, 443), timeout=TIMEOUT) as raw,
            context.wrap_socket(raw, server_hostname=domain) as tls,
        ):
            certificate = tls.getpeercert() or {}
        ends = datetime.fromtimestamp(
            ssl.cert_time_to_seconds(str(certificate["notAfter"])), tz=UTC
        )
        found["certificate_ends"] = ends.date().isoformat()
        found["certificate_days_left"] = (ends - datetime.now(UTC)).days
    except (OSError, ssl.SSLError, KeyError, ValueError) as error:
        found["error"] = f"HTTPS did not answer cleanly ({error})"
        return found
    try:
        request = urllib.request.Request(
            f"https://{domain}/",
            method="HEAD",
            headers={"User-Agent": "kai-domain-status"},
        )
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:  # noqa: S310 - https, owner's own domain
            found["http_status"] = response.status
    except urllib.error.HTTPError as error:
        found["http_status"] = error.code  # it answered; 401 and 403 are answers
    except (urllib.error.URLError, OSError) as error:
        found["error"] = f"the site did not answer ({getattr(error, 'reason', error)})"
    return found


class DomainStatus:
    """Whether the owner's domains resolve, answer, and have a valid certificate."""

    name = "domain_status"
    permission = Permission.READ

    def __init__(
        self,
        domains: tuple[str, ...],
        probe_with: Callable[[str], dict[str, Any]] = probe,
    ) -> None:
        self._domains = domains
        self._probe = probe_with
        names = ", ".join(domains)
        self.description = (
            "Check Kaiwen's own domains: whether each resolves, answers over "
            f"HTTPS, and how long its certificate has left. Domains: {names}."
        )
        self.parameters = (
            Parameter(
                name="domain",
                description=f"One of: {names}. Leave out to check all of them.",
                required=False,
            ),
        )

    def run(self, arguments: Mapping[str, Any]) -> Result:
        asked = str(arguments.get("domain") or "").strip().lower()
        if asked and asked not in self._domains:
            raise ToolInputError(
                f"{asked!r} is not one of the domains: {', '.join(self._domains)}"
            )
        results = [
            self._probe(domain) for domain in ([asked] if asked else self._domains)
        ]
        lines = []
        healthy = True
        for found in results:
            if "error" in found:
                healthy = False
                lines.append(f"- {found['domain']}: {found['error']}")
                continue
            days = found.get("certificate_days_left")
            note = (
                f", certificate good for {days} more days" if days is not None else ""
            )
            if days is not None and days < SOON_DAYS:
                healthy = False
                note = f", CERTIFICATE ENDS IN {days} DAYS"
            lines.append(
                f"- {found['domain']}: up (HTTP {found.get('http_status', '?')}){note}"
            )
        return Result(
            tool=self.name,
            ok=healthy,
            output="\n".join(lines),
            data={"domains": results},
        )


class _Cloudflare:
    def __init__(
        self, config: CloudflareConfig, opener: Callable[..., Any] | None = None
    ) -> None:
        self._config = config
        self._open = opener or urllib.request.urlopen

    def call(
        self, method: str, path: str, body: Mapping[str, Any] | None = None
    ) -> Any:
        request = urllib.request.Request(
            f"{CLOUDFLARE}/zones/{self._config.zone_id}{path}",
            data=json.dumps(body).encode() if body is not None else None,
            method=method,
            headers={
                "Authorization": f"Bearer {self._config.token}",
                "Content-Type": "application/json",
            },
        )
        with self._open(request, timeout=TIMEOUT) as response:
            return json.loads(response.read())

    def records(self, name: str = "", kind: str = "") -> list[dict[str, Any]]:
        query = {"per_page": "100"}
        if name:
            query["name"] = name
        if kind:
            query["type"] = kind
        found = self.call("GET", "/dns_records?" + urllib.parse.urlencode(query))
        return list(found.get("result") or [])


def _cloudflare_failure(tool: str, error: Exception) -> Result:
    if isinstance(error, urllib.error.HTTPError):
        return Result(tool=tool, ok=False, output=f"Cloudflare answered {error.code}")
    reason = getattr(error, "reason", error)
    return Result(tool=tool, ok=False, output=f"Cloudflare is unreachable: {reason}")


class DnsRecords:
    """What the zone's DNS says now."""

    name = "dns_records"
    permission = Permission.READ
    parameters = ()

    def __init__(
        self, config: CloudflareConfig, api: _Cloudflare | None = None
    ) -> None:
        self._config = config
        self._api = api or _Cloudflare(config)
        self.description = f"List the DNS records of {config.zone_name}, read-only."

    def run(self, arguments: Mapping[str, Any]) -> Result:
        del arguments
        try:
            records = self._api.records()
        except (urllib.error.URLError, OSError, ValueError) as error:
            return _cloudflare_failure(self.name, error)
        rows = [
            {
                "name": r.get("name"),
                "type": r.get("type"),
                "content": str(r.get("content"))[:120],
                "proxied": bool(r.get("proxied")),
            }
            for r in records
        ]
        lines = [
            f"- {r['type']} {r['name']} -> {r['content']}"
            + (" (proxied)" if r["proxied"] else "")
            for r in rows
        ]
        return Result(
            tool=self.name,
            ok=True,
            output="\n".join(lines) or "The zone has no records.",
            data={"records": rows},
        )


class DnsSetRecord:
    """Create or replace one DNS record. Allow-listed and confirmed first."""

    name = "dns_set_record"
    permission = Permission.DANGEROUS
    target = "name"

    def __init__(
        self, config: CloudflareConfig, api: _Cloudflare | None = None
    ) -> None:
        self._config = config
        self._api = api or _Cloudflare(config)
        self.description = (
            f"Create or replace one DNS record in {config.zone_name}. A wrong "
            "record takes a site offline; asks Kaiwen to confirm the exact record."
        )
        self.parameters = (
            Parameter(
                name="name", description=f"The full name, inside {config.zone_name}"
            ),
            Parameter(name="type", description="Record type", enum=RECORD_TYPES),
            Parameter(name="content", description="What it points at, or the TXT text"),
            Parameter(
                name="proxied",
                description="Route through Cloudflare (A, AAAA and CNAME only)",
                required=False,
                type="boolean",
            ),
        )

    def resolve_target(self, arguments: Mapping[str, Any]) -> str:
        """For the confirmation: the record exactly as it would be written."""
        name = self._name(arguments)
        return f"{arguments.get('type')} {name} -> {arguments.get('content')}"

    def _name(self, arguments: Mapping[str, Any]) -> str:
        name = str(arguments.get("name") or "").strip().lower().rstrip(".")
        zone = self._config.zone_name
        if name != zone and not name.endswith("." + zone):
            raise ToolInputError(f"{name!r} is not inside {zone}")
        return name

    def run(self, arguments: Mapping[str, Any]) -> Result:
        name = self._name(arguments)
        kind = str(arguments.get("type") or "").upper()
        if kind not in RECORD_TYPES:
            raise ToolInputError(f"type must be one of {', '.join(RECORD_TYPES)}")
        content = str(arguments.get("content") or "").strip()
        if not content or len(content) > 2048:
            raise ToolInputError("content is empty or too long")
        record = {"name": name, "type": kind, "content": content, "ttl": 1}
        if kind != "TXT":
            record["proxied"] = bool(arguments.get("proxied"))
        try:
            existing = self._api.records(name, kind)
            if len(existing) > 1:
                return Result(
                    tool=self.name,
                    ok=False,
                    output=f"{name} has {len(existing)} {kind} records; "
                    "change that one by hand so the right one is replaced.",
                )
            if existing:
                was = existing[0].get("content")
                self._api.call("PUT", f"/dns_records/{existing[0]['id']}", record)
                done = f"Changed {kind} {name} from {was} to {content}."
            else:
                self._api.call("POST", "/dns_records", record)
                done = f"Created {kind} {name} -> {content}."
        except (urllib.error.URLError, OSError, ValueError, KeyError) as error:
            return _cloudflare_failure(self.name, error)
        return Result(tool=self.name, ok=True, output=done, data={"record": record})


def domain_tools(
    domains: tuple[str, ...], cloudflare: CloudflareConfig | None, opener=None
) -> tuple[Any, ...]:
    """The domain tools the configuration allows."""
    tools: tuple[Any, ...] = ()
    if domains:
        tools += (DomainStatus(domains),)
    if cloudflare is not None:
        api = _Cloudflare(cloudflare, opener=opener)
        tools += (DnsRecords(cloudflare, api), DnsSetRecord(cloudflare, api))
    return tools
