"""音さがし（audiostage の見本のゲーム）を起動する。

    python -X utf8 main.py
"""
from __future__ import annotations

if __name__ == "__main__":  # devlog
    try:
        import devlog
        devlog.setup('OtoSagashi')
    except Exception:
        pass

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if not getattr(sys, "frozen", False):
    # 土台（audiostage）は、この見本の 1 つ上のフォルダにある
    sys.path.insert(0, str(ROOT.parent))


def main() -> None:
    from audiostage import run
    from oto_sagashi import TITLE, TitleMenu, make_app
    app = make_app(ROOT)
    run(app, TitleMenu(), title=TITLE)


if __name__ == "__main__":
    main()
