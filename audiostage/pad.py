"""ゲームパッド（画面に依存しない層）。押した・離した・押し続けたときのくり返しを作り、ボタンの読み方を持つ。

本物のパッドを読むのは pygame_app（SDL の GameController）。ここはそこから受け取ったボタンと軸だけを扱うので、
テストはパッドなしで、ボタンと軸を渡して確かめられる。

- ボタンの名前は SDL の GameController にそろえる。機種によらず、Xbox のパッドの位置の名前になる:
  a（下）、b（右）、x（左）、y（上）、lb、rb、lt、rt（引き金）、back（ビュー。PS のクリエイト）、
  start（メニュー。PS のオプション）、ls、rs（スティックの押し込み。PS の L3 と R3）、十字キーの up、down、left、right
- キーとして扱う名前は、前に "pad:" を付ける（"pad:a"）。KeyMap は、キーボードのキーとは別に、動作ごとにパッドのボタンを
  1 つ持つ（無くてもよい）
- 十字キー、左スティック、a（決める）、b（戻る）は割り当てを変えられない（keys.FIXED_KEYS）
- 左スティックは十字キーと同じ上下左右になる。倒し具合 0.6 で押した、0.4 まで戻したら離したことにする。
  斜めに倒したときは、大きく倒した向きだけ（メニューで移動と値の変更が同時に起きないように）
- 引き金（lt、rt）は半分まで引いたら押した、3 割まで戻したら離したことにする。格闘ゲーム用のパッドの引き金は
  0 か最大しか返さないが、同じように扱える
- 上下左右は、押し続けるとキーボードと同じ間隔でくり返す（遅れ 0.40 秒、間隔 0.08 秒）。くり返すのは最後に押した向きだけ
- パッドを何台つないでも、どれで押しても同じ（押しているボタンは全部のパッドを合わせて数える）
- 窓が裏へ回ったら release_all で、押しているボタンを離したことにする（SDL は、裏にある窓へパッドの出来事を送らない）
"""
from __future__ import annotations

import logging
from collections.abc import Callable

from .i18n import Text, text, tr

log = logging.getLogger(__name__)

PREFIX = "pad:"
#: ボタン（上下左右を除く）。並びは、押した順が同じときの並べ方にも使う
BUTTONS = ("a", "b", "x", "y", "lb", "rb", "lt", "rt", "back", "start", "ls", "rs")
DIRECTIONS = ("up", "down", "left", "right")
#: 左スティックを上下左右として数える倒し具合（押した、離した）
STICK_PRESS = 0.6
STICK_RELEASE = 0.4
#: 引き金を押したとする引き具合（押した、離した）
TRIGGER_PRESS = 0.5
TRIGGER_RELEASE = 0.3
#: 押し続けたときのくり返し（キーボードと同じ）
REPEAT_DELAY = 0.40
REPEAT_INTERVAL = 0.08
#: ゲームがスティックの値を読むときの遊び（Microsoft の推奨値 7849 / 32767）。これより小さい揺れは 0 にする
STICK_DEADZONE = 0.24
#: ボタンの呼び方（設定の選択肢）
PAD_STYLES: list[tuple[str, Text]] = [("xbox", ("Xbox の名前", "Xbox names")),
                                      ("playstation", ("PlayStation の名前", "PlayStation names"))]

_READINGS: dict[str, dict[str, Text]] = {
    "xbox": {
        "a": ("エー", "A"), "b": ("ビー", "B"), "x": ("エックス", "X"), "y": ("ワイ", "Y"),
        "lb": ("エル ビー", "LB"), "rb": ("アール ビー", "RB"), "lt": ("エル ティー", "LT"), "rt": ("アール ティー", "RT"),
        "back": ("ビュー", "View"), "start": ("メニュー", "Menu"),
        "ls": ("左スティックの押し込み", "Left stick press"), "rs": ("右スティックの押し込み", "Right stick press"),
    },
    "playstation": {
        "a": ("バツ", "Cross"), "b": ("マル", "Circle"), "x": ("シカク", "Square"), "y": ("サンカク", "Triangle"),
        "lb": ("エル 1", "L1"), "rb": ("アール 1", "R1"), "lt": ("エル 2", "L2"), "rt": ("アール 2", "R2"),
        "back": ("クリエイト", "Create"), "start": ("オプション", "Options"), "ls": ("エル 3", "L3"), "rs": ("アール 3", "R3"),
    },
}
_DIRECTION_READINGS: dict[str, Text] = {
    "up": ("十字キーの上", "D-pad up"), "down": ("十字キーの下", "D-pad down"),
    "left": ("十字キーの左", "D-pad left"), "right": ("十字キーの右", "D-pad right"),
}


def pad_key(name: str) -> str:
    return PREFIX + name


def is_pad_key(key: str) -> bool:
    return key.startswith(PREFIX)


def is_known(key: str) -> bool:
    """パッドのボタンか上下左右の名前か。"""
    name = key[len(PREFIX):]
    return is_pad_key(key) and (name in BUTTONS or name in DIRECTIONS)


def pad_reading(key: str, style: str = "xbox") -> str:
    """パッドのボタンの読み方（"pad:a" は Xbox の名前で「エー」、PlayStation の名前で「バツ」）。"""
    name = key[len(PREFIX):] if is_pad_key(key) else key
    if name in _DIRECTION_READINGS:
        return text(_DIRECTION_READINGS[name])
    return text(_READINGS.get(style, _READINGS["xbox"]).get(name, name))


class _Device:
    __slots__ = ("name", "buttons", "dpad", "stick", "triggers", "axes")

    def __init__(self, name: str) -> None:
        self.name = name
        self.buttons: set[str] = set()
        self.dpad: set[str] = set()
        #: 左スティックで押している向き（0 か 1 つ）
        self.stick: set[str] = set()
        self.triggers: set[str] = set()
        #: 軸の値。スティックは -1〜1（SDL のまま、y は下が正）、引き金は 0〜1
        self.axes: dict[str, float] = {"leftx": 0.0, "lefty": 0.0, "rightx": 0.0, "righty": 0.0, "lt": 0.0, "rt": 0.0}


def _stick_value(direction: str, x: float, y: float) -> float:
    return {"right": x, "left": -x, "down": y, "up": -y}[direction]


class Pad:
    """つないでいるパッドの状態。pygame_app が added、removed、button、axis を呼び、App が take で入力を受け取る。"""

    def __init__(self) -> None:
        self.devices: dict[int, _Device] = {}
        #: 押しているボタン（"pad:a" など。全部のパッドを合わせて）
        self.held: set[str] = set()
        self._presses: list[str] = []
        self._notices: list[tuple[str, str]] = []
        self._repeat_key: str | None = None
        self._repeat_next: float | None = None
        #: 振動を伝える関数 (低い音のモーター 0〜1, 高い音のモーター 0〜1, ミリ秒)。pygame_app が入れる
        self.rumbler: Callable[[float, float, int], object] | None = None
        #: 振動させた記録（テスト用）
        self.rumbles: list[tuple[float, float, int]] = []

    # --- つなぐ、外す ---

    @property
    def connected(self) -> bool:
        return bool(self.devices)

    def names(self) -> list[str]:
        return [d.name for d in self.devices.values()]

    def added(self, device_id: int, name: str) -> None:
        if device_id in self.devices:
            return
        self.devices[device_id] = _Device(name)
        log.info("pad connected: %s (id %s)", name, device_id)
        self._notices.append(("added", name))

    def removed(self, device_id: int) -> None:
        dev = self.devices.pop(device_id, None)
        if dev is None:
            return
        log.info("pad removed: %s (id %s)", dev.name, device_id)
        self._sync()
        self._notices.append(("removed", dev.name))

    def take_notices(self) -> list[tuple[str, str]]:
        """つないだ・外れたの知らせ（("added" か "removed", パッドの名前)）を取り出す。"""
        out, self._notices = self._notices, []
        return out

    def _device(self, device_id: int) -> _Device:
        dev = self.devices.get(device_id)
        if dev is None:  # つないだ知らせを受け取る前にボタンが届いた。知らせずに足す
            dev = self.devices[device_id] = _Device(tr("ゲームパッド", "Gamepad"))
        return dev

    # --- ボタンと軸 ---

    def button(self, device_id: int, name: str, down: bool) -> None:
        """ボタン（BUTTONS か DIRECTIONS の名前）を押した・離した。知らない名前は捨てる。"""
        if name in DIRECTIONS:
            target = self._device(device_id).dpad
        elif name in BUTTONS:
            target = self._device(device_id).buttons
        else:
            return
        if down:
            target.add(name)
        else:
            target.discard(name)
        self._sync()

    def axis(self, device_id: int, name: str, value: float) -> None:
        """軸の値。スティック（leftx、lefty、rightx、righty）は -1〜1 で y は下が正、引き金（lt、rt）は 0〜1。"""
        dev = self._device(device_id)
        if name not in dev.axes:
            return
        dev.axes[name] = max(-1.0, min(1.0, float(value)))
        if name in ("leftx", "lefty"):
            self._update_stick(dev)
        elif name in ("lt", "rt"):
            v = dev.axes[name]
            if name in dev.triggers and v < TRIGGER_RELEASE:
                dev.triggers.discard(name)
            elif name not in dev.triggers and v >= TRIGGER_PRESS:
                dev.triggers.add(name)
        else:
            return
        self._sync()

    @staticmethod
    def _update_stick(dev: _Device) -> None:
        x, y = dev.axes["leftx"], dev.axes["lefty"]
        if abs(x) >= abs(y):
            cand = "right" if x >= 0 else "left"
        else:
            cand = "down" if y >= 0 else "up"
        size = max(abs(x), abs(y))
        cur = next(iter(dev.stick), None)
        if cur is not None and _stick_value(cur, x, y) >= STICK_RELEASE and (cur == cand or size < STICK_PRESS):
            return
        dev.stick = {cand} if size >= STICK_PRESS else set()

    def _sync(self) -> None:
        held: set[str] = set()
        for dev in self.devices.values():
            for name in dev.buttons | dev.triggers | dev.dpad | dev.stick:
                held.add(pad_key(name))
        order = {pad_key(n): i for i, n in enumerate((*DIRECTIONS, *BUTTONS))}
        for key in sorted(held - self.held, key=order.__getitem__):
            self._presses.append(key)
        if self._repeat_key is not None and self._repeat_key not in held:
            self._repeat_key = None
        self.held = held

    def release_all(self) -> None:
        """押しているボタンを、全部離したことにする（窓が裏へ回ったとき）。まだ渡していない押した入力も捨てる。"""
        for dev in self.devices.values():
            dev.buttons.clear()
            dev.dpad.clear()
            dev.stick.clear()
            dev.triggers.clear()
            for k in dev.axes:
                dev.axes[k] = 0.0
        self.held = set()
        self._presses = []
        self._repeat_key = None

    # --- App が受け取る ---

    def take(self, now: float) -> list[tuple[str, bool]]:
        """押した入力 (キー, くり返しか) を、押した順に取り出す。押し続けている向きのくり返しもここで作る。"""
        out = [(key, False) for key in self._presses]
        self._presses = []
        for key, _ in out:
            if key[len(PREFIX):] in DIRECTIONS:
                self._repeat_key = key
                self._repeat_next = now + REPEAT_DELAY
        if (self._repeat_key is not None and self._repeat_key in self.held and self._repeat_next is not None
                and now >= self._repeat_next and not out):
            out.append((self._repeat_key, True))
            self._repeat_next = now + REPEAT_INTERVAL
        return out

    # --- ゲームが読む ---

    def stick(self, side: str = "left") -> tuple[float, float]:
        """スティックの倒し具合 (x, y)。右と上が正、-1〜1。遊びより小さければ 0。いちばん大きく倒したパッドの値。"""
        best = (0.0, 0.0)
        for dev in self.devices.values():
            x, y = dev.axes[f"{side}x"], -dev.axes[f"{side}y"]
            if max(abs(x), abs(y)) > max(abs(best[0]), abs(best[1])):
                best = (x, y)
        if max(abs(best[0]), abs(best[1])) < STICK_DEADZONE:
            return (0.0, 0.0)
        return best

    def trigger(self, side: str = "right") -> float:
        """引き金の引き具合（0〜1）。いちばん引いたパッドの値。"""
        key = "lt" if side == "left" else "rt"
        return max((dev.axes[key] for dev in self.devices.values()), default=0.0)

    def rumble(self, low: float, high: float, seconds: float) -> None:
        """震わせる（low は低い音のモーター、high は高い音のモーター。0〜1）。振動できないパッドでは何もしない。"""
        low = max(0.0, min(1.0, float(low)))
        high = max(0.0, min(1.0, float(high)))
        ms = max(0, int(round(seconds * 1000)))
        self.rumbles.append((low, high, ms))
        if self.rumbler is not None:
            try:
                self.rumbler(low, high, ms)
            except Exception as e:  # noqa: BLE001 -- 振動できなくても遊びは続ける
                log.warning("pad rumble failed: %s: %s", type(e).__name__, e)
