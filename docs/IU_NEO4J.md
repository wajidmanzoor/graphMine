# Private Neo4j connectivity

Keep the deployment endpoint, tunnel addresses, SSH username and pinned host
fingerprint in private operator configuration. Public examples deliberately use
`neo4j.private.example`. They are not a working server configuration.

Set these variables in the private service environment before starting GraphMine:

```dotenv
GRAPHMINE_IU_NEO4J_URI=bolt://neo4j.private.example:7689
GRAPHMINE_IU_SSH_USER=operator
GRAPHMINE_IU_SSH_HOST_KEY=SHA256:PINNED_HOST_FINGERPRINT
GRAPHMINE_IU_SSH_KEY_FILE=/private/graphmine-neo4j-power
```

The URI must be the operator-approved direct Bolt endpoint. GraphMine does not
follow discovery URLs to a different host or port. Existing password deployments
can use `GRAPHMINE_IU_SSH_PASSWORD` until their operator installs a restricted key.
The private migration notes preserve the prior configuration; production has not
been changed by this repository update.

## Network access

Obtain WireGuard configuration and routing instructions through the private
operator channel. Check for route/address conflicts before activating a tunnel,
store its configuration root-owned with mode 0600, and avoid broad/default routes.
Keep the endpoint reachable only from approved network peers and enforce server
firewall rules. Hiding an address does not provide access control. Enable database
authentication wherever the server operator permits it.

Backend selection, account access, record isolation and rollback are documented
in [NEO4J_BACKENDS.md](NEO4J_BACKENDS.md). Anonymous backend exceptions are limited
to the exact configured managed endpoint; users cannot create arbitrary
unauthenticated private-network connections.

## Restricted power key

An operator can install [neo4j-power-command.sh](../deploy/neo4j-power-command.sh)
as a root-owned, non-writable `/usr/local/sbin/graphmine-neo4j-power`. Authorize a
dedicated public key with:

```text
restrict,command="/usr/local/sbin/graphmine-neo4j-power" ssh-ed25519 PUBLIC_KEY
```

Give that account passwordless sudo access only to the three exact commands:
`systemctl start neo4j`, `systemctl stop neo4j`, and `systemctl status neo4j`, using
the host's absolute systemctl path in sudoers. Do not grant general shell or
systemctl privileges. The forced command rejects every other original command.
The client pins the operator-supplied host fingerprint, disables agent/discovered
keys, requests no PTY in key mode, and sends no password with that key.

Installing the key, sudoers rule and network policy requires the server operator.
The client and forced-command script are prepared here; no remote configuration
was changed. Rotate or restrict any formerly exposed endpoint as appropriate:
redacting current files does not erase Git history or existing clones.
