#!/usr/bin/env bash
set -euo pipefail

sdk_commit=c120cae59f13f6a279490f9d8aaa6d766bbacd62
here="$(cd "$(dirname "$0")" && pwd)"
lite="$(cd "$here/../../packages/typescript" && pwd)"
if [[ ! -d "$lite/node_modules/tsx" ]]; then
  echo "Install the Lite test dependencies with npm ci --prefix packages/typescript." >&2
  exit 1
fi

scratch="$(mktemp -d)"
trap 'rm -rf -- "$scratch"' EXIT
git -C "$scratch" init --quiet
git -C "$scratch" fetch --quiet --depth=1 https://github.com/a2aproject/a2a-js.git "$sdk_commit"
git -C "$scratch" checkout --quiet --detach FETCH_HEAD
test "$(git -C "$scratch" rev-parse HEAD)" = "$sdk_commit"

cd "$scratch"
npm ci --ignore-scripts --no-audit --no-fund
npm run build
# Package self-references in the probe resolve to the SDK built at this SHA.
cp "$here/probe.mjs" "$scratch/a2a-lite-canary.mjs"
cd "$lite"
node --import tsx "$scratch/a2a-lite-canary.mjs" "$lite/src/index.ts" "$sdk_commit"

# Compile a separate consumer. The live probe above must keep using Lite's
# stable SDK, and this check must resolve the definitions from the candidate.
consumer="$scratch/lite-consumer"
mkdir "$consumer"
cp -R "$lite/src" "$lite/tsconfig.json" "$lite/package.json" "$lite/package-lock.json" "$consumer/"
cd "$scratch"
tarball="$(npm pack --silent --ignore-scripts)"
cd "$consumer"
npm install --ignore-scripts --no-audit --no-fund --no-save "$scratch/$tarball"
cmp "$scratch/dist/index.d.ts" node_modules/@a2a-js/sdk/dist/index.d.ts
npm run typecheck
