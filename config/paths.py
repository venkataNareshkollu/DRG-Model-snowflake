import os
import sys
from pathlib import Path
from typing import List, Dict, Any, Optional

_SESSION_CACHE: Optional[Any] = None
_WARNED_RUNTIME_CREDS = False

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("DATA_DIR_OVERRIDE", ROOT_DIR / "data"))
NORMALIZED_TABLES_DIR = DATA_DIR / "normalized_tables"
RAW_CMS_DIR = DATA_DIR / "raw_cms_txt"

REQUIRED_FILES = [
    NORMALIZED_TABLES_DIR / "dx_to_mdc.csv",
    NORMALIZED_TABLES_DIR / "drg_definitions.csv",
    NORMALIZED_TABLES_DIR / "procedure_to_drg_family.csv",
    NORMALIZED_TABLES_DIR / "surgical_hierarchy.csv",
    NORMALIZED_TABLES_DIR / "pre_mdc_rules.csv",
    NORMALIZED_TABLES_DIR / "mcc_list.csv",
    NORMALIZED_TABLES_DIR / "cc_list.csv",
    NORMALIZED_TABLES_DIR / "cc_exclusion.csv",
    NORMALIZED_TABLES_DIR / "or_procedure_codes.csv",
    NORMALIZED_TABLES_DIR / "medical_dx_to_drg_family.csv",
]


def _snowflake_session_from_env():
    global _SESSION_CACHE
    if _SESSION_CACHE is not None:
        return _SESSION_CACHE
    # Lazy import to avoid hard dependency when running outside Snowflake
    from snowflake.snowpark import Session

    configs: Dict[str, str] = {}
    for key in [
        "SNOWFLAKE_ACCOUNT",
        "SNOWFLAKE_USER",
        "SNOWFLAKE_PASSWORD",
        "SNOWFLAKE_ROLE",
        "SNOWFLAKE_WAREHOUSE",
        "SNOWFLAKE_DATABASE",
        "SNOWFLAKE_SCHEMA",
        "SNOWFLAKE_REGION",
        "SNOWFLAKE_HOST",
    ]:
        val = os.getenv(key)
        if val:
            configs[key.replace("SNOWFLAKE_", "").lower()] = val
    if "account" not in configs or "user" not in configs:
        raise ValueError("Snowflake credentials are not fully set in environment variables.")

    _SESSION_CACHE = Session.builder.configs(configs).create()
    return _SESSION_CACHE


def _warn_if_runtime_creds():
    """Warn if user/password are present in the container env (misconfiguration)."""
    global _WARNED_RUNTIME_CREDS
    if _WARNED_RUNTIME_CREDS:
        return
    present = [key for key in ("SNOWFLAKE_USER", "SNOWFLAKE_PASSWORD") if os.getenv(key)]
    if present:
        joined = ", ".join(present)
        print(f"WARNING: Unexpected Snowflake credentials found in container env: {joined}. "
              f"SPCS managed identity should be used; remove inline credentials.",
              file=sys.stderr)
        _WARNED_RUNTIME_CREDS = True


def _fetch_stage_files(stage_path: str, target_dir: Path) -> None:
    """
    Download normalized tables from a Snowflake stage to the local target directory.
    Expects authentication via environment variables and a stage path like @stage/normalized_tables
    """
    target_dir.mkdir(parents=True, exist_ok=True)
    session = _snowflake_session_from_env()
    session.file.get(stage_path, str(target_dir))


def ensure_required_files():
    _warn_if_runtime_creds()
    missing = [p for p in REQUIRED_FILES if not p.exists()]
    if not missing:
        return

    stage_path = os.getenv("SNOWFLAKE_STAGE_PATH")
    auto_fetch = os.getenv("SNOWFLAKE_AUTO_FETCH", "0") == "1"
    if stage_path and auto_fetch:
        _fetch_stage_files(stage_path=stage_path, target_dir=NORMALIZED_TABLES_DIR)
        missing = [p for p in REQUIRED_FILES if not p.exists()]

    if missing:
        missing_str = ", ".join(str(p) for p in missing)
        hint = (
            " Set SNOWFLAKE_STAGE_PATH and SNOWFLAKE_AUTO_FETCH=1 to auto-download from a stage."
            if stage_path
            else " Ensure normalized_tables are present or configure SNOWFLAKE_STAGE_PATH + SNOWFLAKE_AUTO_FETCH=1."
        )
        raise FileNotFoundError(f"Missing required file(s): {missing_str}.{hint}")


