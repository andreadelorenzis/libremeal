"""Checks the interface translations: every t("…") / tn(n, "…", "…") key in web/nx must have an English entry in en.js.

    python scripts/i18n_check.py            # lists missing and unused keys, exit 1 if any is missing
    python scripts/i18n_check.py --json     # missing keys as a JSON object, ready to fill in
"""
import json
import re
import sys
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent / "server" / "web" / "nx"
STR = r'"((?:[^"\\]|\\.)*)"'
CALL_T = re.compile(r'\b(?:t|tx)\(\s*' + STR)
CALL_TN = re.compile(r'\btn\([^,]+,\s*' + STR + r'\s*,\s*' + STR)
DL = re.compile(r'DL_TEXT = \{([^}]*)\}')
ENTRY = re.compile(STR + r'\s*:\s*' + STR)


def unescape(s: str) -> str:
    return json.loads(f'"{s}"')


def keys() -> dict[str, str]:
    found: dict[str, str] = {}
    for f in sorted(WEB.rglob("*.js")):
        if "vendor" in f.parts or f.name in ("en.js", "i18n.js"):
            continue
        src = f.read_text(encoding="utf-8")
        for m in CALL_T.finditer(src):
            found.setdefault(unescape(m.group(1)), f.name)
        for m in CALL_TN.finditer(src):
            for g in m.groups():
                found.setdefault(unescape(g), f.name)
        for block in DL.findall(src):         # values passed to t() through a lookup table
            for v in re.findall(r':\s*' + STR, block):
                found.setdefault(unescape(v), f.name)
    return found


def english() -> dict[str, str]:
    path = WEB / "en.js"
    if not path.exists():
        return {}
    return {unescape(k): unescape(v) for k, v in ENTRY.findall(path.read_text(encoding="utf-8"))}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    k, en = keys(), english()
    missing = {key: f for key, f in k.items() if key not in en}
    unused = [key for key in en if key not in k]
    if "--json" in sys.argv:
        print(json.dumps({key: "" for key in missing}, ensure_ascii=False, indent=1))
        return
    for key, f in missing.items():
        print(f"missing  {f}: {key}")
    for key in unused:
        print(f"unused   {key}")
    print(f"{len(k)} keys, {len(missing)} missing, {len(unused)} unused")
    sys.exit(1 if missing else 0)


if __name__ == "__main__":
    main()
