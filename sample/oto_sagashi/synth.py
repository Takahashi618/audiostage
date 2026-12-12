"""音さがしの音。どれもここで合成する（素材のファイルを使わない）。

どの関数も、周波数を受け取ってモノラルの float32 の配列を返す（Audio.add_sound に渡す形）。
"""
from __future__ import annotations

import numpy as np


def _env(n: int, rate: float, attack: float = 0.004, decay: float = 0.0) -> np.ndarray:
    """立ち上がりを丸め、decay 秒で弱まり、終わりを丸める包絡。"""
    env = np.ones(n)
    a = min(n // 2, max(1, int(rate * attack)))
    env[:a] = np.linspace(0.0, 1.0, a)
    if decay > 0:
        t = np.arange(n) / rate
        env *= np.exp(-t / decay)
    r = min(n // 2, max(1, int(rate * 0.006)))
    env[-r:] *= np.linspace(1.0, 0.0, r)
    return env


def _bright(rate: int, freq: float, seconds: float, decay: float) -> np.ndarray:
    """倍音の多い音（純音より方向が分かりやすい）。"""
    n = int(rate * seconds)
    t = np.arange(n) / rate
    wave = sum(np.sin(2 * np.pi * freq * k * t) / k for k in range(1, 7))
    return wave * _env(n, rate, decay=decay)


def beacon(rate: int) -> np.ndarray:
    """目印。高さの違う 2 つの音と、短い雑音の立ち上がり。1 秒でくり返す（前後は無音なので、つなぎ目が鳴らない）。"""
    out = np.zeros(rate, dtype=np.float64)
    rng = np.random.default_rng(7)
    for start, freq in ((0.0, 880.0), (0.16, 1320.0)):
        tone = _bright(rate, freq, 0.14, decay=0.05)
        click_n = int(rate * 0.006)
        tone[:click_n] += rng.uniform(-1, 1, click_n) * np.linspace(1, 0, click_n) * 0.8
        i = int(rate * start)
        out[i:i + len(tone)] += tone
    return (out / np.max(np.abs(out)) * 0.5).astype(np.float32)


def step(rate: int) -> np.ndarray:
    """足音。低めにこもらせた短い雑音。"""
    n = int(rate * 0.07)
    rng = np.random.default_rng(3)
    noise = rng.uniform(-1, 1, n)
    out = np.zeros(n)
    k = 0.08                       # 1 極の低域通過（こもらせる）
    for i in range(1, n):
        out[i] = out[i - 1] + k * (noise[i] - out[i - 1])
    out *= _env(n, rate, attack=0.002, decay=0.02)
    return (out / np.max(np.abs(out)) * 0.35).astype(np.float32)


def found(rate: int) -> np.ndarray:
    """見つけた音。上がっていく 4 つの音。"""
    parts = [_bright(rate, f, 0.11, decay=0.08) for f in (523.25, 659.25, 783.99, 1046.5)]
    tail = _bright(rate, 1046.5, 0.35, decay=0.15)
    out = np.concatenate([*parts, tail])
    return (out / np.max(np.abs(out)) * 0.45).astype(np.float32)


#: BGM の長さ（秒）。どの音もこの長さでちょうど割り切れる周波数にして、つなぎ目を鳴らさない
BGM_SECONDS = 8


def bgm(rate: int) -> np.ndarray:
    """BGM。静かな和音が、ゆっくり膨らんでしぼむ。"""
    n = rate * BGM_SECONDS
    t = np.arange(n) / rate
    out = np.zeros(n)
    for freq, level in ((110.0, 1.0), (164.875, 0.7), (220.0, 0.6), (261.625, 0.45), (329.625, 0.3)):
        out += level * np.sin(2 * np.pi * freq * t)
    swell = 0.6 + 0.4 * np.sin(2 * np.pi * t / BGM_SECONDS) ** 2
    out *= swell
    return (out / np.max(np.abs(out)) * 0.22).astype(np.float32)


SOUNDS = {"beacon": beacon, "step": step, "found": found, "bgm": bgm}
