"""土台の画面: 設定、キーの割り当て、セーブ枠。"""
from __future__ import annotations

import json

from audiostage import Menu, MenuItem, Scene, SettingsScreen, SlotsScreen, Toggle
from audiostage.screens import KeyConfigScreen
from audiostage.testing import make_app, press, push


def title(app):
    app.start(Menu("タイトル", [MenuItem("a", "あ")]))


# --- 設定 ---

def test_settings_volume(app):
    title(app)
    opened = push(app, SettingsScreen())
    assert opened.text == "設定。全体の音量、100、15 件中 1 件目"
    r = press(app, "down", "right", "right")
    assert r[1].text == "BGM の音量、105" and r[1].sounds == ["ui_sample"]
    assert app.audio.volumes["bgm"] == 110
    saved = json.loads((app.data_dir / "settings.json").read_text(encoding="utf-8"))
    assert saved["volume_bgm"] == 110


def test_settings_edge(app):
    title(app)
    push(app, SettingsScreen())
    r = press(app, "left", "left")      # 全体の音量 100 → 95 → 90
    app.settings.set("volume_master", 0)
    r = press(app, "left")
    assert r.last.text == "全体の音量、0" and r.last.sounds == ["ui_edge"]


def test_settings_choice_with_enter(app):
    title(app)
    push(app, SettingsScreen())
    menu = app.top
    menu.select_key("duck_db")
    r = press(app, "confirm")
    assert r.last.text == "読み上げ中に BGM と環境音を下げる、大きく" and r.last.sounds == ["ui_move"]
    r = press(app, "confirm")
    assert r.last.text == "読み上げ中に BGM と環境音を下げる、下げない"
    assert app.audio.duck_db == 0
    r = press(app, "left")
    assert r.last.text.endswith("下げない") and r.last.sounds == ["ui_edge"]


def test_settings_range_enter_explains(app):
    title(app)
    push(app, SettingsScreen())
    assert press(app, "confirm").last.text == "左と右で変えます"


def test_settings_game_toggle(tmp_path):
    app = make_app(tmp_path, settings_items=[Toggle("hints", "ヒント", True)])
    title(app)
    push(app, SettingsScreen(keys=["hints"], with_key_config=False))
    r = press(app, "confirm", "right")
    assert [s.text for s in r] == ["ヒント、切", "ヒント、入"]


def test_settings_survive_restart(tmp_path):
    app = make_app(tmp_path)
    app.settings.set("verbosity", "brief")
    app.save_settings()
    app2 = make_app(tmp_path)
    assert app2.settings["verbosity"] == "brief" and app2.speech.verbosity == "brief"


def test_settings_save_failure_is_reported(app, monkeypatch):
    title(app)
    push(app, SettingsScreen())
    monkeypatch.setattr(app.settings, "save", lambda path=None: False)
    r = press(app, "right")
    assert "[エラー] 設定を保存できませんでした" in r.last.text and "ui_error" in r.last.sounds


# --- キーの割り当て ---

def open_keys(app):
    title(app)
    push(app, SettingsScreen())
    app.top.select_key("key_config")
    return press(app, "confirm").last


def test_key_config_list(app):
    opened = open_keys(app)
    assert opened.text == "キーの割り当て。この画面の説明、エフ 1、5 件中 1 件目"
    r = press(app, "end")
    assert r.last.text == "すべて元に戻す、選べません"
    assert press(app, "confirm").last.text == "いまは元のままです"


def test_rebind_and_swap(app):
    open_keys(app)
    press(app, "4")                                  # いまの状況、エフ 3
    r = press(app, "confirm")
    assert r.last.text.startswith("いまの状況に割り当てるキーを押してください")
    r = press(app, "f1")                             # F1 も App に取られず、ここへ届く
    assert r.last.text == ("いまの状況を エフ 1 にしました。この画面の説明は エフ 3 になりました。"
                           "キーの割り当て。いまの状況、エフ 1、5 件中 4 件目")
    assert app.keymap.key_for("status") == "f1"
    saved = json.loads((app.data_dir / "keys.json").read_text(encoding="utf-8"))
    assert saved["keys"]["status"] == "f1" and saved["keys"]["help"] == "f3"
    # 新しいキーで効く
    assert press(app, "f1").last.text.startswith("キーの割り当て。いまの状況")


def test_rebind_refuses(app):
    open_keys(app)
    press(app, "confirm")
    r = press(app, "f10", "ctrl+a", "left shift", "return")
    assert r[0].text == "F10 は Windows が先に使います。ほかのキーを押してください"
    assert r[0].sounds == ["ui_error"]
    assert r[1].text.startswith("Ctrl と Alt との組み合わせには割り当てません")
    assert r[2].text == ""                          # Shift だけは、続けて押すキーを待つ
    assert r[3].text.startswith("エンター は 移動と決定と戻るに使います")
    r = press(app, "shift+f5")
    assert r.last.text.startswith("この画面の説明を シフト + エフ 5 にしました")


def test_rebind_cancel(app):
    open_keys(app)
    press(app, "confirm")
    r = press(app, "escape")
    assert r.last.text.startswith("やめました。キーの割り当て") and app.keymap.is_default()


def test_reset_all(app):
    open_keys(app)
    press(app, "confirm", "f5", "end", "confirm")
    assert app.top.title_text == "キーの割り当てを、すべて元に戻しますか"
    r = press(app, "up", "confirm")
    assert r.last.text.startswith("キーの割り当てを元に戻しました")
    assert app.keymap.is_default()


# --- セーブ枠 ---

def slots_app(tmp_path):
    return make_app(tmp_path, describe_save=lambda meta: meta.get("place", ""), save_slots=3)


def test_save_to_empty_and_overwrite(tmp_path):
    app = slots_app(tmp_path)
    state = {"place": "村"}
    title(app)
    opened = push(app, SlotsScreen("save", get_state=lambda: ({"n": 1}, dict(state))))
    assert opened.text == "保存。1 番、空き、3 件中 1 件目"
    r = press(app, "confirm")
    assert r.last.text == "1 番に保存しました" and r.last.sounds == ["ui_confirm", "ui_save"]
    state["place"] = "森"
    r = press(app, "confirm")
    assert "上書きしますか。いいえ" in r.last.text
    r = press(app, "confirm")                       # いいえ
    assert app.saves.info(1).meta == {"place": "村"}
    press(app, "confirm", "up", "confirm")          # はい
    assert app.saves.info(1).meta == {"place": "森"}


def test_load_closes_and_hands_over(tmp_path):
    app = slots_app(tmp_path)
    app.saves.save(2, {"hp": 7}, {"place": "村"})
    got = []

    class Game(Scene):
        title = "村の広場"

    def loaded(save):
        got.append(save.data)
        app.reset(Game())
    title(app)
    opened = push(app, SlotsScreen("load", on_loaded=loaded))
    assert opened.text == "読み込み。オートセーブ、空き、選べません、4 件中 1 件目"
    r = press(app, "confirm")
    assert r.last.text == "空きです" and r.last.sounds == ["ui_error"]
    r = press(app, "3", "confirm")
    assert r.last.text == "2 番を読み込みました。村の広場"
    assert got == [{"hp": 7}] and len(app.stack) == 1 and app.top.title == "村の広場"


def test_load_broken_and_recovered(tmp_path):
    app = slots_app(tmp_path)
    app.saves.save(1, {"n": 1})
    app.saves.save(1, {"n": 2})
    (app.saves.folder / "slot01.json").write_bytes(b"{")
    (app.saves.folder / "slot02.json").write_bytes(b"{")
    got = []
    title(app)
    push(app, SlotsScreen("load", on_loaded=lambda s: got.append(s.data)))
    r = press(app, "3")
    assert r.last.text == "2 番、読み込めないデータ、選べません"
    assert press(app, "confirm").last.text == "壊れていて読み込めません"
    r = press(app, "2", "confirm")
    assert r.last.text.startswith("[警告] 保存のファイルが壊れていたので、1 つ前の保存から読み込みました")
    assert got == [{"n": 1}]


def test_autosave(app):
    assert app.autosave({"n": 3}, {"place": "村"})
    assert app.saves.info(0).state == "ok"
    assert app.audio.played[-1].name == "ui_save"
