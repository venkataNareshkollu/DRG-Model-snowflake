# Snowflake Deployment Assets

This folder keeps Snowflake-specific deployment artifacts for running the EmpowerHealth Streamlit app inside Snowflake using Snowpark Container Services (SPCS). No secrets or data files are stored here.

## Prerequisites
- Snowflake account with Snowpark Container Services enabled and a compute pool.
- Snowflake image repository (e.g., `<database>.<schema>.empowerhealth_repo`).
- Internal stage for normalized tables (e.g., `@empowerhealth_norm_stage/normalized_tables/`).
- Snowflake role/warehouse with permissions to create stages and services.
- Docker/OCI builder locally, access to the Snowflake image registry, and `snowsql` configured.

**Authentication Model**
- Deployment uses local Snowflake CLI (`snowsql`) credentials for push/PUT/DDL.
- Runtime uses Snowflake-managed service identity provided by SPCS.
- Never pass Snowflake usernames/passwords into containers or service specs.

## Stage layout
- Spec stage: `@empowerhealth_spec_stage/service_spec.yaml` (uploaded by the deploy script).
- Data stage: `@empowerhealth_norm_stage/normalized_tables/*` (all required normalized tables).

Example stage prep (Snowsight or snowsql):
```sql
USE ROLE <role>;
USE WAREHOUSE <warehouse>;
USE DATABASE <database>;
USE SCHEMA <schema>;

CREATE STAGE IF NOT EXISTS empowerhealth_spec_stage;
CREATE STAGE IF NOT EXISTS empowerhealth_norm_stage;
-- Replace <abs_path> with your local repo path
PUT file:///<abs_path>/data/normalized_tables/* @empowerhealth_norm_stage/normalized_tables AUTO_COMPRESS=FALSE OVERWRITE=TRUE;
```

## Deploy via helper script
The script builds, tags, pushes, uploads the spec, and emits (or applies) the service DDL.
```bash
ORG=<org> \
ACCOUNT=<account> \
REGION=<region> \
DB=<image_db> \
REPO=<image_repo> \
COMPUTE_POOL=<pool_name> \
SNOWFLAKE_ROLE=<role> \
SNOWFLAKE_WAREHOUSE=<warehouse> \
SNOWFLAKE_DATABASE=<database> \
SNOWFLAKE_SCHEMA=<schema> \
APPLY_SERVICE=1 \   # omit to just print the SQL
snowflake/deploy_container.sh
```
Notes:
- `snowsql` must be authenticated (uses your default profile; override via `SNOWSQL_OPTS` if needed).
- The script renders `service_spec.yaml` with the computed `IMAGE_URL` before uploading to the spec stage.

## Service spec (runtime env)
See `snowflake/service_spec.yaml`. Key values:
- `image`: replaced by the script (or set manually) to the Snowflake registry URL.
- `DATA_STAGE` / `SNOWFLAKE_STAGE_PATH`: stage containing normalized tables.
- `SNOWFLAKE_AUTO_FETCH=1`: app downloads normalized tables at startup if missing in the container.
- Endpoint: port `8501` is exposed as `http` and marked `public: true` (switch to `false` for internal-only).
- Secrets: keep credentials out of the repo; no Snowflake user/password should be supplied to the container.

### Authentication inside the container
- The app relies on Snowflake-managed service identity; do not inject Snowflake usernames/passwords.
- Any additional secrets (e.g., external APIs) must be provided via Snowflake secrets, not baked into the image.

## Runtime data flow
- Container pulls the image from the Snowflake registry when the service starts.
- On startup, the app reads normalized tables from `DATA_STAGE` / `SNOWFLAKE_STAGE_PATH`.
- If `SNOWFLAKE_AUTO_FETCH=1`, missing tables are fetched from the stage into the container filesystem.

## Failure handling and troubleshooting
- SPCS will restart a container on crash; use Snowsight or `SYSTEM$GET_SERVICE_STATUS` to check health.
- Inspect logs with `SYSTEM$GET_SERVICE_LOGS('<service_name>', '<instance_id>', 200)` for recent lines.
- If data fetch fails, confirm stage paths and that `PUT` uploaded all normalized tables.
- If auth fails, verify service identity and SPCS permissions; do not inject user/password into the container.

## Streamlit app in Snowflake (optional)
If you prefer a Snowflake-native Streamlit app, point it to the service endpoint or embed the same code directly. Use Snowflake secrets for any external APIs.

## Notes
- The container expects data from the stage; ensure stage contents match `config.paths.REQUIRED_NORMALIZED_FILES`.
- Do not store credentials or raw PHI/PII in this folder.

## Deployment Checklist
- Compute pool exists and SPCS enabled for the account.
- Image repo exists and credentials allow docker push.
- Spec and data stages exist; normalized tables uploaded.
- `snowsql` configured with role/warehouse/database/schema for PUT + CREATE SERVICE.
- `snowflake/deploy_container.sh` run with correct env values; service shows RUNNING in Snowsight.
- Endpoint/public setting reviewed (public=true by default in spec).

