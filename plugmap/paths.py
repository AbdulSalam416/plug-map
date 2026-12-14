"""Filesystem layout and small shared helpers."""
import os
import re

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.path.join(ROOT, "config", "categories.yml")
VOCAB_DIR = os.path.join(ROOT, "vocab")
PROPOSALS = os.path.join(VOCAB_DIR, "proposals.yml")
DATA_DIR = os.path.join(ROOT, "data")
CLAIMS_DIR = os.path.join(DATA_DIR, "claims")
TOOLS_DIR = os.path.join(DATA_DIR, "tools")
# Every dependency each tool declares, and the links between tools they make.
DEPS_DIR = os.path.join(DATA_DIR, "deps")
DEPLINKS = os.path.join(DATA_DIR, "deplinks.json")
# When each category was last mapped (its repositories read): {slug: "YYYY-MM-DD"}.
SNAPSHOTS = os.path.join(DATA_DIR, "snapshots.json")
SITE_DATA = os.path.join(ROOT, "site", "data")
# Cloned repositories and the catalog checkout. Large, never committed.
CACHE = os.environ.get("PLUGMAP_CACHE", os.path.join(ROOT, "cache"))


def slugify(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def load_config():
    with open(CONFIG, encoding="utf-8") as f:
        return yaml.safe_load(f)


def project_repo(cfg=None):
    """Plug Map's own repository URL (`repo:` in config/categories.yml), or None when unset.

    The site uses it to link to issue forms, so it must be an https URL; a trailing slash or
    `.git` is dropped so `<repo>/issues/new` works."""
    url = ((cfg if cfg is not None else load_config()).get("repo") or "").strip()
    if not url:
        return None
    if not url.startswith("https://"):
        raise SystemExit(f'config/categories.yml: repo must be an https URL, got "{url}"')
    url = url.rstrip("/")
    return url[:-4] if url.endswith(".git") else url


def category_entry(name):
    for c in load_config()["categories"]:
        if c["name"].lower() == name.lower():
            return c
    known = ", ".join(c["name"] for c in load_config()["categories"])
    raise SystemExit(f'Unknown category "{name}". Known: {known}')


def load_dotenv():
    """Read KEY=value lines from .env into os.environ (without overriding existing values)."""
    path = os.path.join(ROOT, ".env")
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
