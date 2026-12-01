#!/usr/bin/env bash
# Runs the Astryx CLI under Node 22.13+ (CLI requirement) without changing the system Node.
cd "$(dirname "$0")/../frontend" && npx -y -p node@22 node node_modules/@astryxdesign/cli/clients/cli/bin/astryx.mjs "$@"
