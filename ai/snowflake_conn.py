"""Shared Snowflake connection for the ai/ scripts.

Prefers key-pair auth (SNOWFLAKE_PRIVATE_KEY_B64 = base64 of the unencrypted PKCS#8 PEM key,
single line). Falls back to SNOWFLAKE_PASSWORD only if no key is set.
"""
import base64
import os

import snowflake.connector
from cryptography.hazmat.primitives import serialization


def _env(name):
    """Read an env var and strip stray whitespace, CR/LF (Windows line endings) and wrapping quotes.

    Snowflake puts warehouse/database/schema into the login URL's query string, so a trailing
    '\\r' or space from .env makes the request malformed -> '400 Bad Request, body length 0'.
    """
    val = os.getenv(name)
    if val is None:
        return None
    val = val.strip().strip("'\"").strip()
    return val or None


def _private_key_der():
    b64 = _env("SNOWFLAKE_PRIVATE_KEY_B64")
    if not b64:
        return None
    key = serialization.load_pem_private_key(base64.b64decode(b64), password=None)
    return key.private_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )


def connect(**overrides):
    """Open a Snowflake connection from env vars; keyword args override (e.g. schema=, role=)."""
    params = {
        "account": _env("SNOWFLAKE_ACCOUNT"),
        "user": _env("SNOWFLAKE_USER"),
        "warehouse": _env("SNOWFLAKE_WAREHOUSE"),
        "database": _env("SNOWFLAKE_DATABASE"),
        "schema": _env("SNOWFLAKE_SCHEMA"),
    }
    params.update(overrides)
    params = {k: v for k, v in params.items() if v is not None}

    der = _private_key_der()
    if der:
        params["private_key"] = der
    else:
        params["password"] = _env("SNOWFLAKE_PASSWORD")
    return snowflake.connector.connect(**params)
