#!/usr/bin/env bash
# LIVE check of the /api/request intake on the Cloudflare mirror. It sends real requests.
# Files exactly one clearly labeled self-test request, confirms the private issue keeps
# the request type and holds no visitor telemetry, closes it, and confirms that a filled
# hidden field is refused. Run it by hand after a mirror deploy: intake-selftest.sh --live
# For local tests that send nothing, run: node --test worker/intake.test.mjs
# Requires: curl, gh (logged in as codethor0), jq.
set -euo pipefail

API="https://thor-sec.codethor0.workers.dev/api/request"
REPO="codethor0/thor-sec-intake"
ORIGIN="https://codethor0.github.io"
MARK="THOR-SEC SELF-TEST $(date -u +%Y%m%dT%H%M%SZ)"

die() { printf '[FAIL] %s\n' "$*" >&2; exit 1; }
ok()  { printf '    [ok] %s\n' "$*"; }
post() {
  curl -q -sS --max-time 20 -o /dev/null -w '%{http_code} %{redirect_url}' -X POST \
    -H "Origin: $ORIGIN" -H 'Content-Type: application/x-www-form-urlencoded' "$@" "$API"
}
open_count() { gh issue list -R "$REPO" --state open --limit 100 --json number --jq 'length'; }

if [ "$#" -ne 1 ] || [ "$1" != "--live" ]; then
  die "this sends real requests to $API and files one private issue; run it with --live to continue"
fi
for t in curl gh jq; do command -v "$t" >/dev/null 2>&1 || die "missing tool: $t"; done
[ "$(gh api user --jq .login)" = "codethor0" ] || die "gh is not logged in as codethor0"

before="$(open_count)"
out="$(post --data-urlencode "website=bot" --data-urlencode "name=honeypot" \
  --data-urlencode "email=selftest@example.org" --data-urlencode "question=honeypot" \
  --data-urlencode "authorization=planning" --data-urlencode "confirm=yes")"
[ "${out%% *}" = "400" ] || die "hidden field expected 400, got $out (303 means the mirror still runs an older Worker)"
sleep 3
[ "$(open_count)" = "$before" ] || die "honeypot submission created an issue"
ok "hidden field: refused with 400, no issue filed"

out="$(post --data-urlencode "category=other" --data-urlencode "name=$MARK" --data-urlencode "email=selftest@example.org" \
  --data-urlencode "organization=THOR-SEC" --data-urlencode "question=$MARK: end-to-end intake check" \
  --data-urlencode "authorization=planning" --data-urlencode "publication=private" \
  --data-urlencode "notes=Automated self-test. No action needed." --data-urlencode "confirm=yes")"
code="${out%% *}"; loc="${out#* }"
[ "$code" = "303" ] || die "self-test expected 303, got $code (503 means the secret or repo is not set up)"
[ "$loc" = "https://codethor0.github.io/thor-sec/request-received.html" ] || die "unexpected redirect: $loc"
ok "self-test accepted (303 to request-received.html)"

sleep 3
num=""
for _ in 1 2 3 4 5 6 7 8 9 10; do
  num="$(gh issue list -R "$REPO" --state open --limit 20 --json number,title \
    --jq "map(select(.title | contains(\"$MARK\"))) | .[0].number // empty")"
  [ -n "$num" ] && break
  sleep 3
done
[ -n "$num" ] || die "self-test issue not found in $REPO"
[ "$(open_count)" = "$((before + 1))" ] || die "expected exactly one new issue"
title="$(gh issue view "$num" -R "$REPO" --json title --jq .title)"
[ "${title%%:*}" = "General inquiry" ] || die "issue #$num lost its request type; left open for review"
ok "issue #$num keeps the request type"
body="$(gh issue view "$num" -R "$REPO" --json body --jq .body)"
if printf '%s' "$body" | grep -Eqi 'user-agent|cf-connecting-ip|x-forwarded|cookie|authorization: bearer|token'; then
  die "issue #$num contains telemetry or credential-like text; left open for review"
fi
ok "issue #$num contains no IP, User-Agent, cookie, or token data"
gh issue close "$num" -R "$REPO" --comment "Automated self-test; closing." >/dev/null
ok "issue #$num closed"
echo
echo "INTAKE SELF-TEST PASSED"
