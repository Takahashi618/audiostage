"""土台のテストをまとめて走らせる。

    python -X utf8 tests\\run_all.py              全部
    python -X utf8 tests\\run_all.py menu app     名前に menu か app を含むものだけ
    python -X utf8 tests\\run_all.py --with-sound 音と読み上げを出したまま

土台そのものには本物のデータが無いので、守るフォルダは無い。ゲームでは protect にデータのフォルダを渡す。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from audiostage.run_tests import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(root=ROOT))
