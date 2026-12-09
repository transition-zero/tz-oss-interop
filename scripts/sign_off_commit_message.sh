#!/usr/bin/env bash
#
# Adds the `Signed-off-by` trailer that scripts/check_dco.sh requires, so a
# contributor never has to remember `git commit -s`. pre-commit runs this as a
# `prepare-commit-msg` hook, which `git commit --no-verify` does not bypass.
#
# A merge commit gets nothing, which matches the checker's exemption for one.
set -euo pipefail

message_file="$1"

if [ "${PRE_COMMIT_COMMIT_MSG_SOURCE:-}" = "merge" ]; then
  exit 0
fi

# GIT_AUTHOR_IDENT is "Name <address> <timestamp> <offset>", and only the first
# two parts belong in the trailer.
author="$(git var GIT_AUTHOR_IDENT | sed -E 's/> .*/>/')"

# `addIfDifferent` adds nothing when this exact trailer is already there, so
# `git commit -s` does not get a second one, and still adds the author's own
# when the message carries somebody else's. `--if-missing add` overrides a
# contributor's own `trailer.ifMissing`, which `doNothing` would leave unsigned.
# `-c trailer.separators=:` overrides a contributor's own separator, which the
# DCO checker does not read, so a setting of `=` would write `Signed-off-by=`.
git -c trailer.separators=: interpret-trailers --in-place \
  --if-exists addIfDifferent --if-missing add \
  --trailer "Signed-off-by: ${author}" "$message_file"
