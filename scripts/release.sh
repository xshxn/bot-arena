#!/usr/bin/env bash
# Put the finished build online, look at the live site, and go back if it doesn't work.
#
# GitHub runs this after every merge, once all tests have passed (.github/workflows/ci.yml).
# `npm run deploy` in server/ builds everything and runs it by hand.
set -euo pipefail
cd "$(dirname "$0")/../server"

SITE=https://botarena.eshans.me
version=$(cat .cloudflare/output/v1/workers/default/assets/version.txt)

# What is online now, as [{"version_id": ..., "percentage": 100}]. If this fails, nothing has changed.
before=$(npx cf workers deployments list --worker bot-arena | node -e '
  const { deployments } = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
  const versions = deployments[0].versions.map(({ version_id, percentage }) => ({ version_id, percentage }));
  console.log(JSON.stringify(versions));')
echo "Online now: $before"

# The version online keeps running while this happens, and going back doesn't undo it. So a
# migration may add things, but never remove or rename what older code needs.
npm run tables:live
npx cf deploy --prebuilt --message "$version"

if ../scripts/check_live.sh "$SITE" "$version"; then
  echo "Online: $SITE runs $version"
  exit 0
fi
echo "The new version doesn't work. Going back to the one before."
npx cf workers deployments create --worker bot-arena --strategy percentage --versions "$before"
exit 1
