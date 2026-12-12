"""音さがし: タイトル、歩く、探る、見つける、一時停止、保存と読み込み、終わり。"""
from __future__ import annotations

import random

import pytest

from audiostage.audio import RecordingBackend
from audiostage.testing import make_app, pad_press, press, step
from oto_sagashi import TitleMenu
from oto_sagashi import make_app as game_app
from oto_sagashi.game import (FIELD, GOAL, MIN_DISTANCE, STEP_INTERVAL, Field, PauseMenu, State,
                              direction_text, new_target, place_text)


def start_game(app):
    app.start(TitleMenu())
    press(app, "confirm")
    assert isinstance(app.top, Field)
    return app.top


def walk_to(app, x, y):
    s = app.top.state
    keys = ["right" if x > s.x else "left"] * abs(x - s.x) + ["up" if y > s.y else "down"] * abs(y - s.y)
    return press(app, *keys)


# --- 部品 ---

@pytest.mark.parametrize("dx, dy, text", [
    (1, 0, "東"), (1, 1, "北東"), (0, 3, "北"), (-2, 2, "北西"), (-1, 0, "西"),
    (-1, -1, "南西"), (0, -1, "南"), (3, -3, "南東"), (5, 1, "東"), (1, 5, "北"),
])
def test_direction_text(dx, dy, text):
    assert direction_text(dx, dy) == text


def test_place_text():
    assert place_text(0, 0) == "まんなか"
    assert place_text(2, 3) == "北へ 3 メートル、東へ 2 メートル"
    assert place_text(-1, 0) == "西へ 1 メートル"


def test_new_target_is_far_and_inside():
    rng = random.Random(5)
    for _ in range(200):
        s = State(x=rng.randint(-FIELD, FIELD), y=rng.randint(-FIELD, FIELD))
        new_target(s, rng)
        assert s.distance() >= MIN_DISTANCE and abs(s.tx) <= FIELD and abs(s.ty) <= FIELD


def test_state_round_trip_and_validation():
    s = State(x=1, y=-2, tx=5, ty=5, found=2, steps=10, probes=3, seconds=12.5)
    assert State.from_dict(s.to_dict()) == s
    for bad in [None, [], {**s.to_dict(), "x": "1"}, {**s.to_dict(), "x": 99}, {**s.to_dict(), "found": GOAL},
                {**s.to_dict(), "steps": True}, {**s.to_dict(), "seconds": -1}]:
        with pytest.raises(ValueError):
            State.from_dict(bad)


# --- タイトル ---

def test_title(app):
    app.start(TitleMenu())
    assert app.speech.log[-1].text == "音さがし。目印の音を探して歩くゲームです。はじめから、5 件中 1 件目"
    r = press(app, "down", "confirm")
    assert r[0].text == "つづきから、選べません"
    assert r[1].text == "保存したデータがありません"


def test_space_chooses_in_menus(app):
    """スペースは遊ぶ場面では「探る」だが、メニューの中では決定のまま。"""
    app.start(TitleMenu())
    press(app, "space")
    assert isinstance(app.top, Field)


def test_quit_from_title(app):
    app.start(TitleMenu())
    press(app, "end", "confirm")
    assert not app.running


# --- 広場 ---

def test_new_game_starts_sounds(app):
    field = start_game(app)
    text = app.speech.log[-1].text
    assert text == "広場。目印の音を 5 つ探します。矢印キーで歩き、スペースで方角と距離を聞きます"
    kinds = {(p.name, p.kind) for p in app.audio.played}
    assert ("bgm", "bgm") in kinds and ("beacon", "play") in kinds
    s = field.state
    assert app.audio.backend.positions.get(field.beacon) is None      # 置いた場所は play の引数
    beacon_call = [c for c in app.audio.backend.calls if c[0] == "play" and c[1] == "beacon"][-1]
    assert beacon_call[2]["position"] == (s.tx, s.ty, 0.0) and beacon_call[2]["loop"] is True


def test_beacon_waits_for_audio(tmp_path):
    class Late(RecordingBackend):
        open = False

        @property
        def ready(self):
            return self.open
    backend = Late()
    app = make_app(tmp_path, factory=lambda root, **kw: game_app(root, seed=1, **kw), audio_backend=backend)
    field = start_game(app)
    assert field.beacon is None
    backend.open = True
    step(app, 0.05)
    assert field.beacon is not None
    assert any(c[0] == "play" and c[1] == "bgm" for c in backend.calls)   # 開く前に決めた BGM も鳴る


def test_walk_moves_listener_and_steps(app):
    field = start_game(app)
    r = press(app, "up", "right")
    assert r[0].sounds == ["step"] and r[0].text == ""
    assert (field.state.x, field.state.y, field.state.steps) == (1, 1, 2)
    assert app.audio.backend.listener == ((1.0, 1.0, 0.0), 0.0)


def test_wall(app):
    field = start_game(app)
    field.state.x = FIELD
    r = press(app, "right")
    assert r.last.text == "壁です" and r.last.sounds == ["ui_edge"]
    assert field.state.x == FIELD and field.state.steps == 0
    assert app.pad.rumbles == []                                # パッドが無ければ震わせない


def test_pad_walks_probes_and_rumbles(app):
    field = start_game(app)
    field.state.tx, field.state.ty = -FIELD, -FIELD           # 歩く先に目印を置かない
    pad_press(app, "up")                                      # 十字キーで歩く
    assert (field.state.x, field.state.y) == (0, 1)
    app.pad.axis(0, "leftx", 1.0)                             # 左スティックでも歩く
    app.pad_update()
    app.pad.axis(0, "leftx", 0.0)
    app.pad_update()
    assert (field.state.x, field.state.y) == (1, 1)
    assert pad_press(app, "x").last.text.endswith("メートル")   # エックスで目印を聞く
    field.state.x = FIELD
    assert pad_press(app, "right").last.text == "壁です"
    assert app.pad.rumbles == [(0.6, 0.6, 120)]               # 壁に当たると震える
    app.settings.set("pad_rumble", False)
    pad_press(app, "right")
    assert len(app.pad.rumbles) == 1                          # 設定で切れる


def test_held_key_is_paced(app):
    field = start_game(app)
    field.state.tx, field.state.ty = -FIELD, -FIELD           # 歩く先に目印を置かない
    from audiostage.scene import make_input
    press(app, "up")
    for _ in range(3):                                         # 80 ミリ秒ごとのくり返し
        app.clock.advance(0.08)
        app.handle(make_input("up", (), app.keymap, repeat=True))
    assert field.state.y == 1 + int(0.24 // STEP_INTERVAL)
    app.clock.advance(STEP_INTERVAL)
    app.handle(make_input("up", (), app.keymap, repeat=True))
    assert field.state.y == 2


def test_probe(app):
    field = start_game(app)
    field.state.tx, field.state.ty = -3, -4
    r = press(app, "probe")
    assert r.last.text == "南西、5 メートル" and field.state.probes == 1


def test_full_verbosity_reads_distance(app):
    app.settings.set("verbosity", "full")
    field = start_game(app)
    field.state.tx, field.state.ty = 0, 6
    assert press(app, "up").last.text == "5 メートル"


def test_find_target(app):
    field = start_game(app)
    old = field.beacon
    s = field.state
    r = walk_to(app, s.tx, s.ty)
    assert r.last.text == "見つけました。あと 4 つです"
    assert "found" in r.last.sounds and "ui_save" in r.last.sounds
    assert s.found == 1 and s.distance() >= MIN_DISTANCE
    assert field.beacon is not None and field.beacon != old
    assert any(c[0] == "stop" and c[1] == old for c in app.audio.backend.calls)
    assert app.saves.load(0).data["found"] == 1


def test_finish(app):
    field = start_game(app)
    s = field.state
    s.found = GOAL - 1
    s.seconds = 125.0
    app.autosave(s.to_dict(), {"found": s.found})
    r = walk_to(app, s.tx, s.ty)
    assert r.last.text.startswith("結果。5 つ全部見つけました、5 件中 1 件目")
    assert app.saves.info(0).state == "empty"
    assert press(app, "4").last.text == "かかった時間 2 分 5 秒"
    assert press(app, "end").last.text == "タイトルへ"
    r = press(app, "confirm")
    assert isinstance(app.top, TitleMenu) and len(app.stack) == 1
    assert not any(c[0] == "play" and c[1] == "bgm" for c in app.audio.backend.calls[-3:])


def test_status(app):
    field = start_game(app)
    press(app, "up", "up", "left")
    assert press(app, "f3").last.text == "広場。いる場所は 北へ 2 メートル、西へ 1 メートル。見つけた数 0、あと 5"


def test_help(app):
    start_game(app)
    text = press(app, "f1").last.text
    assert text.startswith("広場。目印の音を探して歩く場面です。上、下、左、右で、北、南、西、東へ 1 メートル歩きます")
    assert "スペースで目印の方角と距離を聞きます" in text


# --- 一時停止 ---

def test_pause_silences_beacon_and_resume_restores(app):
    field = start_game(app)
    r = press(app, "escape")
    assert isinstance(app.top, PauseMenu) and r.last.text == "一時停止。続ける、5 件中 1 件目"
    assert app.audio.backend.calls[-2][0] == "sound_gain" and app.audio.backend.calls[-2][2]["gain"] == 0.0
    t = field.state.seconds
    step(app, 1.0)
    assert field.state.seconds == t                       # 一時停止の間は時間が進まない
    r = press(app, "confirm")
    assert app.top is field and r.last.text == "広場"
    assert [c for c in app.audio.backend.calls if c[0] == "sound_gain"][-1][2]["gain"] == 1.0
    assert press(app, "escape", "escape").last.text == "広場"   # Esc でも戻る


def test_save_and_continue(app):
    field = start_game(app)
    press(app, "up", "up", "up")
    press(app, "escape", "2", "confirm")                  # 保存する
    r = press(app, "confirm")                             # 1 番
    assert r.last.text == "1 番に保存しました"
    press(app, "escape", "5", "confirm", "up", "confirm")  # タイトルへ戻る、はい
    assert isinstance(app.top, TitleMenu)
    r = press(app, "down", "confirm")
    assert r.last.text.startswith("読み込み。オートセーブ、空き、選べません")
    r = press(app, "down")
    assert r.last.text.startswith("1 番、見つけた数 0、")
    r = press(app, "confirm")
    assert r.last.text == "1 番を読み込みました。広場"
    assert isinstance(app.top, Field) and app.top.state.y == 3 and len(app.stack) == 1


def test_broken_save_data(app):
    app.saves.save(1, {"x": "nope"}, {"found": 0})
    app.start(TitleMenu())
    r = press(app, "down", "confirm", "down", "confirm")
    assert r.last.text == "1 番を読み込みました。[エラー] このデータは中身が読めませんでした。音さがし。つづきから、5 件中 2 件目"
    assert isinstance(app.top, TitleMenu)


# --- 設定 ---

def test_settings_has_beacon_volume(app):
    app.start(TitleMenu())
    press(app, "3", "confirm")
    r = press(app, "3", "left")
    assert r[0].text == "目印の音量、100" and r[1].text == "目印の音量、95"
    assert app.audio.volumes["beacon"] == 95


def test_settings_position_choice(app):
    """設定の「何件中何件目かを読む」を「読まない」にすると、一時停止のメニューを開いても読まない。"""
    app.start(TitleMenu())
    press(app, "3", "confirm")
    r = press(app, "8")
    assert r.last.text == "何件中何件目かを読む、開いたときだけ"
    assert press(app, "right").last.text == "何件中何件目かを読む、読まない"
    assert app.settings.get("menu_position") == "never"
    press(app, "escape", "1", "confirm")
    assert press(app, "escape").last.text == "一時停止。続ける"


def test_settings_from_pause(app):
    start_game(app)
    press(app, "escape", "3", "confirm")
    assert app.top.title_text == "設定"
    press(app, "escape")
    assert isinstance(app.top, PauseMenu)


# --- 英語 ---

def test_english_play_through(tmp_path, monkeypatch):
    """英語で、タイトルから終わりまで遊ぶ。読んだ文に日本語が混ざらない。"""
    import re

    from audiostage import i18n
    monkeypatch.setenv(i18n.ENV_VAR, "en")
    app = make_app(tmp_path / "game", factory=lambda root, **kw: game_app(root, seed=1, **kw))
    assert app.language == "en"
    app.start(TitleMenu())
    press(app, "f1", "down", "down", "confirm", "escape", "down", "confirm")   # 設定を開いて戻り、遊び方を読む
    press(app, "escape", "home", "confirm")
    field = app.top
    assert isinstance(field, Field)
    s = field.state
    press(app, "space", "f1", "f3")
    for _ in range(GOAL):
        walk_to(app, s.tx, s.ty)
        if not isinstance(app.top, Field):
            break
    assert app.top.title_text == "Results"
    press(app, "down", "down", "down", "end")
    said = [x.text for x in app.speech.log]
    assert "Sound Seeker. A game of walking around to find a sound. New game, 1 of 5" in said
    assert any(x.startswith("Results. You found all 5, 1 of 5") for x in said)
    bad = [x for x in said if re.search(r"[　-ヿ㐀-鿿＀-￯]", x)]
    assert not bad, bad
    app.close()


def test_english_texts(monkeypatch):
    from audiostage import i18n
    monkeypatch.setenv(i18n.ENV_VAR, "en")
    i18n.init()
    assert direction_text(1, 1) == "northeast"
    assert place_text(2, 3) == "3 meters north, 2 meters east"
    assert place_text(-1, 0) == "1 meter west"
    assert place_text(0, 0) == "the center"
