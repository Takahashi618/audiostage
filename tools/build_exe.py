"""exe を作る（雛形）。ゲームの tools フォルダへ写し、NAME などを書き換えて使う。

    python -X utf8 tools\\build_exe.py            作る
    python -X utf8 tools\\build_exe.py --clean    前の成果物を消してから作る

できる物: dist\\<NAME>_v<VERSION>\\<NAME>_v<VERSION>.exe と、はじめにお読みください.txt
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# 土台（audiostage）を入れていなければ、隣に取り出した audiostage のフォルダから読む
KIT = ROOT.parent / "audiostage"
for p in (ROOT, KIT):
    if (p / "audiostage" / "__init__.py").exists() and str(p) not in sys.path:
        sys.path.insert(0, str(p))

from audiostage.build import BuildSpec, build  # noqa: E402

# --- ゲームごとに書き換える ---
NAME = "SampleGame"
VERSION = "0.1.0"
ENTRY = "main.py"
DATA = ["assets"]
README = [
    "音だけで遊ぶゲームです。ヘッドホンで遊んでください。",
]
#: 終わりに置く文（作った人、作り方、素材の表示など）
CREDITS: list[str] = []
# ---

if __name__ == "__main__":
    sys.exit(build(BuildSpec(root=ROOT, name=NAME, version=VERSION, entry=ENTRY, data=DATA, readme=README,
                             credits=CREDITS),
                   clean="--clean" in sys.argv[1:]))
