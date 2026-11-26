"""Check every external connection the project needs, in one go.

Run from the repo root:   uv run python scripts/check_connections.py

Prints PASS/FAIL per check and never prints secrets. Exit code 1 if anything failed.
"""
import base64
import os
import shutil
import subprocess
import sys
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")  # silences the snowflake-connector FutureWarning noise

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ai"))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

results = []


def check(name, fn):
    try:
        detail = fn() or ""
        ok = True
    except Exception as e:  # noqa: BLE001
        detail = f"{type(e).__name__}: " + " ".join(str(e).split())[:200]
        ok = False
    results.append((name, ok))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"\n         {detail}" if detail else ""), flush=True)
    return ok


# ---------------------------------------------------------------- .env
def env_vars():
    missing = [k for k in ("SNOWFLAKE_ACCOUNT", "SNOWFLAKE_USER", "GROQ_API_KEY", "COHERE_API_KEY") if not os.getenv(k)]
    if not (os.getenv("SNOWFLAKE_PRIVATE_KEY_B64") or os.getenv("SNOWFLAKE_PASSWORD")):
        missing.append("SNOWFLAKE_PRIVATE_KEY_B64")
    if missing:
        raise RuntimeError("missing in .env: " + ", ".join(missing))
    acct = os.getenv("SNOWFLAKE_ACCOUNT", "")
    if "snowflakecomputing" in acct or "://" in acct:
        raise RuntimeError("SNOWFLAKE_ACCOUNT must be just ORG-ACCOUNT, without https:// or .snowflakecomputing.com")
    auth = "key-pair" if os.getenv("SNOWFLAKE_PRIVATE_KEY_B64") else "password (fallback)"
    return f"account={acct!r} user={os.getenv('SNOWFLAKE_USER')!r} auth={auth}"


# ---------------------------------------------------------------- Snowflake
def key_parses():
    if not os.getenv("SNOWFLAKE_PRIVATE_KEY_B64"):
        raise RuntimeError("SNOWFLAKE_PRIVATE_KEY_B64 is not set in .env")
    from snowflake_conn import _private_key_der

    return f"private key decodes OK ({len(_private_key_der())} bytes)"


def sf_login():
    from snowflake_conn import connect

    c = connect()
    row = c.cursor().execute("select current_user(), current_role(), current_warehouse()").fetchone()
    c.close()
    return f"user/role/warehouse = {row}"


def sf_login_keyfile():
    import snowflake.connector as sc

    c = sc.connect(
        account=os.getenv("SNOWFLAKE_ACCOUNT"),
        user=os.getenv("SNOWFLAKE_USER"),
        private_key_file=str(Path.home() / ".snowflake" / "snowflake_key.p8"),
    )
    row = c.cursor().execute("select current_user()").fetchone()
    c.close()
    return f"logged in as {row[0]} (so the key + account are fine; the helper is the problem)"


EXPECTED_FOLDERS = {"restaurant", "users", "food", "menu", "orders", "order_items", "reviews"}


def sf_objects():
    from snowflake_conn import connect

    c = connect(role="DBT_ROLE")  # the role dbt and Airflow actually use
    cur = c.cursor()
    tables = [r[1] for r in cur.execute("show tables in schema ZOMATO.RAW").fetchall()]
    stage = cur.execute("list @ZOMATO.RAW.ZOMATO_RAW_STAGE").fetchall()
    c.close()
    folders = set()
    for r in stage:
        parts = r[0].split("/")
        if "raw" in parts and parts.index("raw") + 1 < len(parts) - 1:
            folders.add(parts[parts.index("raw") + 1])
    missing = EXPECTED_FOLDERS - folders
    if missing:
        raise RuntimeError(f"stage is missing folders {sorted(missing)}; found {sorted(folders)}")
    return f"as DBT_ROLE: {len(tables)} RAW tables, stage has all 7 folders"


# ---------------------------------------------------------------- LLM APIs
def groq_ok():
    from groq import Groq

    n = len(Groq(api_key=os.getenv("GROQ_API_KEY")).models.list().data)
    return f"{n} models visible"


def cohere_ok():
    import cohere

    r = cohere.ClientV2(api_key=os.getenv("COHERE_API_KEY")).embed(
        texts=["ping"], model="embed-english-v3.0", input_type="search_document", embedding_types=["float"]
    )
    return f"embedding dimension = {len(r.embeddings.float_[0])}"


# ---------------------------------------------------------------- dbt / Docker
def dbt_ok():
    b64 = os.getenv("SNOWFLAKE_PRIVATE_KEY_B64")
    if not b64:
        raise RuntimeError("needs SNOWFLAKE_PRIVATE_KEY_B64")
    env = dict(os.environ, SNOWFLAKE_PRIVATE_KEY=base64.b64decode(b64).decode())
    dbt = Path(sys.executable).parent / "dbt"
    p = subprocess.run(
        [str(dbt) if dbt.exists() else "dbt", "debug", "--project-dir", str(ROOT / "zomato"), "--profiles-dir", str(ROOT / "zomato")],
        env=env, capture_output=True, text=True, timeout=180,
    )
    out = p.stdout + p.stderr
    if p.returncode != 0 or "All checks passed" not in out:
        # Drop connector warning noise (e.g. "UserWarning: Unknown parameter 'reuse_connections'")
        lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
        lines = [ln for ln in lines if "Warning" not in ln and "warnings.warn" not in ln and "result = func(" not in ln]
        bad = [ln for ln in lines if any(w in ln.lower() for w in ("error", "fail", "not found", "invalid", "[error]"))]
        raise RuntimeError(" | ".join((bad or lines)[-3:]))
    return "dbt debug: all checks passed"


def docker_ok():
    if not shutil.which("docker"):
        raise RuntimeError("docker is not installed or not on PATH")
    p = subprocess.run(["docker", "compose", "config", "-q"], cwd=ROOT, capture_output=True, text=True)
    if p.returncode != 0:
        lines = [ln for ln in p.stderr.strip().splitlines() if ln.strip()]
        raise RuntimeError(lines[-1] if lines else "docker compose config failed")
    return "docker-compose.yml is valid and .env is complete"


# ---------------------------------------------------------------- run
if __name__ == "__main__":
    print(f"Checking connections for {ROOT}\n")
    check(".env variables", env_vars)
    check("Snowflake private key decodes", key_parses)
    login_ok = check("Snowflake login (via ai/snowflake_conn.py)", sf_login)
    if not login_ok and (Path.home() / ".snowflake" / "snowflake_key.p8").exists():
        check("  diagnostic: login with the key file directly", sf_login_keyfile)
    check("Snowflake objects + S3 stage (as DBT_ROLE)", sf_objects)
    check("Groq API", groq_ok)
    check("Cohere API", cohere_ok)
    check("dbt debug", dbt_ok)
    check("Docker compose config", docker_ok)

    passed = sum(ok for _, ok in results)
    print(f"\n{passed}/{len(results)} checks passed")
    sys.exit(0 if passed == len(results) else 1)
