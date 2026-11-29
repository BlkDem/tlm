"""Ключи API: `python -m app.keys new <имя> [rpm]` — печатает ключ (показывается один раз) и строки для keys.toml."""

import hashlib
import secrets
import sys


def main() -> None:
    if len(sys.argv) < 3 or sys.argv[1] != "new":
        raise SystemExit("usage: python -m app.keys new <name> [rpm]")
    name = sys.argv[2]
    rpm = int(sys.argv[3]) if len(sys.argv) > 3 else 60
    key = "tlm_" + secrets.token_urlsafe(24)
    print(f"key: {key}\n\n[keys.{name}]\nsha256 = \"{hashlib.sha256(key.encode()).hexdigest()}\"\nrpm = {rpm}")


if __name__ == "__main__":
    main()
