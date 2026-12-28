#!/usr/bin/env bash
# Checks the /api/request intake.
#
#   intake-selftest.sh         runs the local Worker tests; nothing is sent
#   intake-selftest.sh --live  PRODUCTION: sends real requests to the Cloudflare mirror
#
# The live check files exactly one clearly labeled self-test request, confirms the private
# issue keeps the request type and holds no visitor telemetry, closes it, and confirms that
# a filled hidden field is refused. Run it by hand after a mirror deploy. It also asks for
# the target's name at a terminal (see live-guard.sh).
# The live check requires: curl, gh (logged in as codethor0), jq.
set -euo pipefail

API="https://thor-sec.codethor0.workers.dev/api/request"
REPO="codethor0/thor-sec-intake"
ORIGIN="https://codethor0.github.io"
stamp="$(date -u +%Y%m%dT%H%M%SZ)"
MARK="THOR-SEC SELF-TEST $stamp"
HIDDEN_MARK="THOR-SEC HIDDEN-CHECK $stamp"

here="$(cd "$(dirname "$0")" && pwd)"
if [ "$#" -eq 0 ]; then
  echo "Running the local Worker tests. Nothing is sent. Use --live to check production."
  exec node --test "$here/../worker/intake.test.mjs"
fi
. "$here/live-guard.sh"
require_live --live "$*" thor-sec.codethor0.workers.dev "sends two real requests and files one private issue, which it then closes."

die() { printf '[FAIL] %s\n' "$*" >&2; exit 1; }
ok()  { printf '    [ok] %s\n' "$*"; }
post() {
  # Keep only the status, redirect and a coarse diagnosis. Never print a response body.
  local response meta first marker="$1"
  shift
  response="$(curl -q -sS --max-time 20 --max-filesize 8192 -w '\n%{http_code} %{redirect_url}' -X POST \
    -H "Origin: $ORIGIN" -H 'Content-Type: application/x-www-form-urlencoded' "$@" "$API")" ||
    die "No usable response. Check open and closed records for $marker before any retry."
  meta="${response##*$'\n'}"
  first="${response%%$'\n'*}"
  if [ "${meta%% *}" = "503" ]; then
    case "$first" in
      "The request form is temporarily unavailable.")
        die "503 before delivery. Check that the Worker still has its rate limiter and secret." ;;
      "The request could not be recorded right now.")
        die "503 after GitHub returned a 4xx response. Check the token's expiry, repository access, and Issues permission first." ;;
      "The request could not be confirmed."*)
        die "503 with uncertain delivery. Check open and closed records for $marker before any retry." ;;
      *) die "Unrecognized 503. Check open and closed records for $marker before any retry." ;;
    esac
  fi
  printf '%s' "$meta"
}
open_count() { gh issue list -R "$REPO" --state open --limit 100 --json number --jq 'length'; }

for t in curl gh jq; do command -v "$t" >/dev/null 2>&1 || die "missing tool: $t"; done
[ "$(gh api user --jq .login)" = "codethor0" ] || die "gh is not logged in as codethor0"

before="$(open_count)"
printf 'Test markers: %s | %s\n' "$MARK" "$HIDDEN_MARK"
out="$(post "$HIDDEN_MARK" --data-urlencode "website=bot" --data-urlencode "name=honeypot" \
  --data-urlencode "email=selftest@example.org" --data-urlencode "question=$HIDDEN_MARK" \
  --data-urlencode "authorization=planning" --data-urlencode "confirm=yes")"
[ "${out%% *}" = "400" ] || die "hidden field expected 400, got ${out%% *}. Check the active deployment"
sleep 3
[ "$(open_count)" = "$before" ] || die "open issue count changed during the hidden-field check. Reconcile before continuing."
ok "hidden field: refused with 400, open issue count unchanged"

out="$(post "$MARK" --data-urlencode "category=other" --data-urlencode "name=$MARK" --data-urlencode "email=selftest@example.org" \
  --data-urlencode "organization=THOR-SEC" --data-urlencode "question=$MARK: end-to-end intake check" \
  --data-urlencode "authorization=planning" --data-urlencode "publication=private" \
  --data-urlencode "notes=Automated self-test. No action needed." --data-urlencode "confirm=yes")"
code="${out%% *}"; loc="${out#* }"
[ "$code" = "303" ] || die "self-test expected 303, got $code. Check open and closed records for $MARK before any retry."
[ "$loc" = "https://codethor0.github.io/thor-sec/request-received.html" ] || die "unexpected redirect. Reconcile $MARK before any retry."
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
