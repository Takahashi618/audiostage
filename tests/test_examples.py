"""README の最初のゲーム（examples/bell.py）が、書いてあるとおりに動くか。"""
from __future__ import annotations

import importlib.util
from pathlib import Path

from audiostage.testing import make_app, press

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "bell.py"


def load():
    spec = importlib.util.spec_from_file_location("bell_example", EXAMPLE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_bell_rings_on_the_right(tmp_path):
    bell = load()
    app = make_app(tmp_path, factory=bell.make_app)
    app.start(bell.Room())
    assert app.speech.log[-1].text == "部屋"
    r = press(app, "space")
    assert r.last.text == "鳴らしました" and r.last.sounds == ["bell"]
    play = [c for c in app.audio.backend.calls if c[0] == "play"][-1]
    assert play[2]["position"] == (2.0, 0.0, 0.0)
    assert press(app, "f1").last.text.startswith("部屋。ベルのある部屋です。スペースで鳴らします")
    press(app, "escape", "escape")
    assert not app.running
    app.close()


def test_bell_sound_shape():
    bell = load()
    wave = bell.bell(48000)
    assert wave.dtype.name == "float32" and wave.ndim == 1 and len(wave) == 38400
    assert 0.1 < abs(wave).max() < 1.0
