# Personal daily digest — free public sources

Daily WhatsApp briefing at 9 AM America/New_York. No paid AI or sports-data
API is used. GitHub Actions runs within the account's included quota;
scheduled jobs can be delayed. WhatsApp's own account/API terms still apply.

## Contents

1. Your event reminders within seven days, including ongoing events.
2. Yesterday's results and today's sports: configured NBA teams, Shelton/Sinner,
   Grand Slam singles quarterfinals onward, Barcelona, Manchester City, Cameroon
   and UEFA Champions League.
3. US/Cameroon/world political headlines from public RSS feeds.
4. AI/SWE/hardware/open-source headlines from OpenAI, Hugging Face, GitHub,
   NVIDIA and Microsoft Developer.

Outlook is excluded. Dates use October–December 2026 and January 2027.
TechXchange uses your supplied October 24–29 range. These are user-supplied
reminders, not verified institutional deadlines. No other account actions
are available; only your requested WhatsApp delivery is implemented.

## Coverage

Sports use ESPN's public, undocumented scoreboard endpoints. These can change
or omit events. Cameroon women/youth and some friendlies may be absent;
tennis TBD players cannot be matched to favorites. The digest notes coverage
limits and failures. No matches listed means absent from the source, not
proof there is no match. All Champions League entries from its dedicated
feed are included; duplicate games are removed and times converted to ET.

News is linked headlines from the last 48 hours, selected using recency and
keywords. This is a headline briefing, not AI analysis, independent fact
checking, or an exhaustive ranking of importance. Cameroon headlines retain
the publisher's French. Failed sources are marked unavailable.

## Local checks

Python 3.12 recommended:

```powershell
python -m pip install -r requirements.txt
python -m unittest discover -v
python digest.py --offline
python digest.py
```

Offline mode makes no network requests. Normal mode fetches public sources
and writes ignored digest.txt. No send occurs unless DELIVER=true and
WHATSAPP_DELIVERY_VERIFIED=true.

## WhatsApp setup

The API protocol follows your supplied prior conversation. The official manual
link could not be retrieved during preparation. Confirm host/authentication/
payload against that manual before using your token. No secrets are committed.

Send the agent hello, then locally run:

```powershell
python whatsapp.py setup
python whatsapp.py discover
python whatsapp.py send
```

Setup uses hidden token input; discovery saves your recipient in ignored .env
without printing message contents. Never commit .env or paste tokens into chat.
Confirm the test appears in your WhatsApp chat; HTTP acceptance is not a receipt.

## GitHub setup

Settings → Secrets and variables → Actions:

| Kind | Name | Initial value |
| --- | --- | --- |
| Secret | WHATSAPP_API_TOKEN | Agent token |
| Secret | WHATSAPP_USER_ID | Identifier from inbound hello |
| Variable | DIGEST_ENABLED | false |
| Variable | WHATSAPP_DELIVERY_VERIFIED | false |

Run Actions → Personal daily digest → Run workflow with deliver=false first.
A private preview artifact contains digest.txt, retained for one day, without
credentials. After test delivery, set WHATSAPP_DELIVERY_VERIFIED=true and run
with deliver=true. Finally set DIGEST_ENABLED=true to enable the daily schedule.

Long messages are split with intact Unicode and URLs. Unknown sends are not
retried automatically. A date/status/count-only cached ledger guards ordinary
same-day reruns; cache eviction or runner failure can defeat that guard. Check
WhatsApp before retrying a failed or partial delivery.

## Files

- preferences.json: teams, dates, timezone and reminder horizon
- sources.py: sports/RSS collection
- digest.py: reminder formatting and opt-in delivery
- whatsapp.py: private token setup, recipient discovery and test
- test_digest.py: date/filter/delivery checks
- .github/workflows/digest.yml: disabled-by-default schedule

## External scheduling fallback (prepared; not activated)

GitHub's native schedule has missed morning triggers despite successful manual
workflow delivery. Until a real scheduled delivery is verified, this setup is
not considered operational for morning delivery.

A free cron-job.org job can trigger the existing workflow using GitHub's
workflow-dispatch API. Account setup and a new credential are required; no
credential is included here and no external job has been activated.

| Setting | Value |
| --- | --- |
| Schedule | Every day at 09:00 |
| Timezone | America/New_York |
| Method | POST |
| URL | https://api.github.com/repos/junior-ta/daily-digest/actions/workflows/digest.yml/dispatches |
| Accept header | application/vnd.github+json |
| Content-Type header | application/json |
| X-GitHub-Api-Version header | 2026-03-10 |
| Authorization header | Bearer followed by the private GitHub token |
| Body | `{"ref":"main","inputs":{"deliver":true}}` |

Create a fine-grained GitHub token restricted to junior-ta/daily-digest with
Actions read/write and the automatically required Metadata read permission.
Store it directly in the scheduler's private Authorization header. Do not paste
it into chat or commit it. No WhatsApp token needs to leave GitHub.

Verification must use an actual future scheduler execution, its HTTP response,
the corresponding new GitHub run, and WhatsApp acceptance. An API test button
or manual GitHub run alone does not verify the clock. GitHub may still delay
runner assignment; dispatch avoids dependence on its native cron trigger.

Official references: https://cron-job.org/en/faq/ and
https://docs.github.com/en/rest/actions/workflows#create-a-workflow-dispatch-event
