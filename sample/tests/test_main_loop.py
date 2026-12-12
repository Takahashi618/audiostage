"""本物の起動の流れ: pygame のループ（ダミーの映像）と、無音の audiospace（本物）で、タイトルから遊び始める。"""
from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

pygame = pytest.importorskip("pygame")

from audiostage.audio import import_audiospace  # noqa: E402
from audiostage.pygame_app import PygameRunner  # noqa: E402
from audiostage.speaker import NullSpeaker  # noqa: E402
from oto_sagashi import TITLE, TitleMenu, make_app  # noqa: E402
from oto_sagashi.game import Field  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]

try:
    import_audiospace()
    HAS_AUDIOSPACE = True
except ImportError:
    HAS_AUDIOSPACE = False

pytestmark = pytest.mark.skipif(
    os.environ.get("SDL_VIDEODRIVER") != "dummy" or os.environ.get("AUDIOSPACE_SILENT") != "1",
    reason="窓も音も出さないときだけ走らせる")


def key(k):
    return pygame.event.Event(pygame.KEYDOWN, key=k, mod=0, unicode="", scancode=0)


class PostingTitle(TitleMenu):
    """最初に開いたときだけ、キーを積み、3 秒後に QUIT を積む。"""

    posted = False

    def on_enter(self):
        super().on_enter()
        if not PostingTitle.posted:
            PostingTitle.posted = True
            for e in (key(pygame.K_RETURN), key(pygame.K_SPACE)):
                pygame.event.post(e)
            pygame.time.set_timer(pygame.QUIT, 3000, 1)


@pytest.mark.skipif(not HAS_AUDIOSPACE, reason="audiospace が見つからない")
def test_start_and_play_with_real_audio():
    app = make_app(ROOT, seed=2)                 # 本物の読み上げ（無音）と、本物の audiospace（無音）
    assert isinstance(app.speaker._backend, NullSpeaker)
    started = time.monotonic()
    PygameRunner(app, title=TITLE).run(PostingTitle())
    assert time.monotonic() - started < 20
    assert app.audio.failed is None
    texts = [s.text for s in app.speech.log]
    assert texts[0] == "音さがし。目印の音を探して歩くゲームです。はじめから、5 件中 1 件目"
    assert texts[1].startswith("広場。目印の音を 5 つ探します")
    assert texts[2].endswith("メートル")                     # スペースで探った
    assert texts[-1] == "終わります"
    field = app.top
    assert isinstance(field, Field) and field.beacon is not None   # 音が開いた後に、目印が鳴り始めた
    assert app.data_dir != ROOT / "data"                          # 本物のデータには書かない


def test_main_module_imports():
    import importlib.util
    spec = importlib.util.spec_from_file_location("oto_main", ROOT / "main.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert callable(module.main)
