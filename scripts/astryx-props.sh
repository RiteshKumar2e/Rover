#!/usr/bin/env bash
# Print only import + props for Astryx components (token-lean).
"$(dirname "$0")/astryx.sh" --dense --detail compact component "$@" 2>&1 \
 | grep -E '^# |^\*\*Import|^- `' \
 | grep -vE '^- .(xstyle|className|style|ref|id|as|paddingInline\w*|paddingBlock\w*|minHeight|maxWidth|height). ' \
 | sed -E 's/ - (.{0,120}).*/ - \1/'
