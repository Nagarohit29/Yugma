#!/usr/bin/env bash
# Scan the exact application images on the Linux x64 runner before release.
set -euo pipefail
: "${1:?Pass the backend and web image references}"
: "${2:?Missing web image reference}"
work=$(mktemp -d)
trap 'rm -f "$work/grype" "$work/grype.tar.gz" "$work/results.json"; rmdir "$work"' EXIT
version=0.124.0
digest=eac3d7bfde660dcf286c32da3e470e1dd957fe5fe31bf4b32967587b35fb28fe
curl --fail --silent --show-error --location --retry 3 --proto '=https' \
  "https://github.com/anchore/grype/releases/download/v${version}/grype_${version}_linux_amd64.tar.gz" \
  -o "$work/grype.tar.gz"
echo "$digest  $work/grype.tar.gz" | sha256sum --check
tar -xzf "$work/grype.tar.gz" -C "$work" grype
export GRYPE_CHECK_FOR_APP_UPDATE=false
"$work/grype" db update
export GRYPE_DB_AUTO_UPDATE=false
for image in "$@"; do
  id=$(docker image inspect --format '{{.Id}}' "$image")
  echo "Scanning $image ($id)"
  "$work/grype" "docker:$id" --output json --file "$work/results.json"
  jq '.matches | group_by(.vulnerability.severity) | map({severity: .[0].vulnerability.severity, count: length})' "$work/results.json"
  jq -e '[.matches[].vulnerability | select(.severity == "Critical" or (.severity == "High" and .fix.state == "fixed")) | .id] | unique | if length == 0 then true else error("Blocking advisories " + join(", ")) end' "$work/results.json"
done
