#!/usr/bin/env bash
set -euo pipefail

# Deploy the containerized app to Snowpark Container Services (SPCS).
# Auth separation: deploy-time uses local Snowflake credentials (snowsql/docker),
# runtime uses Snowflake-managed service identity. No Snowflake creds are baked
# into the image or service spec.
# Workflow (strict order):
#   1) Build local image
#   2) Tag/push to Snowflake image repository
#   3) Upload rendered service_spec.yaml to a stage
#   4) Emit (or optionally run) CREATE/REPLACE SERVICE SQL

require_cmd() {
  command -v "$1" >/dev/null 2>&1 || { echo "Missing required command: $1" >&2; exit 1; }
}

require_var() {
  local var_name="$1"
  local hint="$2"
  if [[ -z "${!var_name:-}" ]]; then
    echo "Missing required env: $var_name. ${hint}" >&2
    exit 1
  fi
}

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

require_cmd docker
require_cmd snowsql

# Image metadata (set via env overrides)
IMAGE_NAME="${IMAGE_NAME:-empowerhealth}"
IMAGE_TAG="${IMAGE_TAG:-latest}"
LOCAL_IMAGE="${LOCAL_IMAGE:-${IMAGE_NAME}:${IMAGE_TAG}}"

# Snowflake registry coordinates (org/account/region/db/repo required)
require_var ORG "Example: ORG=myorg"
require_var ACCOUNT "Example: ACCOUNT=myaccount"
require_var REGION "Example: REGION=aws_us_east_1"
require_var DB "Database that owns the image repo"
require_var REPO "Image repository name"

IMAGE_URL_DEFAULT="${ORG}-${ACCOUNT}.${REGION}.snowflakecomputing.com/${ORG}/${DB}/${REPO}/${IMAGE_NAME}:${IMAGE_TAG}"
IMAGE_URL="${IMAGE_URL:-$IMAGE_URL_DEFAULT}"

# Service + infra
SERVICE_NAME="${SERVICE_NAME:-empowerhealth_svc}"
require_var COMPUTE_POOL "Set COMPUTE_POOL to an existing SPCS compute pool"
SPEC_STAGE_NAME="${SPEC_STAGE_NAME:-empowerhealth_spec_stage}" # created if missing

# Snowflake session context for snowsql
require_var SNOWFLAKE_ROLE "Set SNOWFLAKE_ROLE for service + stage DDL"
require_var SNOWFLAKE_WAREHOUSE "Set SNOWFLAKE_WAREHOUSE for DDL + PUT"
require_var SNOWFLAKE_DATABASE "Set SNOWFLAKE_DATABASE for context"
require_var SNOWFLAKE_SCHEMA "Set SNOWFLAKE_SCHEMA for context"

SNOWSQL_OPTS="${SNOWSQL_OPTS:--o exit_on_error=true -o friendly=false}"
APPLY_SERVICE="${APPLY_SERVICE:-0}" # set to 1 to execute CREATE SERVICE; otherwise prints SQL

SERVICE_SPEC_SOURCE="${SCRIPT_DIR}/service_spec.yaml"
TMP_SPEC="$(mktemp)"
cleanup() { rm -f "$TMP_SPEC"; }
trap cleanup EXIT

echo "=== Build local image ${LOCAL_IMAGE}"
docker build -f "${SCRIPT_DIR}/Dockerfile" -t "${LOCAL_IMAGE}" "${ROOT_DIR}"

echo "=== Tag and push to Snowflake registry"
echo "Target image: ${IMAGE_URL}"
docker tag "${LOCAL_IMAGE}" "${IMAGE_URL}"
docker push "${IMAGE_URL}"

echo "=== Render service_spec.yaml with image URL"
sed "s#<IMAGE_URL_FROM_REGISTRY>#${IMAGE_URL}#g" "${SERVICE_SPEC_SOURCE}" > "${TMP_SPEC}"

SNOWSQL_CONTEXT="
USE ROLE ${SNOWFLAKE_ROLE};
USE WAREHOUSE ${SNOWFLAKE_WAREHOUSE};
USE DATABASE ${SNOWFLAKE_DATABASE};
USE SCHEMA ${SNOWFLAKE_SCHEMA};
"

echo "=== Create stage (if needed) and upload spec"
snowsql ${SNOWSQL_OPTS} -q "
${SNOWSQL_CONTEXT}
CREATE STAGE IF NOT EXISTS ${SPEC_STAGE_NAME};
PUT file://${TMP_SPEC} @${SPEC_STAGE_NAME}/service_spec.yaml AUTO_COMPRESS=FALSE OVERWRITE=TRUE;
"

SERVICE_SQL="
${SNOWSQL_CONTEXT}
CREATE OR REPLACE SERVICE ${SERVICE_NAME}
  IN COMPUTE POOL ${COMPUTE_POOL}
  FROM SPECIFICATION
  FILE='@${SPEC_STAGE_NAME}/service_spec.yaml';
"

if [[ "${APPLY_SERVICE}" == "1" ]]; then
  echo "=== Applying CREATE/REPLACE SERVICE via snowsql"
  snowsql ${SNOWSQL_OPTS} -q "${SERVICE_SQL}"
else
  echo "=== Service DDL (not executed; set APPLY_SERVICE=1 to run):"
  echo "${SERVICE_SQL}"
fi

echo "Done. Verify service status in Snowsight -> Admin -> SPCS Services."

