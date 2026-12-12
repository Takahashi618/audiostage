"""ゲームパッド: 押した・離した・くり返し、スティックと引き金、キーの対応、App と画面での動き。"""
from __future__ import annotations

import json

import pytest

from audiostage import App, Menu, MenuItem, Scene
from audiostage.keys import Action, KeyMap, base_actions, bind_problem, key_reading
from audiostage.pad import REPEAT_DELAY, REPEAT_INTERVAL, Pad, pad_reading
from audiostage.scene import make_input
from audiostage.screens import KeyConfigScreen
from audiostage.testing import FakeClock, make_app, pad_press, press, push, step


# --- Pad（画面に依存しない層） ---

def test_press_release_and_order():
    pad = Pad()
    pad.added(0, "Xbox One Controller")
    assert pad.take_notices() == [("added", "Xbox One Controller")]
    pad.button(0, "x", True)
    pad.button(0, "a", True)
    assert pad.take(0.0) == [("pad:x", False), ("pad:a", False)]
    assert pad.held == {"pad:x", "pad:a"}
    pad.button(0, "x", False)
    assert pad.take(0.1) == [] and pad.held == {"pad:a"}
    pad.button(0, "guide", True)                      # 知らないボタンは捨てる
    assert pad.take(0.2) == []


def test_direction_repeats_like_keyboard():
    pad = Pad()
    pad.button(0, "down", True)                       # つないだ知らせより先に届いても足す
    assert pad.take(0.0) == [("pad:down", False)]
    assert pad.take(REPEAT_DELAY - 0.01) == []
    assert pad.take(REPEAT_DELAY) == [("pad:down", True)]
    assert pad.take(REPEAT_DELAY + REPEAT_INTERVAL / 2) == []
    assert pad.take(REPEAT_DELAY + REPEAT_INTERVAL) == [("pad:down", True)]
    pad.button(0, "down", False)
    assert pad.take(5.0) == []
    pad.button(0, "a", True)                          # ボタンはくり返さない
    assert pad.take(6.0) == [("pad:a", False)] and pad.take(9.0) == []
    assert pad.take_notices() == []                   # 先にボタンが届いたパッドは知らせない


def test_stick_is_dpad_with_hysteresis():
    pad = Pad()
    pad.axis(0, "lefty", 0.55)                        # 下へ 0.55: まだ押していない
    assert pad.take(0.0) == []
    pad.axis(0, "lefty", 0.7)
    assert pad.take(0.0) == [("pad:down", False)]
    pad.axis(0, "lefty", 0.45)                        # 0.4 までは押したまま
    assert pad.held == {"pad:down"}
    pad.axis(0, "lefty", 0.3)
    assert pad.held == set()
    pad.axis(0, "lefty", -0.9)                        # 上が負（SDL のまま）
    pad.axis(0, "leftx", 0.5)                         # 斜め: 大きく倒した上だけ
    assert pad.take(1.0) == [("pad:up", False)] and pad.held == {"pad:up"}
    pad.axis(0, "lefty", -0.2)
    pad.axis(0, "leftx", 0.8)                         # 右へ移した
    assert pad.take(2.0) == [("pad:right", False)] and pad.held == {"pad:right"}
    assert pad.stick() == (0.8, 0.2)                  # ゲームが読む値は上が正
    pad.axis(0, "leftx", 0.1)
    pad.axis(0, "lefty", 0.05)
    assert pad.stick() == (0.0, 0.0)                  # 遊びより小さい揺れは 0


def test_trigger_is_a_button():
    pad = Pad()
    pad.axis(0, "rt", 0.4)
    assert pad.take(0.0) == [] and pad.trigger("right") == 0.4
    pad.axis(0, "rt", 1.0)                            # デジタルの引き金（0 か最大）も同じ
    assert pad.take(0.0) == [("pad:rt", False)]
    pad.axis(0, "rt", 0.35)
    assert "pad:rt" in pad.held
    pad.axis(0, "rt", 0.0)
    assert pad.held == set()


def test_two_pads_and_removal():
    pad = Pad()
    pad.added(0, "Xbox One Controller")
    pad.added(1, "PS5 Controller")
    pad.button(0, "a", True)
    pad.button(1, "a", True)                          # 2 台目で同じボタン: 押したのは 1 回
    assert pad.take(0.0) == [("pad:a", False)]
    pad.button(0, "a", False)
    assert pad.held == {"pad:a"}
    pad.removed(1)
    assert pad.held == set() and pad.names() == ["Xbox One Controller"]
    assert pad.take_notices()[-1] == ("removed", "PS5 Controller")


def test_release_all_drops_pending():
    pad = Pad()
    pad.button(0, "down", True)
    pad.release_all()
    assert pad.held == set() and pad.take(0.0) == []
    pad.button(0, "down", True)                       # 押し直せば、また押したことになる
    assert pad.take(1.0) == [("pad:down", False)]


def test_rumble_is_clamped_and_forwarded():
    pad = Pad()
    sent = []
    pad.rumbler = lambda low, high, ms: sent.append((low, high, ms))
    pad.rumble(1.5, -1, 0.2)
    assert sent == [(1.0, 0.0, 200)] and pad.rumbles == sent

    def broken(*a):
        raise RuntimeError("no motor")
    pad.rumbler = broken
    pad.rumble(0.5, 0.5, 0.1)                         # 振動できなくても落ちない


# --- キーの対応 ---

@pytest.mark.parametrize("key, xbox, ps", [
    ("pad:a", "エー", "バツ"), ("pad:b", "ビー", "マル"), ("pad:x", "エックス", "シカク"), ("pad:y", "ワイ", "サンカク"),
    ("pad:lb", "エル ビー", "エル 1"), ("pad:rt", "アール ティー", "アール 2"), ("pad:back", "ビュー", "クリエイト"),
    ("pad:start", "メニュー", "オプション"), ("pad:ls", "左スティックの押し込み", "エル 3"),
    ("pad:up", "十字キーの上", "十字キーの上"),
])
def test_pad_readings(key, xbox, ps):
    assert pad_reading(key) == xbox and key_reading(key) == xbox
    assert pad_reading(key, "playstation") == ps and key_reading(key, "playstation") == ps


def test_fixed_and_bindable_buttons():
    assert bind_problem("pad:a") == "エー は 移動と決定と戻るに使います"
    assert bind_problem("pad:b", "playstation") == "マル は 移動と決定と戻るに使います"
    assert bind_problem("pad:down")
    assert bind_problem("pad:guide") == "このボタンには割り当てません"
    assert bind_problem("pad:x") is None and bind_problem("pad:start") is None
    km = KeyMap(base_actions())
    assert make_input("pad:a", (), km).action == "confirm"
    assert make_input("pad:b", (), km).action == "back"
    assert make_input("pad:left", (), km).action == "left"
    assert make_input("pad:ls", (), km).action == "repeat"      # F2（読み直し）は L3、F3（状況）は R3
    assert make_input("pad:rs", (), km).action == "status"
    assert make_input("pad:back", (), km).action == "help"
    assert make_input("pad:x", (), km).action is None


def keymap(tmp_path=None):
    actions = [*base_actions(), Action("ping", "音を鳴らす", "space", pad="pad:x"), Action("map", "地図", "m")]
    return KeyMap(actions, tmp_path / "keys.json" if tmp_path else None)


def test_bind_pad_swaps_and_keeps_keys():
    km = keymap()
    assert km.pad_for("map") is None and km.pad_reading_for("map") is None
    assert km.bind("map", "pad:x") == "ping"           # 使用中: 入れ替え（ping は map の「なし」を受け取る）
    assert km.pad_for("map") == "pad:x" and km.pad_for("ping") is None
    assert km.key_for("map") == "m" and km.key_for("ping") == "space"   # キーボードは変わらない
    assert km.bind("ping", "pad:y") is None
    km.pad_style = "playstation"
    assert km.pad_reading_for("ping") == "サンカク"
    with pytest.raises(ValueError, match="バツ は 移動と決定と戻る"):
        km.bind("ping", "pad:a")
    assert not km.is_default()
    km.reset()
    assert km.is_default() and km.pad_for("ping") == "pad:x"


def test_pad_defaults_checked():
    with pytest.raises(ValueError):
        KeyMap([Action("a", "A", "f5", pad="pad:a")])               # 決めるボタンには置けない
    with pytest.raises(ValueError):
        KeyMap([Action("a", "A", "f5", pad="pad:x"), Action("b", "B", "f6", pad="pad:x")])
    with pytest.raises(ValueError):
        KeyMap([Action("a", "A", "f5", pad="x")])                   # "pad:" が無い


def test_save_and_load_pad(tmp_path):
    km = keymap(tmp_path)
    km.bind("map", "pad:lb")
    km.bind("ping", "p")
    assert km.save()
    saved = json.loads((tmp_path / "keys.json").read_text(encoding="utf-8"))
    assert saved["keys"]["ping"] == "p" and saved["pad"]["map"] == "pad:lb" and saved["pad"]["repeat_older"] is None
    km2 = keymap(tmp_path)
    assert km2.load() == []
    assert km2.pad_for("map") == "pad:lb" and km2.key_for("ping") == "p" and km2.pad_for("ping") == "pad:x"


def test_load_old_format_and_bad_pads(tmp_path):
    path = tmp_path / "keys.json"
    path.write_text(json.dumps({"ping": "p"}), encoding="utf-8")         # パッドを足す前の形
    km = keymap(tmp_path)
    assert km.load() == [] and km.key_for("ping") == "p" and km.pad_for("ping") == "pad:x"
    path.write_text(json.dumps({"keys": {"ping": "pad:y"}, "pad": {"map": "pad:a", "ping": 5, "gone": "pad:y"}}),
                    encoding="utf-8")
    problems = keymap(tmp_path).load()
    assert len(problems) == 4                       # キーにボタン、決めるボタン、数、知らない動作
    path.write_text(json.dumps({"keys": {}, "pad": {"map": "pad:x"}}), encoding="utf-8")   # ping と重なる
    km3 = keymap(tmp_path)
    km3.load()
    assert km3.pad_for("map") is None and km3.pad_for("ping") == "pad:x"


# --- App と画面 ---

class Pinger(Menu):
    def __init__(self):
        super().__init__("はじめ", wrap=True)
        self.set_items([MenuItem("one", "ひとつめ", on_select=lambda: self.say("ひとつめを選びました")),
                        MenuItem("two", "ふたつめ"), MenuItem("three", "みっつめ")])
        self.pings = 0

    def on_action(self, action, inp):
        if action == "ping":
            self.pings += 1
            self.say("ピン")
            return True
        return super().on_action(action, inp)


@pytest.fixture
def app(tmp_path):
    a = make_app(tmp_path, actions=[Action("ping", "音を鳴らす", "space", pad="pad:x")])
    yield a
    a.close()


def test_menu_with_pad(app):
    push(app, Pinger())
    r = pad_press(app, "down", "down", "a", "x")
    assert r[0].text == "ふたつめ" and r[0].sounds == ["ui_move"]
    assert r[1].text == "みっつめ"
    r2 = pad_press(app, "up", "up", "a")
    assert r2.last.text == "ひとつめを選びました"
    assert r[3].text == "ピン" and app.top.pings == 1
    assert pad_press(app, "ls").last.text == "ひとつめを選びました"     # 直前の文をもう一度（F2）
    assert pad_press(app, "rs").last.text.startswith("はじめ。ひとつめ")  # いまの状況（F3）


def test_held_direction_repeats_and_stops_at_edge(app):
    push(app, Pinger())
    app.pad.added(0, "テストのパッド")
    app.pad.take_notices()
    app.pad.button(0, "down", True)
    said = len(app.speech.log)
    step(app, REPEAT_DELAY + REPEAT_INTERVAL * 3 + 0.01)
    texts = [e.text for e in app.speech.log[said:]]
    assert texts[:2] == ["ふたつめ", "みっつめ"]                      # 押し続けると端で止まり、回らない
    assert "ひとつめ" not in texts
    assert app.is_held("down")
    app.pad.button(0, "down", False)
    assert not app.is_held("down")


def test_is_held_for_bound_button(app):
    push(app, Pinger())
    app.pad.button(0, "x", True)
    assert app.is_held("ping")
    app.pad.button(0, "x", False)
    assert not app.is_held("ping")


def test_notices_and_help(app):
    push(app, Pinger())
    keyboard = press(app, "f1").last.text
    assert "ゲームパッド" not in keyboard and "十字キー" not in keyboard          # つないでいなければ言わない
    app.pad.added(3, "Xbox One Controller")
    r = step(app, 0.02)
    assert r.text == "ゲームパッドが使えます。説明はパッドのボタンで読みます"
    # つないでいる間は、説明のキーをパッドのボタンで読む（パッドに無いホームとエンド、数字の行は読まない）
    assert press(app, "f1").last.text == ("はじめ。上と下で選び、エーで決めます。ビーを 2 回押すと終わります。"
                                          "ビューでこの説明、左スティックの押し込みで直前の文をもう一度、"
                                          "右スティックの押し込みでいまの状況を読みます。上下左右は、十字キーか左スティックです。"
                                          "ビューとメニューを一緒に押すと、押したボタンが何をするかを聞けます")
    app.settings.set("pad_names", "playstation")
    assert press(app, "f1").last.text == ("はじめ。上と下で選び、バツで決めます。マルを 2 回押すと終わります。"
                                          "クリエイトでこの説明、エル 3で直前の文をもう一度、"
                                          "アール 3でいまの状況を読みます。上下左右は、十字キーか左スティックです。"
                                          "クリエイトとオプションを一緒に押すと、押したボタンが何をするかを聞けます")
    push(app, Plain())
    assert press(app, "f1").last.text.startswith("なにもない。シカクで音を鳴らします。マルで戻ります。")
    # 設定で、いつもキーボードのキーにできる
    app.settings.set("key_help", "keyboard")
    assert press(app, "f1").last.text.startswith("なにもない。スペースで音を鳴らします。エスケープで戻ります。エフ 1でこの説明")
    app.settings.set("key_help", "auto")
    app.pad.removed(3)
    assert step(app, 0.02).text == "ゲームパッドが外れました。説明はキーボードのキーに戻します"
    assert press(app, "f1").last.text.startswith("なにもない。スペースで音を鳴らします。エスケープで戻ります。")


def test_key_reading_with_pad(app):
    assert app.key_reading("return") == "エンター" and app.fill_keys("{return}で売ります") == "エンターで売ります"
    app.pad.added(0, "テストのパッド")
    assert app.describing_pad
    assert [app.key_reading(k) for k in ("return", "enter", "escape", "backspace", "up", "right")] == \
        ["エー", "エー", "ビー", "ビー", "上", "右"]
    assert app.key_reading("ping") == "エックス" and app.key_reading("status") == "右スティックの押し込み"
    assert app.key_reading("repeat_older") == "キーボードの シフト + エフ 2"     # ボタンの無い動作
    assert app.key_reading("home") == "キーボードの ホーム"                      # パッドに無いキー
    assert app.key_reading("pad:lb") == "エル ビー"
    assert app.fill_keys("{return}で売ります。{escape}で戻ります") == "エーで売ります。ビーで戻ります"
    assert app.fill_keys("{ping}で鳴らし、{page up}で上へ") == "エックスで鳴らし、キーボードの ページアップで上へ"


def test_menu_intro_and_quantity_follow_pad(app):
    from audiostage.dialogs import Quantity
    app.pad.added(0, "テストのパッド")
    opened = push(app, Menu("売る", [MenuItem("x", "札")], intro="{return}で売ります"))
    assert opened.text.startswith("売る。エーで売ります。札")
    push(app, Quantity("枚数", 1, 5, on_done=lambda n: None))
    text = press(app, "help").last.text
    assert "左と右で 1、上と下で 10 変わります。エーで決め、ビーでやめます" in text
    assert "最小" not in text                                          # ホームとエンドはパッドに無い


def test_quit_with_pad_says_pad_button(app):
    push(app, Pinger())
    r = pad_press(app, "b")
    assert r.last.text == "もう一度 ビーで終わります"
    pad_press(app, "b")
    assert not app.running


def test_unfocused_window_ignores_pad(app):
    push(app, Pinger())
    app.focused = False
    assert pad_press(app, "down").last.text == ""
    app.focused = True
    assert pad_press(app, "down").last.text == "ふたつめ"


def test_rumble_follows_setting(app):
    app.rumble(0.8, 0.1)
    assert app.pad.rumbles == []                                       # つないでいない
    app.pad.added(0, "テストのパッド")
    app.rumble(0.8, 0.1)
    app.settings.set("pad_rumble", False)
    app.rumble(0.8, 0.1)
    assert app.pad.rumbles == [(0.8, 0.8, 100)]


def test_key_config_with_pad(app):
    push(app, Pinger())
    push(app, KeyConfigScreen())
    assert press(app, "status").last.text.startswith("キーの割り当て。この画面の説明、エフ 1、")
    app.pad.added(0, "テストのパッド")
    step(app, 0.02)
    r = press(app, "end", "up")
    assert r.last.text == "音を鳴らす、スペース、パッドは エックス"
    press(app, "up")
    assert app.top.items[app.top.index].key == "status"
    r = press(app, "confirm")
    assert r.last.text == ("いまの状況に割り当てるキーか、パッドのボタンを押してください。"
                           "エスケープかビーでやめます")
    r = pad_press(app, "a")
    assert r.last.text == "エー は 移動と決定と戻るに使います。ほかのキーを押してください"
    r = pad_press(app, "x")
    assert r.last.text.startswith("いまの状況を パッドの エックス にしました。"
                                  "音を鳴らすは パッドの 右スティックの押し込み になりました")
    assert app.keymap.pad_for("status") == "pad:x" and app.keymap.key_for("status") == "f3"
    saved = json.loads((app.data_dir / "keys.json").read_text(encoding="utf-8"))
    assert saved["pad"]["status"] == "pad:x"
    press(app, "confirm")
    r = pad_press(app, "b")                                           # パッドの戻るでやめる
    assert r.last.text.startswith("やめました")
    press(app, "up", "confirm")                                       # さらに前の文（パッドは なし）
    r = pad_press(app, "x")
    assert "いまの状況は パッドのボタンが無くなりました" in r.last.text


def test_plain_app_has_pad(tmp_path):
    app = App("x", tmp_path, speaker=make_app(tmp_path / "y").speaker, clock=FakeClock())
    assert not app.pad.connected and app.keymap.pad_style == "xbox"
    app.close()


class Plain(Scene):
    title = "なにもない"

    def keys_help(self):
        return [f"{self.app.key_reading('ping')}で音を鳴らします", self.back_help()]


def test_pad_in_plain_scene(app):
    push(app, Plain())
    assert pad_press(app, "rs").last.text.startswith("なにもない")


# --- 場面がパッドの向きに置く動作と、ボタンの説明 ---

class Sideways(Menu):
    """左右を使わない画面。パッドの左で音を鳴らす。"""

    pad_directions = {"left": "ping", "right": "status"}

    def __init__(self):
        super().__init__("横", [MenuItem("one", "ひとつめ"), MenuItem("two", "ふたつめ")])

    def on_action(self, action, inp):
        if action == "ping":
            self.say("ピン")
            return True
        return super().on_action(action, inp)

    def keys_help(self):
        return [f"{self.app.key_reading('ping')}で音を鳴らします"]


def test_pad_directions(tmp_path):
    app = make_app(tmp_path, actions=[Action("ping", "音を鳴らす", "space")])     # パッドのボタンは置かない
    push(app, Sideways())
    assert pad_press(app, "left").last.text == "ピン"                  # パッドの左は、場面が置いた動作
    assert pad_press(app, "right").last.text.startswith("横。ひとつめ")   # 全体の動作（いまの状況）も置ける
    assert press(app, "left").last.text != "ピン"                       # キーボードの矢印は変えない
    assert pad_press(app, "down").last.text == "ふたつめ"                # 上下はそのまま
    app.pad.button(0, "left", True)                                     # 押し続けてもくり返さない
    said = len(app.speech.log)
    step(app, REPEAT_DELAY + REPEAT_INTERVAL * 3 + 0.01)
    assert [e.text for e in app.speech.log[said:]] == ["ピン"]
    app.pad.button(0, "left", False)
    assert press(app, "f1").last.text.startswith("横。左で音を鳴らします")   # 説明は「左」
    app.pad.removed(0)
    assert press(app, "f1").last.text.startswith("横。スペースで音を鳴らします")
    app.close()


def test_pad_button_wins_over_direction(app):
    push(app, Sideways())
    app.pad.added(0, "テストのパッド")
    assert app.key_reading("ping") == "エックス"          # ボタンがあれば、向きよりボタンで読む


def hold_combo(app, first="back", second="start"):
    """ビューとメニューを一緒に押して離す（first を押したまま second を押す）。最後の操作で読んだ文を返す。"""
    app.pad.button(0, first, True)
    app.pad_update()
    said = len(app.speech.log)
    app.pad.button(0, second, True)
    app.pad_update()
    text = "。".join(e.text for e in app.speech.log[said:])
    app.pad.button(0, second, False)
    app.pad.button(0, first, False)
    app.pad_update()
    return text


def test_button_help(app):
    from audiostage import ButtonHelp
    push(app, Sideways())
    app.pad.added(0, "テストのパッド")
    app.pad.take_notices()
    text = hold_combo(app)
    assert isinstance(app.top, ButtonHelp)
    assert text == "ボタンの説明。パッドのボタンかキーを押すと、何をするかを読みます。ビーを 2 回続けて押すか、エスケープで閉じます"
    r = pad_press(app, "x", "left", "right", "up", "a", "lb", "ls", "back")
    assert [s.text for s in r] == [
        "エックス、音を鳴らす",
        "左、音を鳴らす",                                    # 開いた場面（横）がパッドの左に置いた動作
        "右、いまの状況",
        "上、上へ移る",
        "エー、決める。エンターと同じ",
        "エル ビー、何もしません",
        "左スティックの押し込み、直前の文をもう一度",
        "ビュー、この画面の説明。ビューとメニューを一緒に押すと、ボタンの説明を開いたり閉じたりします",
    ]
    assert isinstance(app.top, ButtonHelp) and app.top.context.title == "横"   # 動作はしない
    assert press(app, "space").last.text == "スペース、音を鳴らす"            # キーも読む
    assert press(app, "q").last.text == "キュー、何もしません"
    r = pad_press(app, "b", "x", "b")                                      # 間に別のボタンを押すと、数え直す
    assert r[0].text == "ビー、戻る。エスケープと同じ。もう一度押すと、ボタンの説明を閉じます"
    assert isinstance(app.top, ButtonHelp)
    r = pad_press(app, "b")
    assert r.last.text.startswith("ボタンの説明を閉じました。横")
    assert isinstance(app.top, Sideways)
    # もう一度開き、ビューとメニュー（順は逆でも）で閉じる。エスケープでも閉じる
    hold_combo(app, "start", "back")
    assert isinstance(app.top, ButtonHelp)
    assert hold_combo(app).startswith("ボタンの説明を閉じました")
    assert isinstance(app.top, Sideways)
    hold_combo(app)
    assert press(app, "escape").last.text.startswith("ボタンの説明を閉じました")
    assert isinstance(app.top, Sideways)


def test_button_help_from_settings(app):
    from audiostage import ButtonHelp, SettingsScreen
    push(app, Pinger())
    push(app, SettingsScreen())
    r = press(app, "end", "confirm")
    assert r[0].text.startswith("ボタンの説明")
    assert r.last.text == "ボタンの説明。キーを押すと、何をするかを読みます。エスケープで閉じます"   # パッドが無いとき
    assert isinstance(app.top, ButtonHelp)
    assert press(app, "f2").last.text == "エフ 2、直前の文をもう一度"
    assert press(app, "left").last.text == "左、左へ。値を変える項目では、値を小さくする"

