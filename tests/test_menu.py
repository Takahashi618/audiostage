"""メニューと小さな画面（確認、数、文）。"""
from __future__ import annotations

from audiostage import Confirm, Menu, MenuItem, Quantity, Scene, TextScreen
from audiostage.testing import hold, press, push


def items(n, **kw):
    return [MenuItem(f"k{i}", f"項目{i}", **kw) for i in range(1, n + 1)]


def test_open_reads_title_intro_and_position(app):
    app.start(Menu("道具", items(3), intro="使う物を選びます"))
    assert app.speech.log[-1].text == "道具。使う物を選びます。項目1、3 件中 1 件目"
    assert "ui_open" in [p.name for p in app.audio.played]


def test_move_and_wrap(app):
    app.start(Menu("m", items(3)))
    r = press(app, "down", "down", "down", "up")
    assert [s.text for s in r] == ["項目2", "項目3", "項目1", "項目3"]
    assert [s.sounds for s in r] == [["ui_move"], ["ui_move"], ["ui_edge"], ["ui_edge"]]


def test_land_sound_hook(app):
    """land_sound はどの動き方で乗っても呼ばれ、回ったかを知らされる。"""
    calls = []

    class Notes(Menu):
        def land_sound(self, item, wrapped):
            calls.append((item.key, wrapped))
            self.play_ui("ui_edge" if wrapped else "ui_sample")

    app.start(Notes("m", items(12)))
    r = press(app, "down", "up", "up", "end", "home", "page_down", "5")
    assert calls == [("k2", False), ("k1", False), ("k12", True), ("k1", False), ("k11", False), ("k5", False)]
    assert r[0].sounds == ["ui_sample"] and r[2].sounds == ["ui_edge"]
    # End で今いる項目: 乗り直していないので呼ばず、端の音で読み直す
    assert r[3].sounds == ["ui_edge"] and r[3].text == "項目12"


def test_held_key_stops_at_edge(app):
    """押し続けたときは回らない。端で ui_edge を 1 回だけ鳴らし、後は黙る。離して押し直せば回る。"""
    app.start(Menu("m", items(3)))
    r = hold(app, "down", 4)
    assert [s.text for s in r] == ["項目2", "項目3", "", "", ""]
    assert [s.sounds for s in r] == [["ui_move"], ["ui_move"], ["ui_edge"], [], []]
    r = press(app, "down")
    assert r.last.text == "項目1" and r.last.sounds == ["ui_edge"]
    r = hold(app, "up", 2)
    assert [s.text for s in r] == ["項目3", "項目2", "項目1"]
    r = hold(app, "page_up", 2)
    assert [s.sounds for s in r] == [["ui_edge"], ["ui_edge"], []]
    assert r[0].text == "項目1" and r[1].text == "" and app.top.index == 0


def test_held_key_on_one_item(app):
    app.start(Menu("m", items(1)))
    r = hold(app, "down", 2)
    assert [s.sounds for s in r] == [["ui_edge"], ["ui_edge"], []]


def test_no_wrap_stops_and_rereads(app):
    app.start(Menu("m", items(2), wrap=False))
    r = press(app, "up", "end", "end")
    assert r[0].text == "項目1" and r[0].sounds == ["ui_edge"]
    assert r[1].text == "項目2" and r[2].sounds == ["ui_edge"]


def test_page_and_digits(app):
    app.start(Menu("m", items(25)))
    r = press(app, "page_down", "page_down", "page_down", "page_down", "page_up", "3", "[9]", "home")
    assert [s.text for s in r] == ["項目11", "項目21", "項目25", "項目25", "項目15", "項目3", "項目9", "項目1"]
    assert r[3].sounds == ["ui_edge"]


def test_digit_beyond_items(app):
    app.start(Menu("m", items(2)))
    assert press(app, "5").last.text == "5 番目の項目はありません"


def test_position_setting(app):
    """「何件中何件目かを読む」: いつも、開いたときだけ（既定）、読まない。F3 はいつも読む。"""
    assert app.settings.get("menu_position") == "open"
    app.start(Menu("m", items(3)))
    assert app.speech.log[-1].text == "m。項目1、3 件中 1 件目"
    assert press(app, "down").last.text == "項目2"

    app.settings.set("menu_position", "always")
    assert press(app, "down").last.text == "項目3、3 件中 3 件目"
    assert press(app, "end").last.text == "項目3、3 件中 3 件目"        # 端で読み直すときも

    app.settings.set("menu_position", "never")
    assert press(app, "up").last.text == "項目2"
    assert push(app, Menu("n", items(2))).text == "n。項目1"
    assert press(app, "escape").last.text == "m。項目2"                # 戻ったときも
    assert press(app, "f3").last.text == "m。項目2、3 件中 2 件目"


def test_position_does_not_follow_verbosity(app):
    app.settings.set("verbosity", "full")
    app.start(Menu("m", items(3)))
    assert press(app, "down").last.text == "項目2"
    app.settings.set("verbosity", "brief")
    assert push(app, Menu("n", items(2))).text == "n。項目1、2 件中 1 件目"


def test_choose_and_space(app):
    picked = []
    app.start(Menu("m", [MenuItem("a", "あ", on_select=lambda: picked.append("a"))]))
    r = press(app, "confirm", "space")
    assert picked == ["a", "a"] and r[0].sounds == ["ui_confirm"]


def test_disabled_item(app):
    picked = []
    app.start(Menu("m", [MenuItem("a", "あ", on_select=lambda: picked.append("a"),
                                  enabled=lambda: False, disabled_reason="お金が足りません")]))
    assert "あ、選べません" in app.speech.log[-1].text
    r = press(app, "confirm")
    assert picked == [] and r.last.text == "お金が足りません" and r.last.sounds == ["ui_error"]


def test_adjust_item(app):
    value = [3]

    def adj(step):
        value[0] += step
        app.speech.say(f"値、{value[0]}")
    app.start(Menu("m", [MenuItem("v", lambda: f"値、{value[0]}", on_adjust=adj)]))
    assert press(app, "right", "right", "left").text == "値、4。値、5。値、4"
    assert press(app, "confirm").last.text == "左と右で変えます"


def test_item_without_action_rereads(app):
    app.start(Menu("m", [MenuItem("a", "読むだけ")]))
    assert press(app, "confirm").last.text == "読むだけ"


def test_set_items_keeps_selection_by_key(app):
    m = Menu("m", items(3))
    app.start(m)
    press(app, "down", "down")
    m.set_items([MenuItem("k3", "項目3"), MenuItem("k1", "項目1")])
    assert m.current.key == "k3"
    m.set_items([MenuItem("x", "x")])
    assert m.index == 0


def test_empty_menu(app):
    app.start(Menu("空", []))
    assert "項目がありません" in app.speech.log[-1].text
    assert press(app, "down").last.text == "項目がありません"


def test_back_returns_to_previous(app):
    app.start(Menu("上", items(2)))
    opened = push(app, Menu("下", items(2)))
    r = press(app, "back")
    assert r.last.text == "上。項目1、2 件中 1 件目" and r.last.sounds == ["ui_cancel"]


def test_confirm_starts_on_no(app):
    said = []
    app.start(Menu("上", items(1)))
    opened = push(app, Confirm("消しますか", on_yes=lambda: said.append("yes"), on_no=lambda: said.append("no")))
    assert opened.text == "消しますか。いいえ、2 件中 2 件目"
    press(app, "confirm")
    assert said == ["no"] and isinstance(app.top, Menu) and app.top.title == "上"


def test_confirm_yes_and_escape(app):
    said = []
    app.start(Menu("上", items(1)))
    opened = push(app, Confirm("消しますか", on_yes=lambda: said.append("yes")))
    press(app, "up", "confirm")
    assert said == ["yes"] and len(app.stack) == 1
    opened = push(app, Confirm("消しますか", on_yes=lambda: said.append("yes2")))
    r = press(app, "escape")
    assert said == ["yes"] and len(app.stack) == 1 and r.last.sounds == ["ui_cancel"]


def test_quantity(app):
    done = []
    app.start(Menu("上", items(1)))
    opened = push(app, Quantity("いくつ", 1, 30, on_done=done.append, unit="個", value=5))
    assert opened.text.startswith("いくつ。5個") and opened.sounds == ["ui_open"]
    r = press(app, "right", "up", "up", "up", "down", "home", "left", "end", "f3", "confirm")
    assert [s.text for s in r[:8]] == ["6個", "16個", "26個", "30個", "20個", "1個", "1個", "30個"]
    assert r[6].sounds == ["ui_edge"]
    assert r[8].text == "いくつ。30個"
    assert done == [30] and len(app.stack) == 1


def test_quantity_cancel(app):
    cancelled = []
    app.start(Menu("上", items(1)))
    opened = push(app, Quantity("いくつ", 1, 3, on_done=lambda v: None, on_cancel=lambda: cancelled.append(1)))
    press(app, "back")
    assert cancelled == [1] and len(app.stack) == 1


def test_text_screen(app):
    closed = []
    app.start(Menu("上", items(1)))
    opened = push(app, TextScreen("結果", ["勝ちました", "金貨 5 枚"], on_close=lambda: closed.append(1)))
    assert opened.text == "結果。勝ちました、2 件中 1 件目"
    r = press(app, "down", "down", "back")
    assert r[0].text == "金貨 5 枚" and r[1].sounds == ["ui_edge"]
    assert closed == [1] and len(app.stack) == 1


def test_text_screen_button(app):
    """button を渡すと最後に項目が付き、それを選んでも Esc でも閉じて on_close を呼ぶ。"""
    closed = []
    app.start(Menu("上", items(1)))
    opened = push(app, TextScreen("結果", ["勝ちました"], on_close=lambda: closed.append(1), button="次へ"))
    assert opened.text == "結果。勝ちました、2 件中 1 件目"
    r = press(app, "down", "confirm")
    assert r[0].text == "次へ" and r[1].sounds[0] == "ui_confirm"
    assert closed == [1] and len(app.stack) == 1 and app.top.title == "上"
    push(app, TextScreen("結果", ["負けました"], on_close=lambda: closed.append(2), button="次へ"))
    press(app, "back")
    assert closed == [1, 2] and len(app.stack) == 1


def test_text_screen_close_then_reset(app):
    """閉じた後に reset で次の画面へ移れる（結果の画面を、遊ぶ画面と入れ替えて出したとき）。"""
    app.start(Menu("遊ぶ", items(1)))
    app.replace(TextScreen("結果", ["勝ちました"], on_close=lambda: app.reset(Menu("次", items(2))), button="次へ"))
    app._apply_ops()
    assert [s.title for s in app.stack] == ["結果"]
    press(app, "down")
    r = press(app, "confirm")
    assert r.last.text.startswith("次。項目1") and [s.title for s in app.stack] == ["次"]


def test_menu_on_back_callback(app):
    called = []
    app.start(Menu("m", items(1), on_back=lambda: called.append(1)))
    press(app, "back")
    assert called == [1] and app.running


def test_scene_default_keys_help(app):
    class Game(Scene):
        title = "広場"
    app.start(Game())
    assert "エスケープを 2 回押すと終わります" in press(app, "help").last.text
    opened = push(app, Game())
    assert "エスケープで戻ります" in press(app, "help").last.text
