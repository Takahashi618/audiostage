"""ベルを鳴らすだけの、いちばん小さなゲーム（README の「最初のゲームを作る」）。

    python -X utf8 examples\\bell.py

スペースで、右に置いたベルが鳴ります。F1 で説明を読み、エスケープを 2 回押すと終わります。
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from audiostage import Action, App, Scene, run
from audiostage.i18n import tr


def bell(rate: int) -> np.ndarray:
    """ベルの音。rate（1 秒あたりのサンプル数）を受け取り、モノラルの float32 の配列を返す。"""
    t = np.arange(int(rate * 0.8)) / rate
    wave = sum(np.sin(2 * np.pi * 660 * k * t) / k for k in (1, 2, 3))
    return (0.25 * wave * np.exp(-t / 0.25)).astype(np.float32)


class Room(Scene):
    """ベルのある部屋。"""

    title = ("部屋", "Room")
    help_text = ("ベルのある部屋です。{ring}で鳴らします", "A room with a bell. {ring} rings it")

    def on_action(self, action: str, inp) -> bool:
        if action == "ring":
            self.app.audio.play("bell", position=(2.0, 0.0, 0.0))   # 2 メートル右（東）
            self.say(tr("鳴らしました", "Ding"))
            return True
        return super().on_action(action, inp)   # 戻るキーなど、土台に任せる


def make_app(root: Path, **kwargs) -> App:
    app = App("BellRoom", root,
              actions=[Action("ring", ("ベルを鳴らす", "Ring the bell"), "space")], **kwargs)
    app.audio.add_sound("bell", bell)
    return app


if __name__ == "__main__":
    run(make_app(Path(__file__).resolve().parent), Room())
