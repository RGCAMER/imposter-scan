# imposter-scan

Find lookalike accounts for a brand handle on public profile pages.

![imposter-scan checking the handle teamtox across five platforms](docs/demo.png)

You give it a brand name. It generates the handles an impersonator would
actually pick (rn/m swaps, doubled letters, `official` prefixes, separators,
dropped characters), asks each platform's public profile page whether that
handle already exists, and tells you which ones are taken. Every answer is
`taken`, `free` or `unknown`, and an ambiguous page is never reported as
`taken`.

## The problem

Brand impersonation starts cheap: someone registers `brand-official` on
Instagram, `brandsupport` on Telegram, `brandd` on TikTok, and starts talking to
your customers. Checking a list of lookalikes by hand is 20 minutes of typing
URLs, and doing it after a complaint is too late.

imposter-scan does that pass in one command, prints what exists, and can hand
you a JSON or CSV report to keep.

## Install

Requires Python 3.9 or newer. No third-party dependencies: the whole tool is
standard library.

```bash
git clone https://github.com/RGCAMER/imposter-scan.git
cd imposter-scan
python3 -m pip install .
imposter-scan --version
```

Run it without installing:

```bash
python3 -m imposter_scan teamtox
```

Or keep it in an isolated environment:

```bash
pipx install .
```

## Quick start

```bash
imposter-scan teamtox
```

Real output, five definitive platforms, five generated handles plus the brand
handle itself:

```
$ imposter-scan teamtox --include-original --platforms github,telegram,x,youtube,tiktok --max-variants 5
PLATFORM      HANDLE                STATUS  HTTP  REASON
------------  --------------------  ------  ----  ------------------------------------------------------------
github        official-teamtox      FREE    404   GitHub returned 404 for this profile
github        officialteamtox       FREE    404   GitHub returned 404 for this profile
github        teamt0x               FREE    404   GitHub returned 404 for this profile
github        teamtox               TAKEN   200   profile page rendered (HTTP 200)
github        tearntox              FREE    404   GitHub returned 404 for this profile
telegram      official_teamtox      FREE    200   Telegram served a contact prompt with no page for @official…
telegram      officialteamtox       FREE    200   Telegram served a contact prompt with no page for @official…
telegram      teamt0x               FREE    200   Telegram served a contact prompt with no page for @teamt0x
telegram      teamtox               TAKEN   200   public Telegram page for @teamtox exists
telegram      tearntox              FREE    200   Telegram served a contact prompt with no page for @tearntox
x             officialteamtox       FREE    404   X returned 404 for this handle
x             teamt0x               FREE    404   X returned 404 for this handle
x             teamtox               TAKEN   200   profile page rendered with @teamtox in the title
x             tearntox              FREE    404   X returned 404 for this handle
youtube       official-teamtox      FREE    404   YouTube returned 404 for this handle
youtube       official_teamtox      FREE    404   YouTube returned 404 for this handle
youtube       officialteamtox       FREE    404   YouTube returned 404 for this handle
youtube       teamt0x               FREE    404   YouTube returned 404 for this handle
youtube       teamtox               TAKEN   200   channel page rendered (HTTP 200)
youtube       tearntox              FREE    404   YouTube returned 404 for this handle
tiktok        official_teamtox      FREE    200   TikTok served its 'couldn't find this account' page
tiktok        officialteamtox       FREE    200   TikTok served its 'couldn't find this account' page
tiktok        teamt0x               FREE    200   TikTok served its 'couldn't find this account' page
tiktok        teamtox               TAKEN   200   TikTok served the profile payload for @teamtox
tiktok        tearntox              FREE    200   TikTok served its 'couldn't find this account' page

brand 'teamtox': 5 taken, 20 free, 0 unknown, 5 skipped (invalid handle), 25 checks
```

The exit code is `2` there because something was taken, which makes the tool
usable in a cron job or a CI step.

Useful flags:

```bash
imposter-scan mybrand --platforms github,x,telegram   # fewer platforms
imposter-scan mybrand --max-variants 100              # a wider net
imposter-scan mybrand --rules confusable,affix        # only the loudest variants
imposter-scan mybrand --show all                      # include unknown and skipped
imposter-scan mybrand --include-original              # check the brand handle too
imposter-scan mybrand --print-variants                # list handles, send no requests
imposter-scan --list-platforms                        # what is configured
```

## What the three verdicts mean

| Verdict | Meaning | When it is produced |
| --- | --- | --- |
| `taken` | The platform served a public profile for that handle. | A page-level marker for that exact handle was present (profile title, profile payload, channel data). |
| `free` | The platform says the handle does not exist. | A 404, or the platform's own "not found" page. |
| `unknown` | The tool could not tell. | Login wall, rate limit, unexpected redirect, unreadable body, network error, no rule matched. |

`unknown` is a real answer, not a failure. Guessing "taken" from a login wall
would fill a report with fake impostors, so anything ambiguous stays `unknown`
with the reason printed next to it.

## Which platforms give a real answer

| Platform | Reliability | What the checker keys on |
| --- | --- | --- |
| GitHub | definitive | HTTP 200 with a profile page vs HTTP 404 |
| YouTube | definitive | HTTP 200 with channel data vs HTTP 404 |
| TikTok | definitive | `"uniqueId":"<handle>"` in the profile payload vs the "couldn't find this account" page |
| X (Twitter) | definitive | HTTP 200 with `(@handle)` in the page title vs HTTP 404 |
| Telegram | definitive | a public page with `tgme_page_title` vs a bare contact prompt |
| Instagram | limited | almost always answers a logged-out client with HTTP 429 or a login redirect, so verdicts are usually `unknown` |
| Facebook | limited | redirects a logged-out client to the login wall, so verdicts are usually `unknown` |

What a limited platform looks like in practice:

```
$ imposter-scan teamtox --platforms instagram,facebook --max-variants 2 --show all
PLATFORM      HANDLE                STATUS  HTTP  REASON
------------  --------------------  ------  ----  ---------------------------------------------
instagram     teamt0x               UNKNOWN  429   Instagram rate-limited the request (HTTP 429)
instagram     tearntox              UNKNOWN  429   Instagram rate-limited the request (HTTP 429)
facebook      teamt0x               UNKNOWN  200   redirected to Facebook's login wall
facebook      tearntox              UNKNOWN  200   redirected to Facebook's login wall
```

That is the honest result from a logged-out client. If you need Instagram or
Facebook coverage, add a platform block that talks to a source that does answer
you, or check those handles by hand. `--platforms` exists so you can skip the
ones that cannot answer.

## The variants it generates

| Family | What it does | Example from `teamtox` |
| --- | --- | --- |
| `confusable` | swaps characters that look alike: `rn`↔`m`, `l`↔`1`, `l`↔`I`, `o`↔`0` | `tearntox`, `teamt0x` |
| `affix` | adds `official`, `the`, `real`, `support`, `help`, `eg`, `1`, `2026`, with no joiner or `-`, `_`, `.` | `officialteamtox`, `teamtox-support`, `the.teamtox` |
| `doubled` | repeats one character, or collapses an existing repeat | `tteamtox`, `teamtoxx` |
| `separator` | inserts `-`, `_` or `.` between two characters | `team-tox`, `team_tox`, `team.tox` |
| `deletion` | drops one character | `eamtox`, `temtox`, `teamox` |

```
$ imposter-scan teamtox --print-variants --max-variants 10
tearntox                     confusable m->rn
teamt0x                      confusable o->0
officialteamtox              prefix official
official-teamtox             prefix official-
official_teamtox             prefix official_
official.teamtox             prefix official.
theteamtox                   prefix the
the-teamtox                  prefix the-
the_teamtox                  prefix the_
the.teamtox                  prefix the.

10 handles for 'teamtox'
```

Every variant carries the rule that produced it, and every result row carries
that rule back, so a report can explain why a handle was checked.

Handles a platform could never own are skipped without a request: GitHub rejects
underscores, X caps handles at 15 characters, and so on. They are counted as
`skipped` and shown with `--show all`.

## Output formats

JSON (`--json report.json`, or `--json -` for stdout):

```json
{
  "tool": "imposter-scan",
  "brand": "teamtox",
  "generated_at": "2026-12-08T08:48:04+02:00",
  "config": "/downloads/imposter-scan/imposter_scan/data/platforms.json",
  "platforms": ["github"],
  "summary": {"taken": 0, "free": 2, "unknown": 0, "skipped": 0, "checked": 2},
  "variants_checked": ["tearntox", "teamt0x"],
  "results": [
    {
      "platform": "github",
      "handle": "teamt0x",
      "status": "free",
      "reason": "GitHub returned 404 for this profile",
      "url": "https://github.com/teamt0x",
      "http_status": 404,
      "variant_rule": "confusable o->0"
    }
  ],
  "skipped": []
}
```

CSV (`--csv report.csv`, or `--csv -` for stdout):

```
platform,handle,status,reason,url,http_status,variant_rule
github,tearntox,free,GitHub returned 404 for this profile,https://github.com/tearntox,404,confusable m->rn
```

`--show` controls the table only, never the reports: `known` (default) prints
taken and free rows, `taken` prints only hits, `all` prints every row including
unknown and skipped.

## Adding a platform

Platforms live in `imposter_scan/data/platforms.json`. Copy a block, change the
URL and the rules, and point `--config` at your file. No code change needed.

```json
{
  "name": "example",
  "label": "Example",
  "reliability": "definitive",
  "url": "https://example.com/{handle}",
  "handle_pattern": "^[a-z0-9]{3,20}$",
  "max_length": 20,
  "rules": [
    {"name": "not-found", "when": {"status": [404]}, "status": "free", "reason": "404 from the site"},
    {"name": "rate-limited", "when": {"status": [429]}, "status": "unknown", "reason": "rate limited"},
    {"name": "profile", "when": {"status": [200], "body_contains": ["\"profile\":\""]}, "status": "taken", "reason": "profile payload present"}
  ],
  "fallback": {"reason": "no rule matched (HTTP {status})"}
}
```

Rules are evaluated top to bottom and the first match wins. A rule's `when`
block supports these keys:

| Key | Matches when |
| --- | --- |
| `status` | the HTTP status is in the list |
| `body_contains` | every listed string is in the body |
| `body_contains_any` | at least one listed string is in the body |
| `body_lacks` | none of the listed strings are in the body |
| `title_contains` | one of the strings is in the page `<title>` |
| `url_contains` | one of the strings is in the final URL after redirects |
| `body_regex` | the regular expression matches the body |

`{handle}`, `{status}` and `{url}` are substituted in every string, so
`"\"uniqueId\":\"{handle}\""` checks the page for the exact handle you asked
about. A config is validated before the first request: unknown condition keys,
an invalid status, a missing `{handle}` in the URL or a duplicate platform name
stop the run instead of producing silent nonsense.

## Politeness

The tool talks to public profile pages, one GET per handle per platform, with no
login and no JavaScript:

- a minimum gap between request starts (`--delay`, default 1 second) shared
  across all workers;
- bounded parallelism (`--workers`, default 4);
- per-request timeout (`--timeout`, default 10 seconds);
- limited retries with exponential backoff on 429, 5xx and network errors
  (`--retries`, default 2), honouring `Retry-After`;
- an explicit User-Agent that names the tool and links back to this repo;
- response bodies capped at 1.5 MB and never executed.

A full default run is 40 handles across 7 platforms, about 280 requests spread
over roughly two minutes. Raise `--delay` and lower `--workers` if you run it
often or in parallel with other tooling.

## Limits

- **Public pages only.** Anything behind a login, a captcha or a region wall is
  `unknown`. Instagram and Facebook are in the config but usually answer
  `unknown` for that reason.
- **Variants are heuristics.** They catch the lazy and the common impersonation
  patterns. Someone using an unrelated name, or a name in another script, is not
  found by this pass.
- **Handles, not display names.** A page named "Brand Official" with the handle
  `x8k2jq` will not be found. Scanning display names and bios needs a search API,
  not profile URLs, and is a different tool.
- **No takedown.** The tool reports. Reporting an account to a platform is a
  manual step, and each platform has its own form.
- **Rate limits are real.** From a datacenter IP, Instagram answered HTTP 429 on
  the first request of a run. The tool reports that as `unknown` and moves on
  rather than retrying until it gets blocked.
- **Platforms change their pages.** Rules live in a JSON file for exactly that
  reason. If a platform starts answering `unknown` for handles you know exist,
  open the page, look at what changed, and fix the rule.
- **Legal note.** imposter-scan requests publicly reachable profile pages, the
  same URLs a browser would open, at a human pace. It does not log in, scrape
  private data or bypass access controls. Check the terms of the platforms you
  point it at, and use it on brands you own or are authorized to protect.

## Exit codes

| Code | Meaning |
| --- | --- |
| `0` | the scan finished and nothing was taken |
| `2` | the scan finished and at least one handle was taken |
| `1` | the scan could not run (bad config, bad arguments, no variants) |

## Tests

```bash
python3 -m unittest discover -s tests -t .
```

91 tests, no network: variant generation, the classification rules, config
validation, the scan flow and the CLI all run against a fake fetcher, so the
suite passes offline and cannot hammer a real platform.

## License

MIT. See [LICENSE](LICENSE).
