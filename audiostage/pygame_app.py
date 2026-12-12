"""pygame-ce のループ。窓を作り、キーを KeyInput に変えて App へ渡し、毎フレーム App.step を呼ぶ。

- 窓は何も描かない（音だけで遊ぶ）。題名はゲームの名前
- pygame.display だけを初期化する（pygame.init は音の装置も開くので呼ばない。音は audiospace）
- 窓を作ったら日本語入力を止める（英字キーを使えるようにするため）
- 押し続けたときのくり返しは、移動と値を変えるキー（上下左右、PageUp、PageDown）だけ。遅れ 400 ミリ秒、間隔 80 ミリ秒
- 窓が裏へ回ったら、押し続けているキーを離したことにする
- ゲームパッドは SDL の GameController で読み、ボタンと軸を App.pad へ渡す（中身は pad.py）。
  pygame を読み込む前に SDL_JOYSTICK_RAWINPUT=0 を入れる。Raw Input の経路では、Xbox のパッドのボタンが
  窓の出来事の受け渡しに頼るため、変わらないことがある（そのときは、パッドで一切操作できなくなる）。
  0 にすると、Xbox のパッドと XInput のパッドは XInput の経路、PS と Switch のパッドは HIDAPI の経路で読む。
  SDL_GAMECONTROLLER_USE_BUTTON_LABELS=0 で、Switch のパッドもボタンの位置の名前にする（下のボタンが a で決める）。
  無音（AUDIOSTAGE_SILENT=1。テストと測る道具）のときは、手元のパッドを読まない
"""
from __future__ import annotations

import logging
import os
import time

from . import storage
from .app import App
from .i18n import Text, text
from .scene import Scene

log = logging.getLogger(__name__)

REPEAT_KEYS = frozenset({"up", "down", "left", "right", "page up", "page down"})
REPEAT_DELAY = 0.40
REPEAT_INTERVAL = 0.08
MAX_DT = 0.05


def _mods(pygame, mod: int) -> list[str]:
    out = []
    if mod & pygame.KMOD_SHIFT:
        out.append("shift")
    if mod & pygame.KMOD_CTRL:
        out.append("ctrl")
    if mod & pygame.KMOD_ALT:
        out.append("alt")
    return out


class PygameRunner:
    def __init__(self, app: App, title: Text | None = None, size: tuple[int, int] = (480, 160),
                 fps: int = 60) -> None:
        self.app = app
        self.title = text(title) if title else app.name   # (日本語, 英語) の組も受け取る
        self.size = size
        self.fps = fps
        self._repeat_key: str | None = None
        self._repeat_mods: list[str] = []
        self._repeat_next = 0.0
        #: SDL の GameController の部品（パッドを読まないときは None）と、つないでいるパッド（instance id ごと）
        self._controller = None
        self._pads: dict[int, object] = {}
        self._buttons: dict[int, str] = {}
        self._axes: dict[int, str] = {}

    def run(self, first_scene: Scene) -> None:
        os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
        os.environ.setdefault("SDL_JOYSTICK_RAWINPUT", "0")
        os.environ.setdefault("SDL_GAMECONTROLLER_USE_BUTTON_LABELS", "0")
        import pygame
        self.pygame = pygame
        self._pad_tables()
        pygame.display.init()
        try:
            pygame.display.set_caption(self.title)
            pygame.display.set_mode(self.size)
            pygame.key.stop_text_input()
            pygame.key.set_repeat(0, 0)
            log.info("window opened (%s)", os.environ.get("SDL_VIDEODRIVER", "default"))
            self._init_pads()
            self.app.start(first_scene)
            clock = pygame.time.Clock()
            while self.app.running:
                dt = min(clock.tick(self.fps) / 1000.0, MAX_DT)
                for event in pygame.event.get():
                    self.dispatch(event)
                    if not self.app.running:
                        break
                if not self.app.running:
                    break
                self._repeat(time.monotonic())
                self.app.step(dt)
        finally:
            self.app.close()
            self._close_pads()
            pygame.display.quit()

    # --- ゲームパッド ---

    def _pad_tables(self) -> None:
        pg = self.pygame
        names = {"A": "a", "B": "b", "X": "x", "Y": "y", "BACK": "back", "START": "start",
                 "LEFTSTICK": "ls", "RIGHTSTICK": "rs", "LEFTSHOULDER": "lb", "RIGHTSHOULDER": "rb",
                 "DPAD_UP": "up", "DPAD_DOWN": "down", "DPAD_LEFT": "left", "DPAD_RIGHT": "right"}
        self._buttons = {getattr(pg, f"CONTROLLER_BUTTON_{k}"): v for k, v in names.items()
                         if hasattr(pg, f"CONTROLLER_BUTTON_{k}")}
        axes = {"LEFTX": "leftx", "LEFTY": "lefty", "RIGHTX": "rightx", "RIGHTY": "righty",
                "TRIGGERLEFT": "lt", "TRIGGERRIGHT": "rt"}
        self._axes = {getattr(pg, f"CONTROLLER_AXIS_{k}"): v for k, v in axes.items()
                      if hasattr(pg, f"CONTROLLER_AXIS_{k}")}

    def _init_pads(self) -> None:
        """SDL の GameController を始める。つないであるパッドは、この後 CONTROLLERDEVICEADDED で届く。"""
        if storage.is_silent():
            log.info("pads: not read (silent)")
            return
        try:
            self.pygame.joystick.init()
            from pygame._sdl2 import controller
            controller.init()
        except Exception as e:  # noqa: BLE001 -- パッドが無くても遊べる
            log.warning("pads: init failed: %s: %s", type(e).__name__, e)
            return
        self._controller = controller
        self.app.pad.rumbler = self._rumble
        log.info("pads: ready (rawinput=%s, labels=%s)", os.environ.get("SDL_JOYSTICK_RAWINPUT"),
                 os.environ.get("SDL_GAMECONTROLLER_USE_BUTTON_LABELS"))

    def _pad_added(self, device_index: int) -> None:
        if self._controller is None:
            return
        try:
            if not self._controller.is_controller(device_index):
                log.info("pads: joystick %s is not a game controller", device_index)
                return
            c = self._controller.Controller(device_index)
            iid = c.as_joystick().get_instance_id()
        except Exception as e:  # noqa: BLE001
            log.warning("pads: open %s failed: %s: %s", device_index, type(e).__name__, e)
            return
        self._pads[iid] = c
        self.app.pad.added(iid, str(getattr(c, "name", "") or "Gamepad"))

    def _pad_removed(self, instance_id: int) -> None:
        c = self._pads.pop(instance_id, None)
        if c is not None:
            try:
                c.quit()
            except Exception:  # noqa: BLE001 -- 外れたパッドを閉じられなくても続ける
                pass
        self.app.pad.removed(instance_id)

    def _rumble(self, low: float, high: float, ms: int) -> None:
        for c in list(self._pads.values()):
            c.rumble(low, high, ms)

    def _close_pads(self) -> None:
        for iid in list(self._pads):
            self._pad_removed(iid)
        if self._controller is not None:
            try:
                self._controller.quit()
            except Exception:  # noqa: BLE001
                pass

    def dispatch(self, event) -> None:
        pygame = self.pygame
        if event.type == pygame.QUIT:
            self.app.quit()
        elif event.type == pygame.KEYDOWN:
            key = pygame.key.name(event.key)
            mods = _mods(pygame, event.mod)
            self.app.held_keys.add(key)
            if key in REPEAT_KEYS:
                self._repeat_key, self._repeat_mods = key, mods
                self._repeat_next = time.monotonic() + REPEAT_DELAY
            self.app.handle(self.app.make_input(key, mods))
        elif event.type == pygame.KEYUP:
            key = pygame.key.name(event.key)
            self.app.held_keys.discard(key)
            if key == self._repeat_key:
                self._repeat_key = None
        elif event.type in (getattr(pygame, "WINDOWFOCUSLOST", -1), getattr(pygame, "WINDOWMINIMIZED", -1)):
            self.app.held_keys.clear()
            self._repeat_key = None
            self.app.focused = False
            self.app.pad.release_all()
        elif event.type == getattr(pygame, "WINDOWFOCUSGAINED", -1):
            self.app.focused = True
        elif event.type == getattr(pygame, "CONTROLLERDEVICEADDED", -1):
            self._pad_added(event.device_index)
        elif event.type == getattr(pygame, "CONTROLLERDEVICEREMOVED", -1):
            self._pad_removed(event.instance_id)
        elif event.type in (getattr(pygame, "CONTROLLERBUTTONDOWN", -1), getattr(pygame, "CONTROLLERBUTTONUP", -1)):
            name = self._buttons.get(event.button)
            if name is not None:
                self.app.pad.button(event.instance_id, name, event.type == pygame.CONTROLLERBUTTONDOWN)
        elif event.type == getattr(pygame, "CONTROLLERAXISMOTION", -1):
            name = self._axes.get(event.axis)
            if name is not None:
                self.app.pad.axis(event.instance_id, name, event.value / 32767.0)

    def _repeat(self, now: float) -> None:
        if self._repeat_key is None or now < self._repeat_next:
            return
        self._repeat_next = now + REPEAT_INTERVAL
        self.app.handle(self.app.make_input(self._repeat_key, self._repeat_mods, repeat=True))


def run(app: App, first_scene: Scene, **kwargs) -> None:
    """窓を開いて遊ぶ。終わるまで戻らない。"""
    PygameRunner(app, **kwargs).run(first_scene)
