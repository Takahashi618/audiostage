"""土台が持つ合成の操作音。ゲームの assets/sounds に同じ名前のファイルがあれば、そちらを使う。

どれも短く、立ち上がりと終わりを丸めてある（プツッと鳴らないように）。
"""
from __future__ import annotations

import numpy as np

#: 合成できる名前
NAMES = ("ui_move", "ui_confirm", "ui_cancel", "ui_open", "ui_edge", "ui_error", "ui_sample", "ui_save")


def _tone(rate: int, freq: float, seconds: float, level: float = 0.3, shape: str = "sine") -> np.ndarray:
    n = max(1, int(rate * seconds))
    t = np.arange(n, dtype=np.float64) / rate
    if shape == "square":
        wave = np.sign(np.sin(2 * np.pi * freq * t)) * 0.6
    else:
        wave = np.sin(2 * np.pi * freq * t)
    fade = min(n // 2, int(rate * 0.008))
    env = np.ones(n)
    if fade > 0:
        ramp = np.linspace(0.0, 1.0, fade)
        env[:fade] = ramp
        env[-fade:] = ramp[::-1]
    # 後ろへ向けて少しずつ弱める（余韻）
    env *= np.linspace(1.0, 0.6, n)
    return (wave * env * level).astype(np.float32)


def _join(*parts: np.ndarray) -> np.ndarray:
    return np.concatenate(parts).astype(np.float32)


def synth(name: str, rate: int) -> np.ndarray | None:
    """名前の音を作る（モノラル、float32）。知らない名前は None。"""
    if name == "ui_move":
        return _tone(rate, 660, 0.045, 0.22)
    if name == "ui_confirm":
        return _join(_tone(rate, 660, 0.05, 0.25), _tone(rate, 990, 0.07, 0.25))
    if name == "ui_cancel":
        return _join(_tone(rate, 660, 0.05, 0.25), _tone(rate, 440, 0.07, 0.25))
    if name == "ui_open":
        return _join(_tone(rate, 523, 0.04, 0.22), _tone(rate, 659, 0.04, 0.22), _tone(rate, 784, 0.06, 0.22))
    if name == "ui_edge":
        return _tone(rate, 220, 0.08, 0.3)
    if name == "ui_error":
        return _tone(rate, 160, 0.16, 0.25, "square")
    if name == "ui_sample":
        return _tone(rate, 440, 0.35, 0.3)
    if name == "ui_save":
        return _join(_tone(rate, 784, 0.05, 0.2), _tone(rate, 1047, 0.09, 0.2))
    return None
