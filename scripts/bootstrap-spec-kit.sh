#!/usr/bin/env bash
# Restore the locally installed SpecKit integration, extensions, and toolbox
# bundle. Only the declarative manifests and project configuration live in the
# repository; installed primitives are ignored local state.
set -euo pipefail

if ! command -v specify >/dev/null 2>&1; then
    printf 'error: specify CLI is required (install specify-cli >= 1.4.8)\n' >&2
    exit 1
fi

cd "$(dirname "$0")/.." || exit 1

# Restore core integration files only when they are missing, so a rerun does
# not overwrite preset command overrides that were installed later.
if [ ! -f .opencode/commands/speckit.specify.md ] \
    || [ ! -f .specify/scripts/bash/common.sh ] \
    || [ ! -f .specify/templates/spec-template.md ] \
    || [ ! -f .specify/integrations/opencode.manifest.json ]; then
    specify integration upgrade opencode --script sh --force
fi

if [ ! -f .specify/extensions/git/extension.yml ]; then
    specify extension add git
fi

if [ ! -f .specify/extensions/gates/extension.yml ]; then
    printf 'y\n' | specify extension add gates \
        --from https://github.com/schwichtgit/spec-gates/releases/download/v0.5.0/gates-0.5.0.zip
fi

if ! specify bundle list 2>/dev/null | grep -q 'sdpilon-speckit-toolbox'; then
    specify bundle install sdpilon-speckit-toolbox
fi
