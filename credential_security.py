"""Credential handling. No persistent secret storage by default."""
import getpass
import os
import re
import sys
import warnings
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener

PLACEHOLDERS = {"PASTE_YOUR_KEY_HERE", "PASTE_YOUR_GEMINI_KEY_HERE", "PASTE_YOUR_RELAY_SECRET_HERE"}

def parse_keys(values):
    result = []
    for value in values:
        for key in re.split(r"[,\s]+", value.strip()):
            if key and key not in PLACEHOLDERS and key not in result:
                result.append(key)
    return result

def load_api_keys(env=None, keyfile=None):
    env = os.environ if env is None else env
    values = [env.get(k, "") for k in ("GEMINI_API_KEYS", "GEMINI_API_KEY", "GOOGLE_API_KEY")]
    # Explicit compatibility opt-in only.
    if env.get("ALLOW_PLAINTEXT_KEYS") == "1" and keyfile is not None:
        path = Path(keyfile)
        if path.is_file():
            warnings.warn("Reading legacy plaintext keys.txt; migrate to a masked session prompt.", stacklevel=2)
            values.extend(line.strip() for line in path.read_text(encoding="utf-8").splitlines()
                          if line.strip() and not line.strip().startswith("#"))
    return parse_keys(values)

def prompt_secret(prompt):
    # getpass can fall back to echoed input; fail closed if it cannot mask.
    if not sys.stdin.isatty():
        return ""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            value = getpass.getpass(prompt).strip()
    except (getpass.GetPassWarning, EOFError, KeyboardInterrupt):
        return ""
    return value if value not in PLACEHOLDERS else ""

def validate_relay_url(url):
    try:
        parts = urlsplit(url)
        valid = (parts.scheme == "https" and parts.hostname and parts.username is None
                 and parts.password is None and not parts.query and not parts.fragment
                 and parts.netloc and not any(c.isspace() for c in url))
        _ = parts.port
    except ValueError:
        valid = False
    if not valid:
        raise ValueError("RELAY_URL must be an HTTPS endpoint without credentials, query, or fragment.")
    return url

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Never forward secret headers or request bodies through relay redirects.
        return None

def relay_opener():
    return build_opener(NoRedirect())
