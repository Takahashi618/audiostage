"""音さがしの exe を作る（土台の雛形 tools/build_exe.py を写したもの）。

    python -X utf8 tools\\build_exe.py            作る
    python -X utf8 tools\\build_exe.py --clean    前の成果物を消してから作る

できる物: dist\\OtoSagashi_v<VERSION>\\OtoSagashi_v<VERSION>.exe と、はじめにお読みください.txt
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# 土台（audiostage）は、この見本の 1 つ上のフォルダにある
for p in (ROOT, ROOT.parent):
    if (p / "audiostage" / "__init__.py").exists() and str(p) not in sys.path:
        sys.path.insert(0, str(p))
sys.path.insert(0, str(ROOT))

from audiostage.build import BuildSpec, build  # noqa: E402
from audiostage.i18n import text, tr  # noqa: E402
from oto_sagashi import __version__  # noqa: E402
from oto_sagashi.game import HOW_TO_PLAY  # noqa: E402

NAME = "OtoSagashi"
VERSION = __version__
ENTRY = "main.py"
DATA: list[str] = []            # 音はどれも合成するので、同梱する素材は無い
# 説明書きの言語は、作る PC の言語（環境変数 AUDIOSTAGE_LANG で ja か en に決められる）
README = [
    tr("音さがし: 広場のどこかで鳴っている目印の音を、歩いて探すゲームです。",
       "Sound Seeker: walk around a square to find a beacon sounding somewhere in it."),
    tr("ヘッドホンで遊んでください（音の方向で目印の場所を探します）。",
       "Please play with headphones (you find the beacon by the direction of its sound)."),
    "",
    *(text(line) for line in HOW_TO_PLAY),
    "",
    tr("うまく動かないときの記録は、%LOCALAPPDATA%\\OtoSagashi\\logs にあります。",
       "If something goes wrong, the logs are in %LOCALAPPDATA%\\OtoSagashi\\logs."),
]
CREDITS = [
    tr("このゲームのコードは、AI（Anthropic の Claude）が書きました。音はどれもコードで合成しています。",
       "The code of this game was written by an AI (Anthropic's Claude). All sounds are synthesized in code."),
]

if __name__ == "__main__":
    sys.exit(build(BuildSpec(root=ROOT, name=NAME, version=VERSION, entry=ENTRY, data=DATA, readme=README,
                             credits=CREDITS),
                   clean="--clean" in sys.argv[1:]))
