# THOR-SEC

[![Site Check](https://github.com/codethor0/thor-sec/actions/workflows/site-check.yml/badge.svg?branch=main)](https://github.com/codethor0/thor-sec/actions/workflows/site-check.yml)

Independent security research lab and public website for Thor Thor.

**Mission:** THOR-SEC finds hard security and infrastructure problems, develops original solutions, and publishes the evidence and its limits.

**Live site:** https://codethor0.github.io/thor-sec/

## Research Identity

- **Researcher:** Thor Thor
- **ORCID:** https://orcid.org/0009-0001-6573-385X
- **Latest archival publication:** Ghost Portal Cartographer: Evidence-Tiered Mapping of Indirect Sensitive-Data Egress, version 1.0.0 (November 15, 2026)
- **DOI:** https://doi.org/10.5281/zenodo.24267416
- **Source and reproducibility artifacts:** https://github.com/codethor0/ghost-portal-cartographer
- **Research archive:** https://codethor0.github.io/thor-sec/research.html

## Selected Research Projects

- **Ghost Portal Cartographer:** https://github.com/codethor0/ghost-portal-cartographer
- **RIFT:** https://github.com/codethor0/rift
- **ECHO TRACE:** https://github.com/codethor0/echo-trace-a3056-firmware-study
- **Agent Security Control Plane (ASCP):** https://github.com/codethor0/agent-security-control-plane
- **llm-agent-control-plane:** https://github.com/codethor0/llm-agent-control-plane
- **Model Identity Verifier:** https://github.com/codethor0/model-identity-verifier
- **Impact Forecast Algorithm (IFA):** https://github.com/codethor0/impact-forecast
- **Security Stack Engineering (SSE):** https://github.com/codethor0/security-stack-engineering

## Site Architecture

THOR-SEC uses a static-first publication model:

- No client-side JavaScript
- One plain HTML request form on the commission page (no JavaScript, no uploads), posted to a single validating endpoint
- No cookies or analytics
- Self-hosted Inter typeface (SIL OFL 1.1); no third-party fonts or runtime assets
- Same-origin CSS and images
- Restrictive meta Content Security Policy
- `no-referrer` browser policy, except on the commission page, which sends its bare origin so the endpoint can check where a form came from
- Payment links limited to approved Stripe and GitHub Sponsors addresses, and all other links to a short list of approved sites, enforced by the audit
- Public `security.txt` and vulnerability disclosure policy
- CI security audit on every push to main and every pull request targeting main
- One light presentation on every page, whatever the device color setting; no stored preference

Hosting:

- **Canonical:** GitHub Pages at https://codethor0.github.io/thor-sec/. Canonical URLs, the sitemap, the feed, and `security.txt` all point here.
- **Mirror:** Cloudflare Workers Static Assets at https://thor-sec.codethor0.workers.dev/, deployed only through `scripts/cloudflare-staging-deploy.sh`. The mirror applies the response headers in `_headers`, serves only public assets (see `.assetsignore`), and sends `X-Robots-Tag: noindex` so it does not compete with the canonical site.

See [ARCHITECTURE.md](ARCHITECTURE.md) for the full design and security invariants.

## Request intake

The form on the commission page posts to one endpoint, which files each accepted request as an issue in a private repository. The sender sees the confirmation page only after the request is stored.

The form has no idempotency key, so the endpoint cannot tell a repeated submission from a new one. Pressing the button twice, reloading and resending, or trying again after a timeout can each create another private record. Duplicates are closed by hand. After a timeout or a server error the request may already be stored, and the message to the sender says so.

The email link on the same page works without the form.

Public indexes:

- **Research archive:** https://codethor0.github.io/thor-sec/research.html
- **Case studies:** https://codethor0.github.io/thor-sec/case-studies.html
- **Commission research:** https://codethor0.github.io/thor-sec/work.html
- **Sponsorship:** https://codethor0.github.io/thor-sec/sponsorship.html
- **Support:** https://codethor0.github.io/thor-sec/support.html
- **Humanitarian research:** https://codethor0.github.io/thor-sec/humanitarian.html
- **About:** https://codethor0.github.io/thor-sec/about.html
- **Patents & inventions:** https://codethor0.github.io/thor-sec/inventions.html
- **Site security & privacy:** https://codethor0.github.io/thor-sec/security.html
- **RSS/Atom:** https://codethor0.github.io/thor-sec/feed.xml

## Purpose

THOR-SEC is a static public website for open-source defensive cybersecurity research, AI security work, cybersecurity writing, and security engineering projects. Views and research are personal. THOR-SEC is not affiliated with, endorsed by, or representative of any employer.

## Publishing research

Papers are recorded once, in `scripts/research.json`. `scripts/build_research.py` turns that record into static files: a page per paper under `research/` (with Google Scholar citation tags, DOI, status, limitations, and a citation block), an optional one-page brief under `briefs/`, the latest-research list on the home page, the papers list on the research archive, the citation files under `citations/` (BibTeX and RIS), `feed.xml`, and `sitemap.xml`.

```bash
python3 scripts/build_research.py          # rewrite the built files
python3 scripts/build_research.py --check  # CI: fail if any built file is out of date
```

Each paper needs a unique `reader_question` in everyday language and a `reader_evidence` sentence naming the work, the evidence and its main limit. The archive lists these in record order. A `review_question` asks readers about a limit the paper states, and appears beside its limitations. An optional `related` entry names one neighboring paper, the reader it suits, and a note on how the two differ. Make sure the text agrees with the linked paper. In-page links to methods, observations and versions appear only when those sections have content.

Paper records may include a `cover` with a same-origin `assets/` image path, descriptive `alt`, caption, and positive pixel dimensions, plus optional `methods` and `observations` lists. The builder checks the cover path and file before rendering.

A paper may also have a `brief`: a one-page summary at `briefs/<id>.html` with the question, what is known, what is not known, one proposed study, its limits and ways to help. State plainly when nothing has been measured and when a study has not started. The page must print on one US Letter or A4 sheet at 0.5 inch margins. The builder stops at a word limit, but print the page after any change to its text or to the print styles. List a new brief in both page lists in `scripts/cloudflare-staging-deploy.sh`.

Edit only the JSON and rerun the script; do not hand-edit text between `<!-- build:... -->` markers.

A new paper also adds two citation files. List them in `scripts/cloudflare-staging-deploy.sh`, in the export check and in `PAGES`. The audit fails until both lists match, so no other file can reach the mirror from that folder. Add its publication date and a few words of its question to `PUBLISHED` in `scripts/test_site_audit.py`, and set the `feed.xml` date under `sitemap` in `scripts/research.json` to match.

## Publishing inventions

The public Inventions page is a release-controlled output, not a private invention inventory. Intentional public disclosures are recorded in `scripts/invention_publications.json` and rendered by `scripts/build_inventions.py`.

```bash
python3 scripts/build_inventions.py          # rewrite the public disclosure list
python3 scripts/build_inventions.py --check  # CI: fail if the page drifts or the gate is invalid
```

Only `publish-intentionally` entries are permitted in that public registry. File-first, keep-private, and ownership-unresolved decisions stay outside this repository. See [INVENTION-GATE.md](INVENTION-GATE.md).

## Local Preview

You need Git, Python 3.9 or later, and Node.js 24 or later. There is nothing to install and nothing is fetched while previewing.

```bash
git clone https://github.com/codethor0/thor-sec.git
cd thor-sec
python3 -m http.server 8080 --bind 127.0.0.1
```

Open http://127.0.0.1:8080 in your browser. GitHub Pages serves the site under `/thor-sec/` and the mirror serves it from `/`, so every page uses relative links. The exception is `404.html`, which is served at any depth and uses full addresses instead. To preview the GitHub Pages layout, run the same server from the folder above the clone and open http://127.0.0.1:8080/thor-sec/.

Do not submit the request form from a local preview. It still points at the live endpoint, which refuses it because the page origin is not approved. Use the Worker tests below to exercise the form.

### Checks

```bash
python3 scripts/site_audit.py
python3 scripts/test_site_audit.py
python3 scripts/build_research.py --check
python3 scripts/build_case_studies.py --check
python3 scripts/build_inventions.py --check
node --test worker/intake.test.mjs
python3 -B scripts/check_static_http.py
```

The HTTP check copies the expected public files and three repository documents into a temporary directory. It serves only that directory on an ephemeral loopback port, compares the responses byte for byte and shuts down. The three documents remain excluded from the mirror. The check also compares the local file list with the deployment inventory. Run it from a clean checkout.

These commands work offline and never contact production. Each one exits with status 0 on success. The audit ends with `STATIC SITE AUDIT PASSED` and the list of checks, the builders report `UP TO DATE`, and both test suites report no failures.

### Troubleshooting

| Message | Cause and fix |
| --- | --- |
| `BUILD OUT OF DATE` | A generated page and its JSON record differ. Run the named builder without `--check` and review the result. |
| `unapproved payment link` | A page links to a payment address that is not in `SUPPORT_LINKS` in `scripts/site_audit.py`. Do not edit the list to make it pass. Confirm the address in the payment account first. |
| `outside site is not in EXTERNAL_SITES` | A page or document names a site that is not on the approved list in `scripts/site_audit.py`. Open the address and confirm what it is before adding it. |
| `link scheme is not approved` | A link uses something other than a local path, `https`, or `mailto`. |
| `billing text is not in BILLING_TEXT` | A sentence about a payment schedule or billing is new, changed, or moved. Compare it with checkout, then update `BILLING_TEXT` in `scripts/site_audit.py`. |
| `[STOPPED]` from a script | The script contacts production. See "Commands that contact production" in [ARCHITECTURE.md](ARCHITECTURE.md). |
| `link text ... does not match` | A monthly link is labeled one-time, or the reverse. |
| `must read` or `amount outside` | An amount or schedule differs from `SUPPORT_CARDS` in `scripts/site_audit.py`, or appears somewhere other than the support page. Compare it with checkout before editing either one. |
| `nav differs` or `footer differs` | A page has its own version of the navigation or footer. Copy the block from `index.html`. Case-study pages take theirs from `scripts/build_case_studies.py`, and paper pages copy `research.html`. |
| `needs a contrast of at least`, `may use only colors defined in :root` or `not approved` | A color in `styles.css` is too faint, is written outside the first `:root` block, or is used on the wrong surface. Use one of the existing colors, or define a readable one there. |
| `stale or unexpected ... reference` | `styles.css` or an icon changed, so its address needs the new version shown in the message. Update it on every page and in `scripts/build_research.py` and `scripts/build_case_studies.py`, then run both builders. |
| `social card`, `preview image` or `PUBLISHED_CARDS` | The link preview picture changed or is missing. See "Public previews and contact" in [ARCHITECTURE.md](ARCHITECTURE.md). |
| `must state` or `Proposal, not started` | A page lost a statement about charity status, funding, or humanitarian project status. Read "Humanitarian page" in [ARCHITECTURE.md](ARCHITECTURE.md) before changing either one. |
| `must match the page` | The title, description or address used in link previews differs from the page itself. |
| `page is not covered by this audit` | A new HTML page is missing from `HTML_FILES` in `scripts/site_audit.py`. |
| `is indexable but not listed` | Add the page to `sitemap` in `scripts/research.json` and run `python3 scripts/build_research.py`. |
| `security.txt: Expires value is not in the future` | Review the disclosure contact, then set a new UTC date in `.well-known/security.txt` using `YYYY-MM-DDTHH:MM:SSZ`. Keep the single approved contact, canonical URL and policy URL in sync with the audit. |

## GitHub Pages Deployment

1. Create a GitHub repository named `thor-sec` under the `codethor0` account.
2. Push the contents of this directory to the repository root.
3. In the repository settings, go to **Pages**.
4. Under **Build and deployment**, set **Source** to **Deploy from a branch**.
5. Select the `main` branch and the `/ (root)` folder.
6. Save. The site will be available at https://codethor0.github.io/thor-sec/ after deployment completes.

## Responsible Use

THOR-SEC supports authorized defensive security work only. Research and tools are intended for systems, applications, accounts, networks, and data that are owned, operated, or explicitly authorized for testing or analysis.

See [SECURITY.md](SECURITY.md) for vulnerability disclosure guidance.

## License

MIT License. See [LICENSE](LICENSE).

## Support

If this research is useful to you, see the [support page](https://codethor0.github.io/thor-sec/support.html) for one-time, monthly, and [GitHub Sponsors](https://github.com/sponsors/codethor0) options. Companies, foundations, and universities can read about [sponsoring a project](https://codethor0.github.io/thor-sec/sponsorship.html).
