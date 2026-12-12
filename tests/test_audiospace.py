"""本物の audiospace を、無音のモード（AUDIOSPACE_SILENT=1）で開いて 1 通り使う。

audiospace が見つからない所では飛ばす。
"""
from __future__ import annotations

import os

import pytest

from audiostage.audio import Audio, AudiospaceBackend, import_audiospace

try:
    import_audiospace()
    FOUND = True
except ImportError:
    FOUND = False

pytestmark = [
    pytest.mark.skipif(not FOUND, reason="audiospace が見つからない"),
    pytest.mark.skipif(os.environ.get("AUDIOSPACE_SILENT") != "1", reason="無音のときだけ走らせる"),
]


def test_open_play_duck_close():
    backend = AudiospaceBackend()
    audio = Audio(backend=backend, categories=["voice"])
    assert backend.wait(60), "audiospace を開くのに 60 秒より長くかかった"
    assert backend.failed is None, backend.failed
    audio.update()
    assert audio.ready and backend.sample_rate > 0
    audio.set_volume("master", 80)
    audio.set_volume("bgm", 50)
    assert audio.play_ui("ui_move") is not None
    assert audio.play("ui_confirm", "se", position=(2.0, 0.0, 0.0)) is not None
    assert audio.play("ui_open", "voice") is not None
    audio.add_sound("beep", lambda rate: __import__("numpy").zeros(rate // 5, dtype="float32") + 0.1)
    h = audio.play("beep", "se", position=(0.0, 3.0, 0.0), loop=True)
    assert h is not None
    audio.move(h, (2.0, 2.0, 0.0))
    audio.set_gain(h, 0.3, ramp_ms=50)
    audio.set_listener((1.0, 0.0, 0.0), 45)
    assert backend.player.engine.get_source(h).position == (2.0, 2.0, 0.0)
    assert backend.player.engine.listener.yaw_deg == 45.0
    audio.stop(h)
    audio.play_bgm("ui_sample", fade_ms=100)
    audio.play_ambient("ui_save", fade_ms=0)
    audio.set_ducked(True)
    audio.set_ducked(False)
    audio.set_duck_db(0)
    audio.set_duck_db(-18)
    audio.play_bgm("ui_open")
    audio.stop_bgm(0)
    audio.stop_ambient(0)
    assert not any(p.dropped for p in audio.played)
    audio.close()
