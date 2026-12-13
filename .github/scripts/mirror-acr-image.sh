#!/usr/bin/env bash
set -euo pipefail

: "${DOCKER_HUB_USERNAME:?}" "${IMAGE_NAME:?}" "${PRIMARY_TAG:?}"
: "${ACR_REGISTRY:?}" "${ACR_NAMESPACE:?}" "${ACR_USERNAME:?}" "${ACR_PASSWORD:?}"

[[ "$IMAGE_NAME" =~ ^[a-z0-9._-]+$ ]] || { echo "Invalid IMAGE_NAME: ${IMAGE_NAME}" >&2; exit 1; }

validate_tag() {
  local tag=$1
  [[ "$tag" =~ ^[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}$ ]] || { echo "Invalid Docker tag: ${tag}" >&2; exit 1; }
}

validate_tag "$PRIMARY_TAG"

COPY_TIMEOUT_SECONDS=${COPY_TIMEOUT_SECONDS:-1800}
COPY_ATTEMPTS=${COPY_ATTEMPTS:-3}
ALIAS_TIMEOUT_SECONDS=${ALIAS_TIMEOUT_SECONDS:-180}
ALIAS_ATTEMPTS=${ALIAS_ATTEMPTS:-2}
SKOPEO_RETRY_TIMES=${SKOPEO_RETRY_TIMES:-2}
RETRY_SLEEP_SECONDS=${RETRY_SLEEP_SECONDS:-10}
INSPECT_TIMEOUT_SECONDS=${INSPECT_TIMEOUT_SECONDS:-60}
LOGIN_TIMEOUT_SECONDS=${LOGIN_TIMEOUT_SECONDS:-60}

AUTH_FILE="${DOCKER_CONFIG:-$HOME/.docker}/config.json"
SOURCE_REPO="docker://${DOCKER_HUB_USERNAME}/${IMAGE_NAME}"
DEST_REPO="docker://${ACR_REGISTRY}/${ACR_NAMESPACE}/${IMAGE_NAME}"

# Preserve the raw single- or multi-platform manifest when calculating its digest.
manifest_digest() {
  timeout "${INSPECT_TIMEOUT_SECONDS}s" skopeo inspect --raw --authfile "$AUTH_FILE" "$1" | sha256sum | awk '{print "sha256:" $1}'
}

if [[ "${MIRROR_ONLY:-false}" == true ]]; then
  actual_source=$(manifest_digest "${SOURCE_REPO}:${PRIMARY_TAG}")
  [[ "$actual_source" =~ ^sha256:[a-f0-9]{64}$ ]] || { echo "Failed to resolve valid digest from ${SOURCE_REPO}:${PRIMARY_TAG}" >&2; exit 1; }
  if [[ -n "${IMAGE_DIGEST:-}" ]]; then
    [[ "$IMAGE_DIGEST" =~ ^sha256:[a-f0-9]{64}$ ]] || { echo 'Invalid requested IMAGE_DIGEST' >&2; exit 1; }
    [[ "$actual_source" == "$IMAGE_DIGEST" ]] || {
      echo "Source tag digest mismatch for ${SOURCE_REPO}:${PRIMARY_TAG}: expected ${IMAGE_DIGEST}, got ${actual_source}" >&2
      exit 1
    }
  else
    IMAGE_DIGEST="$actual_source"
    echo "Resolved source digest: ${SOURCE_REPO}:${PRIMARY_TAG} -> ${IMAGE_DIGEST}"
  fi
else
  [[ "${IMAGE_DIGEST:-}" =~ ^sha256:[a-f0-9]{64}$ ]] || { echo 'Invalid or missing source IMAGE_DIGEST' >&2; exit 1; }
fi

# Keep passwords off command-line arguments and reuse existing Docker Hub authentication.
mkdir -p "$(dirname "$AUTH_FILE")"
printf '%s' "$ACR_PASSWORD" | timeout "${LOGIN_TIMEOUT_SECONDS}s" skopeo login \
  --authfile "$AUTH_FILE" --username "$ACR_USERNAME" --password-stdin "$ACR_REGISTRY"

copy_image() {
  local source=$1 destination=$2 budget=$3 max_attempts=$4 attempt status=1
  for ((attempt=1; attempt<=max_attempts; attempt++)); do
    echo "Copy attempt ${attempt}/${max_attempts}, timeout ${budget}s: ${destination}"
    if timeout "${budget}s" skopeo copy --all --preserve-digests --retry-times "$SKOPEO_RETRY_TIMES" \
      --authfile "$AUTH_FILE" "$source" "$destination"; then
      return 0
    else
      status=$?
      echo "Copy failed with exit ${status}" >&2
    fi
    # A subsequent attempt reuses blobs already uploaded to ACR, even after timeout (124).
    if ((attempt < max_attempts)); then
      sleep "$RETRY_SLEEP_SECONDS"
    fi
  done
  return "$status"
}

copy_image "${SOURCE_REPO}@${IMAGE_DIGEST}" "${DEST_REPO}:${PRIMARY_TAG}" "$COPY_TIMEOUT_SECONDS" "$COPY_ATTEMPTS"
actual=$(manifest_digest "${DEST_REPO}:${PRIMARY_TAG}")
[[ "$actual" == "$IMAGE_DIGEST" ]] || {
  echo "ACR primary digest mismatch (${PRIMARY_TAG}): expected ${IMAGE_DIGEST}, got ${actual}" >&2
  exit 1
}

published_tags=("$PRIMARY_TAG")

if [[ -n "${ALIAS_TAGS:-}" ]]; then
  normalized_aliases=$(printf '%s' "$ALIAS_TAGS" | tr '\n,' '  ')
  read -r -a alias_list <<< "$normalized_aliases"
  seen=" ${PRIMARY_TAG} "
  for alias_tag in "${alias_list[@]}"; do
    [[ -z "$alias_tag" ]] && continue
    validate_tag "$alias_tag"
    if [[ "$seen" == *" ${alias_tag} "* ]]; then
      continue
    fi
    seen="${seen}${alias_tag} "
    # Reuse blobs already present in ACR rather than re-transferring from Docker Hub.
    copy_image "${DEST_REPO}@${IMAGE_DIGEST}" "${DEST_REPO}:${alias_tag}" "$ALIAS_TIMEOUT_SECONDS" "$ALIAS_ATTEMPTS"
    actual=$(manifest_digest "${DEST_REPO}:${alias_tag}")
    [[ "$actual" == "$IMAGE_DIGEST" ]] || {
      echo "ACR alias digest mismatch (${alias_tag}): expected ${IMAGE_DIGEST}, got ${actual}" >&2
      exit 1
    }
    published_tags+=("$alias_tag")
  done
fi

echo "ACR publication verified (${IMAGE_NAME}): ${published_tags[*]} -> ${IMAGE_DIGEST}"
