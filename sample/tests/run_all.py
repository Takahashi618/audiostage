"""音さがしのテストをまとめて走らせる。

    python -X utf8 tests\\run_all.py              全部
    python -X utf8 tests\\run_all.py field        名前に field を含むものだけ
    python -X utf8 tests\\run_all.py --with-sound 音と読み上げを出したまま

本物のデータ（sample/data。ソースから遊んだときの設定とセーブ）が、テストの前後で変わっていないかも確かめる。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))

from audiostage.run_tests import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(root=ROOT, protect=[ROOT / "data"]))
