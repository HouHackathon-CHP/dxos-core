#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 HouHackathon-CHP
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail

: "${SERVER_HOST:?Configure SERVER_HOST}"
: "${SERVER_USER:?Configure SERVER_USER}"
: "${SERVER_SSH_KEY:?Configure SERVER_SSH_KEY}"
: "${SERVER_KNOWN_HOSTS:?Configure SERVER_KNOWN_HOSTS}"
: "${DEPLOY_ROOT:?Configure PROCUREMENT_DEPLOY_ROOT}"
: "${SERVER_PORT:=22}"

[[ "$SERVER_HOST" =~ ^[a-zA-Z0-9][a-zA-Z0-9.-]*$ ]]
[[ "$SERVER_USER" =~ ^[a-z_][a-z0-9_-]*$ ]]
[[ "$SERVER_PORT" =~ ^[0-9]{1,5}$ ]]
[[ "$DEPLOY_ROOT" =~ ^/[a-zA-Z0-9_-]+(/[a-zA-Z0-9._-]+)+$ ]]
[[ "$DEPLOY_ROOT/" != *"/../"* && "$DEPLOY_ROOT/" != *"/./"* ]]
[[ "$GITHUB_SHA" =~ ^[0-9a-f]{40}$ ]]
[[ "$GITHUB_RUN_ID" =~ ^[0-9]+$ && "$GITHUB_RUN_ATTEMPT" =~ ^[0-9]+$ ]]
test -s dist/index.html

release="$GITHUB_SHA-$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT"
target="$SERVER_USER@$SERVER_HOST"
umask 077
temp=$(mktemp -d)
trap 'rm -f -- "$temp/key" "$temp/known_hosts" "$temp/portal.tar.gz"; rmdir -- "$temp"' EXIT
SERVER_SSH_KEY="$SERVER_SSH_KEY" python3 - "$temp/key" <<'PY'
import base64
import os
import pathlib
import re
import sys
import textwrap

raw = os.environ["SERVER_SSH_KEY"].replace("\x00", "").lstrip("\ufeff")
raw = raw.replace("\r\n", "\n").replace("\r", "\n").strip()

# GitHub secrets are sometimes pasted as a single line or as base64. Restore
# common OpenSSH private-key encodings before asking OpenSSH to parse the key.
if "BEGIN " not in raw and len(raw) > 100:
    compact = "".join(raw.split())
    try:
        decoded = base64.b64decode(compact, validate=True)
        if decoded.startswith(b"openssh-key-v1\x00"):
            raw = (
                "-----BEGIN OPENSSH PRIVATE KEY-----\n"
                + "\n".join(textwrap.wrap(compact, 70))
                + "\n-----END OPENSSH PRIVATE KEY-----"
            )
        else:
            decoded_text = decoded.decode("utf-8", errors="ignore").replace("\r", "").strip()
            if "BEGIN " in decoded_text:
                raw = decoded_text
    except Exception:
        pass

block = re.search(
    r"(-----BEGIN [A-Z0-9 ]+-----.*?-----END [A-Z0-9 ]+-----)", raw, flags=re.S
)
if block:
    raw = block.group(1)

match = re.fullmatch(
    r"(-----BEGIN [A-Z0-9 ]+-----)\s+(.+?)\s+(-----END [A-Z0-9 ]+-----)",
    raw,
    flags=re.S,
)
if match and "\n" not in match.group(2):
    parts = match.group(2).split()
    body = "\n".join(parts) if len(parts) > 1 else "\n".join(textwrap.wrap(parts[0], 70))
    raw = f"{match.group(1)}\n{body}\n{match.group(3)}"

raw = "\n".join(line.strip() for line in raw.splitlines() if line.strip()) + "\n"
pathlib.Path(sys.argv[1]).write_text(raw, encoding="utf-8")
PY
chmod 600 "$temp/key"
if ! key_error=$(ssh-keygen -y -P "" -f "$temp/key" 2>&1 >/dev/null); then
  lines=$(wc -l < "$temp/key")
  bytes=$(wc -c < "$temp/key")
  max_line=$(awk '{if (length > m) m = length} END {print m + 0}' "$temp/key")
  has_begin=$(grep -c '^-----BEGIN ' "$temp/key" || true)
  has_end=$(grep -c '^-----END ' "$temp/key" || true)
  is_pub=$(grep -cE '^(ssh-|ecdsa-)' "$temp/key" || true)
  key_error=$(printf '%s' "$key_error" | tr '\r\n' '  ' | xargs)
  echo "Invalid OpenSSH private key: lines=$lines, bytes=$bytes, max_line=$max_line, begin=$has_begin, end=$has_end, public_key=$is_pub, error=$key_error" >&2
  exit 1
fi
printf '%s\n' "$SERVER_KNOWN_HOSTS" | tr -d '\r' > "$temp/known_hosts"
tar -C dist -czf "$temp/portal.tar.gz" .

options=(-i "$temp/key" -o "UserKnownHostsFile=$temp/known_hosts"
  -o StrictHostKeyChecking=yes -o BatchMode=yes -o ConnectTimeout=15)
scp "${options[@]}" -P "$SERVER_PORT" "$temp/portal.tar.gz" "$target:$DEPLOY_ROOT/.upload-$release.tar.gz"
ssh "${options[@]}" -p "$SERVER_PORT" "$target" "bash -s -- '$DEPLOY_ROOT' '$release'" <<'REMOTE'
set -euo pipefail
root=$1
release=$2
archive="$root/.upload-$release.tar.gz"
link="$root/.current-$release"
trap 'rm -f -- "$archive" "$link"' EXIT
exec 9>"$root/.deploy.lock"
flock 9
umask 022
mkdir -p "$root/releases"
directory="$root/releases/$release"
mkdir "$directory"
tar -xzf "$archive" --no-same-owner --no-same-permissions -C "$directory"
test -s "$directory/index.html"
test -s "$directory/licenses/LICENSE"
ln -s "releases/$release" "$link"
mv -Tf "$link" "$root/current"
printf 'Published %s\n' "$release"
REMOTE
