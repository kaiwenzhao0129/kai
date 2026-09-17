# HTTPS, and the microphone that depends on it

Voice is built, tested and unusable in a browser. Not because of Module 27 —
because browsers refuse `getUserMedia` outside a **secure context**, and Kai is
served over plain HTTP.

    http://100.68.170.10:8765/console   →  microphone refused, no prompt, no error

This is the last `partial` a single decision would close, and since 2026-09-15 it
is also the input pipe for personality growth: talking is how conversations
happen, conversations are the only source of evidence, and evidence is the only
road to a trait being promoted (`specs/phase-5.md` step 4).

## What is true on this host today

| | |
|---|---|
| backend | `100.68.170.10:8765`, plain HTTP, token auth |
| Tailscale HTTPS | **off** — `CertDomains: None` in `tailscale status --json` |
| `tailscale cert` | refused: *"Access denied: cert access denied"* — needs root or an operator |
| port 443 on the tailnet IP | **already taken** by the media stack's Caddy |
| that Caddy | real Let's Encrypt certs via Cloudflare DNS-01, four vhosts on `kaiwenlab.com` |
| `kai.kaiwenlab.com` | does not resolve; there is no wildcard record |

Both routes below were prepared rather than taken: each changes networking or
another project's production config, which `CLAUDE.md` says to stop and ask
about.

## Route A — Tailscale HTTPS (recommended)

No public DNS record, no second domain, and the name is already right:
`kaiwen-venus-series.tail046a98.ts.net`. Three steps, two of which are yours.

**1. Enable HTTPS for the tailnet.** Admin console → DNS → *HTTPS
Certificates*. This is why `CertDomains` is `None`; nothing on this machine can
turn it on.

**2. Let this user hold a certificate**, once:

```bash
sudo tailscale set --operator=$USER
```

**3. Serve Kai over TLS.** The obvious command collides with Caddy, which
already owns 443 on the tailnet address — so pick another port:

```bash
tailscale serve --bg --https=8443 http://100.68.170.10:8765
```

Then the console is `https://kaiwen-venus-series.tail046a98.ts.net:8443/console`,
the certificate is valid, and the microphone works on any device on the tailnet.

## Route B — a Caddy vhost on kaiwenlab.com

Matches the pattern already running here: a public name resolving to the tailnet
address, reachable only over Tailscale, with a genuinely valid certificate
because the challenge is DNS-01 rather than HTTP-01.

It needs two changes this repository does not own:

1. **A DNS record** — `kai.kaiwenlab.com` → `100.68.170.10`, created in
   Cloudflare. The existing token is scoped `Zone:DNS:Edit` on that zone, so it
   can do this. Note what it means: the *name* becomes public, the *address* it
   points at is private, and nothing is reachable that was not already.
2. **A vhost** in the media stack's Caddyfile, which belongs to
   `~/kaiwenlab-media` rather than to Kai:

```caddyfile
{$KAI_HOST} {
	import cf_tls
	encode zstd gzip
	reverse_proxy 100.68.170.10:8765 {
		header_up X-Real-IP {remote_host}
		# Streamed answers are long-lived; do not cut them mid-sentence.
		transport http {
			read_timeout 10m
			write_timeout 10m
		}
	}
}
```

with `KAI_HOST=kai.kaiwenlab.com` in that stack's `.env`, then
`docker exec caddy caddy reload --config /etc/caddy/Caddyfile`.

Verified in advance: the Caddy container can already reach the backend —
`GET /health` from inside it returns `{"status":"ok"}` — so only the two changes
above stand between here and a working proxy.

## What does not work, and why it is worth knowing

**`http://localhost` is a secure context** — browsers make that one exception,
so voice would work in a browser running on Venus itself. It does not help
today, because the backend binds the tailnet address only and *widening* the
bind is the wrong direction: `.env` explains that the socket is deliberately not
on the LAN interface, so ufw is the second line of defence rather than the only
one.

**A self-signed certificate** would technically produce a secure context after
someone clicks through the warning. It also trains the one person using this
system to click through certificate warnings, which is a poor trade for a
feature that has two clean routes.

## Afterwards

Voice is the point, so check the thing itself rather than the padlock:

```bash
./deploy/daily-life.py snapshot ~/before-voice.json
# talk to Kai through the console for a day
./deploy/daily-life.py diff ~/before-voice.json ~/after-voice.json
```

`conversations` going up is the number that matters. That is the pipe that was
blocked.
