"""audiostage: スクリーンリーダーで遊ぶオーディオゲームの共通の土台。

おもな部品:
    App            場面のスタック、どの画面でも効くキー（F1 説明、F2 読み直し、F3 状況）、設定、セーブ
    Scene          場面の型。Menu、Confirm、Quantity、TextScreen はその上に作った画面
    SettingsScreen 設定の画面（音量、読み上げ中に下げる量、詳しさ、キーの割り当て、ボタンの説明）
    SlotsScreen    セーブとロードの画面
    run            pygame の窓を開いて遊ぶ（audiostage.pygame_app）

ゲームの入口の例:
    from audiostage import App, run
    app = App("my_game", Path(__file__).parent)
    run(app, TitleMenu())
"""
from __future__ import annotations

from .app import App
from .dialogs import Confirm, Quantity, TextScreen
from .keys import Action, noise_mark_action
from .menu import Menu, MenuItem
from .scene import KeyInput, Scene
from .screens import ButtonHelp, KeyConfigScreen, SettingsScreen, SlotsScreen
from .settings import Choice, Range, Setting, Toggle

__version__ = "0.1.0"

__all__ = [
    "Action", "App", "ButtonHelp", "Choice", "Confirm", "KeyConfigScreen", "KeyInput", "Menu", "MenuItem",
    "Quantity", "Range", "Scene", "Setting", "SettingsScreen", "SlotsScreen", "TextScreen", "Toggle",
    "noise_mark_action", "run",
]


def run(app: App, first_scene: Scene, **kwargs) -> None:
    """pygame の窓を開いて遊ぶ。終わるまで戻らない。"""
    from .pygame_app import run as _run
    _run(app, first_scene, **kwargs)
