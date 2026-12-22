# -*- coding: utf-8 -*-
"""把 extension/ 打包成可分发 zip：dist/ai-law-check-v<version>.zip"""
import json
import sys
import zipfile
from pathlib import Path

BASE = Path(__file__).resolve().parent
EXT = BASE / "extension"
DIST = BASE / "dist"


def main() -> None:
    manifest = json.loads((EXT / "manifest.json").read_text(encoding="utf-8"))
    version = manifest.get("version", "0.0.0")
    DIST.mkdir(parents=True, exist_ok=True)
    out = DIST / f"ai-law-check-v{version}.zip"
    files = sorted(p for p in EXT.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for p in files:
            z.write(p, p.relative_to(EXT).as_posix())
    print(json.dumps({"ok": True, "zip": str(out), "version": version, "files": len(files),
                      "size": out.stat().st_size}, ensure_ascii=False))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
