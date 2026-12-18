"""Keep one short-lived, local preview per project. Never trust a project-supplied receipt."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile, gettempdir
import time

ROOT = Path(__file__).resolve().parents[1]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def fingerprint(path, inputs, outputs):
    # The image, templates and QA scripts matter even if the traveller JSON is identical.
    files = [p for d in ("scripts", "assets", "references") for p in sorted((ROOT/d).iterdir())
             if p.is_file() and p.suffix in {".py",".js",".cjs",".html",".css",".json"}]
    signature = [str(path), [p.name for p in outputs], os.getenv("CHROME_PATH"),
                 [digest(b) if b is not None else None for b in inputs],
                 [(p.name,digest(p.read_bytes())) for p in files]]
    return digest(json.dumps(signature).encode())


def location(path):
    return Path(gettempdir())/("guide-preview-"+digest(str(path).encode())+".json")


def discard(path):
    file = location(path)
    if file.is_file() and not file.is_symlink() and file.stat().st_uid == os.getuid():
        file.unlink()


def save(path, key, contents):
    file = location(path)
    body = json.dumps(contents,ensure_ascii=False)
    bundle = dict(key=key, checksum=digest(body.encode()), body=body)
    with NamedTemporaryFile(mode="w", dir=file.parent, delete=False, encoding="utf-8") as tmp:
        json.dump(bundle,tmp,ensure_ascii=False)
    try:
        Path(tmp.name).replace(file)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def load(path, key, count):
    file = location(path)
    try:
        if file.is_symlink() or not file.is_file():
            return None
        st = file.stat()
        if st.st_uid != os.getuid() or st.st_mode & 0o077 or st.st_size > 80*1024*1024:
            return None
        if not 0 <= time.time()-st.st_mtime <= 1800:
            discard(path)
            return None
        data = json.loads(file.read_text(encoding="utf-8"))
        if data["key"] != key or digest(data["body"].encode()) != data["checksum"]:
            return None
        contents = json.loads(data["body"])
        if isinstance(contents,list) and len(contents)==count and all(isinstance(x,str) for x in contents):
            return contents
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        pass
    return None
