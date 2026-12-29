# THOR-SEC Architecture

## Hosts

| Role | URL | Notes |
| --- | --- | --- |
| Canonical | https://codethor0.github.io/thor-sec/ | GitHub Pages, built from `main`. All canonical links, the sitemap, the feed, and `security.txt` use this host. |
| Mirror | https://thor-sec.codethor0.workers.dev/ | Cloudflare Workers Static Assets. Serves `_headers` security headers and `X-Robots-Tag: noindex`. |

No custom domain is in use. GitHub Pages is never redirected to the mirror.

## Deployment

- GitHub Pages deploys automatically from `main`.
- The Cloudflare mirror deploys only through `scripts/cloudflare-staging-deploy.sh`, run manually from a clean, fast-forwarded checkout. The script writes a local checkpoint bundle, runs `scripts/site_audit.py`, exports tracked files with `git archive`, removes non-public files, refuses to deploy if anything outside the public allowlist remains, deploys, and then verifies public pages, private-path 404s, security headers, the absence of script tags, and that the intake endpoint rejects bad methods, origins, content types, and incomplete submissions.
- No Git-connected automatic build exists for the Cloudflare mirror.

### Commands that contact production

| Command | What it does |
| --- | --- |
| `scripts/cloudflare-staging-deploy.sh --deploy` | Replaces the live mirror and the live form endpoint |
| `scripts/cloudflare-staging-deploy.sh --verify-only` | Reads the live mirror and sends requests that the form endpoint must refuse |
| `scripts/intake-selftest.sh --live` | Sends two real requests, files one labeled private issue, and closes it |

Each one needs two separate acts: the flag, and the name of the target typed at a terminal. They stop before using the network if the flag is missing, if there is no terminal, or if `CI` or `GITHUB_ACTIONS` is set. The check is in `scripts/live-guard.sh`. It prevents accidents. It does not stop someone who means to go around it.

The deploy script does nothing without a flag, and `scripts/intake-selftest.sh` without one runs the local Worker tests. Every other command in this repository works offline.

## Security invariants

- Static-first. Pages are plain HTML and CSS.
- The build tools generate static pages without client-side scripts. `scripts/build_research.py` and `scripts/build_case_studies.py` run on the author's machine, their output is committed, and CI (`--check`) fails if committed pages drift from `scripts/research.json` or `scripts/case_studies.json`. The research builder remains the sole writer of `sitemap.xml`.
- Case-study claims are evidence-labeled as `formal-design`, `implemented-and-tested`, `prototype`, or `empirical`. Every generated case study must include explicit limitations and current status.
- Public invention disclosures are fail-closed: `inventions.html` is generated from `scripts/invention_publications.json`, which accepts only `publish-intentionally` records. `file-first`, `keep-private`, and `ownership-unresolved` decisions must never be stored in this public repository. See `INVENTION-GATE.md`.
- One light presentation for every visitor. `styles.css` is the only stylesheet. It defines every color once, in its first `:root` block, and does not react to the device color setting. The audit fails if the page background is not white, if a rule uses a color that is not defined there or not approved for that surface, if an approved text and background pair is too faint, or if a page declares another color scheme. It does not measure text over the cover photograph. Forced-colors modes keep the visitor's own colors.
- The homepage cover is the only dark surface. Its photograph and line drawing are decorative, and all of its text is HTML. SVG files must be static: the audit allows a fixed list of shapes and attributes, and no comments, scripts, events, styles, or references to other files.
- No client-side JavaScript: `script-src 'none'`, `connect-src 'none'`, and no `<script>` tags.
- THOR-SEC pages set no cookies and include no analytics, advertising trackers, or visitor counters. Hosting providers may process web request data under their own policies.
- No third-party runtime assets. The Inter typeface is self-hosted in `assets/fonts/` under the SIL Open Font License 1.1.
- The HTML content security policy blocks objects, frames, and browser workers. It sets `form-action 'none'` on every page except `work.html`, which allows the intake endpoint host and the canonical host for the redirect.
- GitHub Pages controls the main site's response headers. Only the Cloudflare mirror applies `_headers` to static assets, including `frame-ancestors 'none'` to prevent framing.
- The HTML referrer policy is `no-referrer` except on `work.html`, which declares `strict-origin`. The mirror also sends a default `Referrer-Policy: no-referrer` response header. Browsers send `Origin: null` with a form posted from a `no-referrer` page, and the intake Worker rejects that.
- Navigation and footer are repeated in every static page. The audit fails if any copy differs from `index.html`.
- Every HTML page in the repository must be covered by the audit, and the sitemap must list exactly the indexable pages.
- HSTS is not set by this repository.
- CI (`.github/workflows/site-check.yml`) runs the fail-closed static audit on every push to main and every pull request targeting main.
- `main` is protected by a repository ruleset: no deletion or force pushes, linear history only, and every commit must carry a GitHub-verified signature.

## Public and private boundary

Treat everything committed to this public repository as public. The mirror's static asset allowlist and `.assetsignore` exclude repository metadata, source code for the Worker, development scripts, and project documentation. The deployment script checks that selected excluded paths return 404 on the mirror. The Worker runs separately on Cloudflare.

## Request intake

The only server-side logic is `worker/intake.mjs`, which runs on the Cloudflare mirror for exactly one path, `POST /api/request` (`run_worker_first`). Every other path is served from static assets.

- First contact by email or form should use a high-level description or public link. Keep credentials, confidential data, unpublished inventions, and patent drafts out of the initial message.
- Input: the plain HTML form on `work.html`, `application/x-www-form-urlencoded` only, 24 KiB maximum, no file uploads.
- Request types: commissioned work, sponsorship or other funding, collaboration, and general questions. The type sets the prefix of the private issue title so requests can be sorted. A submission without a type is treated as commissioned work, which keeps older cached copies of the form working.
- Required fields: request type, name, email, message, and the confirmation box. Authorization status is required by the Worker only for commissioned work.
- Checks, in order: method, `Origin` (the canonical host or the mirror host only), content type, declared size, native rate limit (5 requests per 60 seconds, shared by all visitors), actual size while reading, hidden honeypot field (a filled one is refused with an explanation, because a form filler can fill it for a real person), then strict server-side validation of every field against fixed lengths and allowed values.
- Output: an accepted request becomes an issue in the private repository `codethor0/thor-sec-intake`, and the browser is sent a 303 redirect to `request-received.html` on the canonical host. Each field is fenced. The validated reply address is kept exactly as typed so it can be copied. The title and every other field have `@` mentions and `#` references neutralized.
- Credential: a fine-grained GitHub token limited to issues on that one repository, stored only as the Cloudflare secret `INTAKE_GITHUB_TOKEN`. It is never committed. If it is missing, the endpoint fails closed with a generic 503.
- The Worker does not attach the visitor's IP address, User-Agent, location, cookies, or raw request headers to the private issue. Worker observability and logging are disabled.
- Delivery: the Worker waits up to 10 seconds for GitHub. Only a `201 Created` response confirms that GitHub stored the request. Email notifications are separate and are not verified by the Worker. Anything else, including a timeout, returns a generic 503 and never the confirmation page. After a timeout or a server error the request may still have been recorded. The message says so. There is no idempotency key, so a retry or a double click can create a duplicate, which is closed by hand.
- Errors return generic plain-text messages that point to the email fallback. The email link on the commission page always remains available.
- Trade-off: the rate limit has one shared key, so a burst of abusive traffic can temporarily delay legitimate submissions; email remains the fallback. Cloudflare counts each of its locations separately and the counts are approximate, so this is a brake on bursts and not a strict worldwide limit.
- Tests: `node --test worker/intake.test.mjs` runs in CI and sends nothing. `scripts/intake-selftest.sh --live` is a manual check of the deployed form (see "Commands that contact production").

## Public previews and contact

Each page uses the canonical host for the Open Graph and Twitter image. Use a new file name containing the first 12 characters of the PNG SHA-256 when the card changes, add it to `PUBLISHED_CARDS` in `scripts/site_audit.py`, and keep it under 600 KB, the limit WhatsApp documents for link previews. Refresh the legacy social card as well for clients with older HTML. Keep previously published file names available. The static audit compares card bytes, image dimensions, links and the version parameters on styles and icons. After edits, refresh references in HTML and both page generators. Include new assets in the mirror verification list. No runtime cache clearing or splash script is needed. Existing shared posts may keep their original preview.

Every footer links to the public contact section. The audit checks email destinations and the visible address in the main contact and fallback paths. It cannot establish delivery.

## Humanitarian page

`humanitarian.html` separates published work from proposals. Published work links to a public essay. A proposal is labeled "Proposal, not started" until there is a written agreement and public evidence of progress. The page carries no payment link, no link that asks for a donation, and one link to the support page beside the funding limits. `HUMANITARIAN_TEXT` in `scripts/site_audit.py` lists the statements about charity status, unrestricted support, and project status that this page and the home, sponsorship, and support pages must keep. The audit cannot judge other wording, so read new claims against the public record. Before linking an essay, check its facts and correct it first if needed. Do not add partners, results, images of people, or locations without permission and a public source.

## Payment boundary

THOR-SEC has no payment form. Providers collect payment details on their own sites. Commissioned and sponsored research is paid through an external Stripe invoice or payment link, or GitHub Sponsors, only after written terms are agreed. The support links are separate from both.

The source audit compares recognized payment URLs in the files it scans against `SUPPORT_LINKS` in `scripts/site_audit.py`. It checks the required options, link labels, approved dollar amounts, the wording specified by `SUPPORT_CARDS` on `support.html`, and the contents of `.github/FUNDING.yml`.

The audit checks outside hosts against `EXTERNAL_SITES`. It compares sentences matched by its schedule and billing rules with `BILLING_TEXT` in page order. Review changes to these lists against the provider's actual terms.

The audit reads only this repository. It cannot verify a change inside the Stripe or GitHub account, such as a new price or account name. Its other limits include:

- a payment page on an approved site, other than Stripe and GitHub Sponsors
- a misleading sentence that uses none of the listed schedule or billing words
- a misleading sentence in a document such as the README, or inside an image
- contact information in prose that has no email link

Check the amounts on `support.html` against checkout by hand, and read any change to payment text.

## Third parties

| Service | Used for | What it receives |
| --- | --- | --- |
| GitHub Pages | Canonical hosting | Ordinary web request data from every visitor |
| Cloudflare Workers | Mirror hosting and the form endpoint | Ordinary web request data from mirror visitors, and form submissions in transit |
| GitHub (private repository) | Storing accepted requests | The fields the sender filled in |
| Stripe | One-time and monthly support, invoices | Payment details entered on Stripe's own pages |
| GitHub Sponsors | Sponsorships | Payment details entered on GitHub |
| Email provider | Direct contact and the form fallback | Messages the sender chooses to email |
| Zenodo | Archived papers and DOIs | Requests from visitors who follow a paper link |

THOR-SEC does not control the logging or retention of these services.

## Data minimization

Initial contact must not include secrets, credentials, customer data, exploit code, or confidential logs. Sensitive material is exchanged only after a channel is agreed for an accepted engagement.

## Configuration

| Name | Kind | Where it is set |
| --- | --- | --- |
| `INTAKE_GITHUB_TOKEN` | Secret | Cloudflare Worker secret. Never committed. |
| `INTAKE_LIMITER` | Rate limit binding | `wrangler.jsonc` |
| `ASSETS` | Static assets binding | `wrangler.jsonc` |
| `CI`, `GITHUB_ACTIONS` | Stop production commands when set | Set by automated checks |
| `THOR_SEC_REPO` | Optional local path | Environment of the deploy script |

## Changing the form

`work.html` is published by GitHub Pages as soon as a change reaches `main`. The Worker changes only when the mirror is deployed by hand, so for a while the new form talks to the old Worker. Form changes must work with both:

1. Every value a new form sends by default must already be valid for the deployed Worker.
2. Every field the new Worker adds must have a safe default for the old form.
3. If the form adds a value that the deployed Worker does not record, update the Worker first. Merge the Worker change alone, run `scripts/cloudflare-staging-deploy.sh --deploy`, then merge the form. In the other order requests are still delivered, but the new value is lost.

| Form | Worker | Result |
| --- | --- | --- |
| Without request types | Without request types | Delivered as a research request |
| Without request types | With request types | Delivered as a research request |
| With request types | With request types | Delivered with the chosen type |
| With request types | Without request types | Delivered, but every request is filed as a research request and the chosen type is lost |

## Rollback

Each change is a single commit on `main` that can be reverted with a normal `git revert`. History is never rewritten. Local checkpoint bundles are kept outside the repository. GitHub Pages remains available as the canonical site if the mirror is taken down.

Reverting on `main` restores GitHub Pages. It does not change the Worker, so run the deploy script again to roll the mirror back. Roll back the form before the Worker, for the reason given under "Changing the form". If only the form is failing, the email link on the commission page keeps working without either deployment.
