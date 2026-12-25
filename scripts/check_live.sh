#!/usr/bin/env bash
# Does the live site work, and is it the version we just put there?
#
#     scripts/check_live.sh https://botarena.eshans.me [version]
#
# It only reads pages and sends one request that must be refused, so it costs nothing.
#
# Cloudflare's Bot Fight Mode must be off for the domain: it takes GitHub's computers for bots and
# answers them with 403.
set -euo pipefail
site=$1
version=${2:-}
wait=${CHECK_WAIT:-3} # seconds between tries

get() { curl --silent --show-error --max-time 20 "$@"; }

# A new version needs a moment to reach every server of Cloudflare.
if [ -n "$version" ]; then
  for try in {1..30}; do
    [ "$(get "$site/version.txt" || true)" = "$version" ] && break
    if [ "$try" = 30 ]; then
      echo "FAILED: $site still doesn't run $version"
      exit 1
    fi
    sleep "$wait"
  done
fi

failed=0
# expect <what> <text or status that must be in the answer> <arguments for curl...>
expect() {
  local what=$1 wanted=$2 answer=""
  shift 2
  for _ in 1 2 3; do
    answer=$(get --write-out '\nstatus %{http_code}' "$@" || true)
    if grep --quiet --fixed-strings -- "$wanted" <<<"$answer"; then
      echo "ok: $what"
      return
    fi
    sleep "$wait"
  done
  echo "FAILED: $what, $(tail -n 1 <<<"$answer")"
  if grep --quiet "challenges.cloudflare.com\|Just a moment" <<<"$answer"; then
    echo "  Cloudflare asked for proof of being a person. Is Bot Fight Mode on?"
  fi
  failed=1
}

for page in / /play/ /replays/ /leaderboard/ /evolution/ /experiments/; do
  expect "$page" "status 200" "$site$page"
done
expect "the engine for the browser" "status 200" "$site/arena/python.json"
expect "the server and its database" '"sitekey"' "$site/api/me"
# Our own words, because Cloudflare's protection also answers with 403.
expect "refusing other websites" "Use our own page" --request POST --header "origin: https://example.com" --data "{}" "$site/api/bots"
exit "$failed"
