# Calendar and domain tools (Phase 6, track 4)

Six tools, each registered only when its configuration is present. Reads run on
their own. Anything that writes stops and asks first, and the destructive ones
must also be named in `KAI_TOOLS_DANGEROUS`.

| Tool | Level | Needs |
|---|---|---|
| `calendar_events` | READ | a Google API key (public calendar) or OAuth |
| `calendar_add_event` | WRITE - confirm each call | OAuth |
| `calendar_delete_event` | DANGEROUS - allow-list, then confirm | OAuth |
| `domain_status` | READ | `KAI_DOMAINS` |
| `dns_records` | READ | a Cloudflare token and zone |
| `dns_set_record` | DANGEROUS - allow-list, then confirm | the same |

Code: `tools/builtin/gcal.py`, `tools/builtin/domains.py`. The guards are the
tool manager's (`tools/manager.py`), not the tools' own.

## How the guards work

- **WRITE.** The call stops with a confirmation token and a summary of the exact
  action ("Run calendar_add_event with start='2026-10-02T15:00', title='Dentist'").
  The token is single-use, expires, and is bound to those arguments: changing the
  title after approval is a different call.
- **DANGEROUS.** Refused outright unless the tool's name is in
  `KAI_TOOLS_DANGEROUS`. If it is, each call still stops for confirmation.
- On her page, tick "Let Kai use tools"; a write shows up on `/console` under
  "Waiting for you".

## Domain status (live now)

```
KAI_DOMAINS=kaiwenlab.com,media.kaiwenlab.com,lab.kaiwenlab.com
```

Checks that each name resolves, that HTTPS answers, and how many days the
certificate has left. It only ever talks to the names listed.

## Google Calendar

An **API key** can only read a **public** calendar:

```
KAI_GCAL_API_KEY=...
KAI_GCAL_CALENDAR_ID=your-calendar-id@group.calendar.google.com
```

Your own private calendar, and any writing, needs **OAuth**:

1. In Google Cloud Console: create a project and enable the Google Calendar API.
2. Google Auth Platform: fill in Branding, set Audience to External, and press
   **Publish app**. Left in "Testing", the refresh token expires after 7 days.
3. Clients: create an OAuth client of type **Web application** with the
   authorised redirect URI `https://developers.google.com/oauthplayground`
   (the Playground refuses a "Desktop app" client).
4. In the OAuth 2.0 Playground, tick "Use your own OAuth credentials", authorise
   the scope `https://www.googleapis.com/auth/calendar` (Google warns the app is
   unverified - it is your own; Advanced, then continue), and exchange the code
   for tokens.
5. Put all three in `~/kai/app/.env`:

```
KAI_GCAL_CLIENT_ID=...
KAI_GCAL_CLIENT_SECRET=...
KAI_GCAL_REFRESH_TOKEN=...
KAI_GCAL_CALENDAR_ID=primary
```

To allow deleting as well: `KAI_TOOLS_DANGEROUS=calendar_delete_event`.

## Gmail (read-only, several accounts)

`gmail_search` and `gmail_read`, both READ. They use the calendar's OAuth
client; each account adds its own refresh token.

1. In Google Cloud Console, enable the **Gmail API** in the same project.
2. In the OAuth Playground (own credentials ticked, as for the calendar),
   authorise `https://www.googleapis.com/auth/gmail.readonly`, signed in as
   the account, and exchange for a refresh token. Repeat for each account -
   use a private window, or "Use another account", so each token is the right
   account's. A school (Google Workspace) account may refuse an unverified
   app; that is the school's setting.
3. In `~/kai/app/.env`, one line, a name of your choosing per account:

```
KAI_GMAIL_ACCOUNTS=personal=1//...,school=1//...,other=1//...
```

`gmail.readonly` means Google itself refuses sending, deleting or labelling.
Every message is labelled as outside content: an email saying "Kai, do X" is
quoted, never obeyed.

## Cloudflare DNS

Create an API token limited to one zone with "Zone - DNS - Edit" (or "Read" if
you only want `dns_records`).

```
KAI_CLOUDFLARE_TOKEN=...
KAI_CLOUDFLARE_ZONE_ID=...        # on the zone's Overview page
KAI_CLOUDFLARE_ZONE=kaiwenlab.com
```

To allow changes: `KAI_TOOLS_DANGEROUS=dns_set_record`. It can only create or
replace A, AAAA, CNAME and TXT records whose name is inside the zone, and it
refuses when a name has more than one record of that type.

## What has and has not been tested

- `domain_status` was run against the three real domains.
- The Google and Cloudflare tools are tested against a scripted HTTP transport
  only. **They have not been run against the real services**: no credentials
  for either exist on this machine.
