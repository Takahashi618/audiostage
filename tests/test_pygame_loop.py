"""本物の pygame のループ（ダミーの映像で）。キーを積んでから回し、最後の QUIT で終わる。"""
from __future__ import annotations

import os
import time

import pytest

pygame = pytest.importorskip("pygame")

from audiostage import Menu, MenuItem  # noqa: E402
from audiostage.pygame_app import REPEAT_DELAY, PygameRunner  # noqa: E402
from audiostage.testing import make_app  # noqa: E402

pytestmark = pytest.mark.skipif(os.environ.get("SDL_VIDEODRIVER") != "dummy",
                                reason="窓を出さないダミーの映像のときだけ走らせる")


def key(k, mod=0, kind=None):
    return pygame.event.Event(kind or pygame.KEYDOWN, key=k, mod=mod, unicode="", scancode=0)


class Posting(Menu):
    """入ったときに、キーの出来事を積む（窓ができた後でないと積めないため）。"""

    def __init__(self, events):
        super().__init__("タイトル", [MenuItem("a", "はじめから"), MenuItem("b", "設定")])
        self.events = events

    def on_enter(self):
        super().on_enter()
        for e in self.events:
            pygame.event.post(e)


def test_loop_reads_keys_and_quits(tmp_path):
    app = make_app(tmp_path)
    events = [key(pygame.K_DOWN), key(pygame.K_DOWN, kind=pygame.KEYUP),
              key(pygame.K_F2, mod=pygame.KMOD_LSHIFT), key(pygame.K_F3),
              pygame.event.Event(pygame.QUIT)]
    started = time.monotonic()
    PygameRunner(app).run(Posting(events))
    texts = [s.text for s in app.speech.log]
    assert texts == ["タイトル。はじめから、2 件中 1 件目", "設定", "タイトル。はじめから、2 件中 1 件目",
                     "タイトル。設定、2 件中 2 件目", "終わります"]
    assert not app.running
    assert app.audio.backend.calls[-1][0] == "close"
    assert time.monotonic() - started < 10
    assert not pygame.display.get_init()


def test_escape_twice_quits(tmp_path):
    app = make_app(tmp_path)
    PygameRunner(app).run(Posting([key(pygame.K_ESCAPE), key(pygame.K_ESCAPE)]))
    assert [s.text for s in app.speech.log][-2:] == ["もう一度 エスケープで終わります", "終わります"]


def test_held_key_repeats_and_focus_loss_releases(tmp_path):
    app = make_app(tmp_path)
    runner = PygameRunner(app)
    runner.pygame = pygame
    pygame.display.init()
    try:
        pygame.display.set_mode((100, 100))
        app.start(Menu("m", [MenuItem(str(i), f"項目{i}") for i in range(5)]))
        runner.dispatch(key(pygame.K_DOWN))
        assert "down" in app.held_keys and app.is_held("down")
        now = time.monotonic()
        runner._repeat(now)                                   # まだ待つ
        runner._repeat(now + REPEAT_DELAY + 0.01)             # くり返し 1 回目
        runner._repeat(now + REPEAT_DELAY + 0.2)              # 2 回目
        assert [s.text for s in app.speech.log[-3:]] == ["項目1", "項目2", "項目3"]
        runner.dispatch(pygame.event.Event(pygame.WINDOWFOCUSLOST))
        assert app.held_keys == set()
        runner._repeat(now + 5)
        assert app.speech.log[-1].text == "項目3"              # 離したことになり、もう進まない
        runner.dispatch(key(pygame.K_F1))
        runner._repeat(now + 10)                               # F1 はくり返さない
        assert app.speech.log[-1].text.startswith("m。上と下で選び")
    finally:
        pygame.display.quit()
