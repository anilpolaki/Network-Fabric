#!/usr/bin/env bash
# Apply every <node>.cfg in a directory to the matching running lab node.
# The configs are SR Linux flat 'set' commands, so applying them twice is harmless.
#
#   cd labs/part-3-irb && ../scripts/apply.sh solution
set -euo pipefail
LAB=telco-cloud
DIR=${1:?usage: $0 <dir-with-node-cfg-files>}

shopt -s nullglob
files=("$DIR"/*.cfg)
[ ${#files[@]} -gt 0 ] || { echo "no .cfg files in $DIR"; exit 1; }

for cfg in "${files[@]}"; do
  node=$(basename "$cfg" .cfg)
  echo ">>> $node <- $cfg"
  docker exec -i "clab-$LAB-$node" sr_cli -ed --post "commit save" < "$cfg"
done
echo "Done."
