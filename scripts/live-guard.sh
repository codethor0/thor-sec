# Shared guard for the scripts that contact production. Source it, then call require_live
# before anything uses the network. Two separate acts are needed: a flag on the command
# line, and the name of the target typed at a terminal. An automated run has no terminal,
# so it stops here and nothing is sent.
#
#   require_live <needed flag> <flag given> <target host> <what will happen>
require_live() {
  local flag="$1" given="$2" target="$3" effect="$4" answer=""
  refuse() { printf '[STOPPED] %s Nothing was sent or changed.\n' "$*" >&2; exit 3; }

  [ "$given" = "$flag" ] || refuse "This contacts production ($target) and needs $flag."
  [ -z "${CI:-}${GITHUB_ACTIONS:-}" ] || refuse "Production commands do not run in automated checks."
  { [ -t 0 ] && [ -t 2 ]; } || refuse "Production commands need a person at a terminal."

  printf '\nPRODUCTION: %s\nThis %s\nType %s to continue: ' "$target" "$effect" "$target" >&2
  read -r answer || true
  [ "$answer" = "$target" ] || refuse "The name did not match."
}
