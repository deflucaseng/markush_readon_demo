#!/bin/bash
# Downloads the OPSIN CLI jar (todo.md Phase 4) — not committed to git
# (14MB versioned release binary; same "vendor external code, fetch via
# script, gitignore the artifact" pattern as services/mg2/setup.sh, just
# far smaller).
#
# Usage: bash fetch_opsin.sh
set -e
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
VERSION="2.9.0"
URL="https://github.com/dan2097/opsin/releases/download/${VERSION}/opsin-cli-${VERSION}-jar-with-dependencies.jar"

if [ -f "$SCRIPT_DIR/opsin-cli.jar" ]; then
    echo "opsin-cli.jar already present, skipping."
    exit 0
fi

echo "Downloading OPSIN CLI ${VERSION}..."
curl -sL -o "$SCRIPT_DIR/opsin-cli.jar" "$URL"
echo "Done: $SCRIPT_DIR/opsin-cli.jar"
