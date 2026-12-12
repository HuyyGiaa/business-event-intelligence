#!/usr/bin/env bash
# Create the persistent SeaweedFS S3 identities once without writing credentials to Git.
set -Eeuo pipefail

namespace="se363-storage"
secret_name="se363-seaweedfs-s3"

if kubectl --namespace "$namespace" get secret "$secret_name" >/dev/null 2>&1; then
  echo "SeaweedFS S3 Secret already exists; reusing it."
  exit 0
fi

secret_dir="$(mktemp -d)"
chmod 700 "$secret_dir"
cleanup() {
  rm -rf -- "$secret_dir"
}
trap cleanup EXIT

admin_access="$(openssl rand -hex 16)"
admin_secret="$(openssl rand -hex 32)"
writer_access="$(openssl rand -hex 16)"
writer_secret="$(openssl rand -hex 32)"

jq -n \
  --arg admin_access "$admin_access" \
  --arg admin_secret "$admin_secret" \
  --arg writer_access "$writer_access" \
  --arg writer_secret "$writer_secret" \
  '{identities: [
    {name: "se363-admin", credentials: [{accessKey: $admin_access, secretKey: $admin_secret}], actions: ["Admin", "Read", "Write", "List", "Tagging"]},
    {name: "se363-writer", credentials: [{accessKey: $writer_access, secretKey: $writer_secret}], actions: ["Read", "Write", "List", "Tagging"]}
  ]}' >"$secret_dir/seaweedfs_s3_config"

printf '%s' "$admin_access" >"$secret_dir/admin_access_key"
printf '%s' "$admin_secret" >"$secret_dir/admin_secret_key"
printf '%s' "$writer_access" >"$secret_dir/writer_access_key"
printf '%s' "$writer_secret" >"$secret_dir/writer_secret_key"
chmod 600 "$secret_dir"/*

kubectl --namespace "$namespace" create secret generic "$secret_name" \
  --from-file="$secret_dir/seaweedfs_s3_config" \
  --from-file="$secret_dir/admin_access_key" \
  --from-file="$secret_dir/admin_secret_key" \
  --from-file="$secret_dir/writer_access_key" \
  --from-file="$secret_dir/writer_secret_key" \
  --dry-run=client -o yaml | kubectl apply -f - >/dev/null

echo "Created SeaweedFS S3 Secret without displaying credential values."
