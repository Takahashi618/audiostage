"""テストの道具。音も読み上げも出さずに App を作り、キーを送って、読んだ文と鳴らした音を確かめる。

使い方:
    app = make_app(tmp_path)
    app.start(MyMenu())
    r = press(app, "down", "confirm")
    assert "はじめから" in r[0].text      # 1 つ目のキーの直後に読んだ文
    assert "ui_confirm" in r[1].sounds    # 2 つ目のキーの直後に鳴らした音

時間は FakeClock で進める（step(app, 秒)）。読み上げ先は FakeReader で、
reader.speaking に True / False / None を入れると「読み上げ中か」の答えを変えられる。
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from .app import App
from .audio import RecordingBackend
from .i18n import tr
from .keys import FIXED_KEYS
from .scene import KeyInput, parse_combo
from .speaker import Speaker, SpeakerBackend
from .speech import Said

#: 動作の名前から、固定のキーの名前へ（press("confirm") のため）
_FIXED_ACTION_KEYS = {"confirm": "return", "back": "escape", "page_up": "page up", "page_down": "page down"}


class FakeClock:
    """進めた分だけ進む時計。"""

    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class FakeReader(SpeakerBackend):
    """読んだ文を記録する読み上げ先。"""

    is_reader = True

    def __init__(self) -> None:
        self.spoken: list[tuple[str, bool]] = []
        #: is_speaking の答え。None は「答えられない」（NVDA と同じ）
        self.speaking: bool | None = None

    def speak(self, text: str, interrupt: bool = True) -> bool:
        self.spoken.append((text, interrupt))
        return True

    def silence(self) -> None:
        pass

    def is_speaking(self) -> bool | None:
        return self.speaking

    @property
    def name(self) -> str:
        return "fake"


def make_app(root: Path, name: str = "test_game", app_class: type[App] = App,
             factory: Callable[..., App] | None = None, **kwargs: Any) -> App:
    """音も読み上げも出さない App を作る。

    root: ゲームのフォルダ（テストの一時フォルダを渡す。データはその下の data か、AUDIOSTAGE_DATA_DIR）。
    factory: ゲームの App を作る関数（factory(root, speaker=..., audio_backend=..., clock=...)）。
      None なら app_class(name, root, ...) で作る。
    kwargs: App の引数（actions、settings_items など）。
    app.reader に FakeReader、app.clock に FakeClock、app.audio.backend に RecordingBackend が入る。
    """
    reader = FakeReader()
    kwargs.setdefault("speaker", Speaker(reader))
    kwargs.setdefault("audio_backend", RecordingBackend())
    kwargs.setdefault("clock", FakeClock())
    if factory is not None:
        app = factory(Path(root), **kwargs)
    else:
        app = app_class(name, Path(root), **kwargs)
    app.reader = reader  # type: ignore[attr-defined]
    return app


@dataclass
class Step:
    """1 つのキーの直後に読んだ文と鳴らした音。"""

    key: str
    said: list[Said] = field(default_factory=list)
    sounds: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return tr("。", ". ").join(s.text for s in self.said)

    @property
    def interrupt(self) -> bool | None:
        """最初の文を割り込んで読んだか（読んでいなければ None）。"""
        return self.said[0].interrupt if self.said else None


class Pressed(list):
    """press の結果（Step の並び）。"""

    @property
    def text(self) -> str:
        return tr("。", ". ").join(s.text for s in self if s.text)

    @property
    def last(self) -> Step:
        return self[-1]

    @property
    def sounds(self) -> list[str]:
        return [n for s in self for n in s.sounds]


def to_input(app: App, key: str) -> KeyInput:
    """"down"、"shift+f2" のようなキー、または "confirm"、"help" のような動作の名前を KeyInput にする。"""
    if key in _FIXED_ACTION_KEYS:
        key = _FIXED_ACTION_KEYS[key]
    elif key not in FIXED_KEYS:
        try:
            key = app.keymap.key_for(key)
        except KeyError:
            pass
    return parse_combo(key, app.keymap)


def press(app: App, *keys: str) -> Pressed:
    """キーを 1 つずつ送る。それぞれの直後に読んだ文と鳴らした音を返す。"""
    out = Pressed()
    for key in keys:
        said_from = len(app.speech.log)
        played_from = len(app.audio.played)
        app.handle(to_input(app, key))
        out.append(Step(key, app.speech.log[said_from:],
                        [p.name for p in app.audio.played[played_from:]]))
    return out


def pad_press(app: App, *buttons: str, device: int = 0) -> Pressed:
    """ゲームパッドのボタン（"a"、"x"、"up"、"lb" など。"pad:" は付けない）を 1 つずつ押して離す。

    それぞれの直後に読んだ文と鳴らした音を返す（press と同じ形）。パッドが無ければ、知らせずにつなぐ。
    """
    if device not in app.pad.devices:
        app.pad.added(device, "Test pad")
        app.pad.take_notices()
    out = Pressed()
    for name in buttons:
        said_from = len(app.speech.log)
        played_from = len(app.audio.played)
        app.pad.button(device, name, True)
        app.pad_update()
        app.pad.button(device, name, False)
        app.pad_update()
        out.append(Step(f"pad:{name}", app.speech.log[said_from:],
                        [p.name for p in app.audio.played[played_from:]]))
    return out


def hold(app: App, key: str, repeats: int, interval: float = 0.08) -> Pressed:
    """キーを押し続ける。押し始めの 1 回と、くり返しの入力 repeats 回を送る（くり返しの間は時計を interval 秒進める）。

    返り値は press と同じ（最初が押し始め、後がくり返し）。
    """
    out = Pressed()
    first = to_input(app, key)
    for i in range(repeats + 1):
        inp = first if i == 0 else replace(first, repeat=True)
        if i and isinstance(app.clock, FakeClock):
            app.clock.advance(interval)
        said_from = len(app.speech.log)
        played_from = len(app.audio.played)
        app.handle(inp)
        out.append(Step(key, app.speech.log[said_from:],
                        [p.name for p in app.audio.played[played_from:]]))
    return out


def push(app: App, scene: Any) -> Step:
    """場面を上に開いて、開いたときに読んだ文と鳴らした音を返す（キーで開くのと同じ順に処理する）。"""
    said_from = len(app.speech.log)
    played_from = len(app.audio.played)
    app.push(scene)
    app._apply_ops()
    app.speech.flush()
    return Step(type(scene).__name__, app.speech.log[said_from:],
                [p.name for p in app.audio.played[played_from:]])


def step(app: App, seconds: float, dt: float = 1 / 60) -> Step:
    """時計を進めながら App.step を呼ぶ。その間に読んだ文と鳴らした音を返す。"""
    said_from = len(app.speech.log)
    played_from = len(app.audio.played)
    clock = app.clock
    left = seconds
    while left > 1e-9:
        d = min(dt, left)
        if isinstance(clock, FakeClock):
            clock.advance(d)
        app.step(d)
        left -= d
    return Step(f"{seconds}s", app.speech.log[said_from:],
                [p.name for p in app.audio.played[played_from:]])
