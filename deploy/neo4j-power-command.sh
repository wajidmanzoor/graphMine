#!/usr/bin/env bash
# Install root-owned. Use as the forced command for a dedicated restricted key.
set -euo pipefail
case "${SSH_ORIGINAL_COMMAND:-}" in
  'sudo systemctl start neo4j') exec sudo -n systemctl start neo4j ;;
  'sudo systemctl stop neo4j') exec sudo -n systemctl stop neo4j ;;
  'sudo systemctl status neo4j') exec sudo -n systemctl status neo4j ;;
  *) echo 'Unsupported database power command' >&2; exit 126 ;;
esac
