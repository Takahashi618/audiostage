"""App: どの画面でも効くキー、終わり方、時間、読み上げ中に下げる処理、場面の切り替え。"""
from __future__ import annotations

from audiostage import Action, App, Menu, MenuItem, Scene, noise_mark_action
from audiostage.audio import RecordingBackend
from audiostage.speech import estimate_seconds
from audiostage.testing import FakeClock, make_app, press, push, step


class Game(Scene):
    title = "広場"
    help_text = "音のする方へ歩きます"

    def __init__(self):
        self.t = 0.0
        self.pinged = 0

    def update(self, dt):
        self.t += dt

    def on_action(self, action, inp):
        if action == "ping":
            self.pinged += 1
            self.say("ピン")
            return True
        return super().on_action(action, inp)

    def status_text(self):
        return f"広場、{self.pinged} 回"


def game_app(tmp_path, **kw):
    return make_app(tmp_path, actions=[Action("ping", "音を鳴らす", "space")], **kw)


def test_rng_seed(tmp_path):
    a = make_app(tmp_path / "a", seed=3)
    b = make_app(tmp_path / "b", seed=3)
    assert [a.rng.random() for _ in range(3)] == [b.rng.random() for _ in range(3)]
    assert make_app(tmp_path / "c").rng is not None


def test_start_reads_title(app):
    app.start(Game())
    assert app.speech.log[-1].text == "広場"


def test_help_repeat_status(tmp_path):
    app = game_app(tmp_path)
    app.start(Game())
    r = press(app, "f1")
    assert r.last.text.startswith("広場。音のする方へ歩きます。エスケープを 2 回押すと終わります。エフ 1でこの説明")
    press(app, "ping")
    assert press(app, "f2").last.text == "ピン"
    assert press(app, "shift+f2").last.text.startswith("広場。音のする方へ")
    assert press(app, "f3").last.text == "広場、1 回"


def test_noise_mark(tmp_path, caplog):
    """ノイズの印: ゲームが足したときだけ効き、ログに直前の音の記録を残して、印の番号を読む。"""
    import logging
    app = make_app(tmp_path, actions=[Action("ping", "音を鳴らす", "space"), noise_mark_action()])
    app.start(Game())
    app.audio.play_ui("ui_move")
    with caplog.at_level(logging.WARNING, logger="audiostage"):
        r = press(app, "f11")
    assert r.last.text == "ノイズの印 1 を付けました" and app.noise_marks == 1
    msg = [x.getMessage() for x in caplog.records if x.getMessage().startswith("ノイズの印 1（Game）: ")]
    assert len(msg) == 1 and "ui_move（ui、合成 " in msg[0] and "音の出口は開いていません" in msg[0]
    assert press(app, "f11").last.text == "ノイズの印 2 を付けました"
    plain = game_app(tmp_path / "b")                 # 足していないゲームでは、F11 は何もしない
    plain.start(Game())
    press(plain, "f11")
    assert plain.noise_marks == 0


def test_game_action_by_key(tmp_path):
    app = game_app(tmp_path)
    game = Game()
    app.start(game)
    press(app, "space", "space")
    assert game.pinged == 2


def test_quit_needs_two_presses(app):
    quit_called = []
    app.on_quit = lambda: quit_called.append(1)
    app.start(Game())
    r = press(app, "escape")
    assert r.last.text == "もう一度 エスケープで終わります" and app.running
    r = press(app, "escape")
    assert r.last.text == "終わります" and not app.running and quit_called == [1]
    r = press(app, "escape", "f1")                  # 終わった後は何もしない
    assert r.text == "" and r.sounds == []


def test_quit_cancelled_by_other_key(app):
    app.start(Game())
    press(app, "escape", "f3", "escape")
    assert app.running


def test_quit_window_expires(app):
    app.start(Game())
    press(app, "escape")
    app.clock.advance(3.5)
    press(app, "escape")
    assert app.running


def test_modifier_alone_keeps_quit_armed(app):
    app.start(Game())
    press(app, "escape", "left shift", "escape")
    assert not app.running


def test_back_pops_with_sound(app):
    app.start(Menu("タイトル", [MenuItem("a", "あ")]))
    push(app, Game())
    r = press(app, "escape")
    assert r.last.sounds == ["ui_cancel"] and r.last.text == "タイトル。あ、1 件中 1 件目"


def test_scene_changes_wait_until_key_is_done(app):
    order = []

    class A(Scene):
        title = "A"

        def on_action(self, action, inp):
            if action == "confirm":
                self.app.push(B())
                order.append(("A handled", len(self.app.stack)))
                return True
            return super().on_action(action, inp)

    class B(Scene):
        title = "B"

        def on_enter(self):
            order.append("B entered")
            super().on_enter()
    app.start(A())
    r = press(app, "confirm")
    assert order == [("A handled", 1), "B entered"] and r.last.text == "B"


def test_reset_closes_everything(app):
    left = []

    class S(Scene):
        def __init__(self, name):
            self.title = name

        def on_leave(self):
            left.append(self.title)
    app.start(S("一"))
    push(app, S("二"))
    app.reset(S("三"))
    step(app, 0.02)
    assert left == ["二", "一"] and [s.title for s in app.stack] == ["三"]


def test_first_line_not_cut_by_next(app):
    """続けて読ませると前の文が切れる（プロローグの 1 行目が消える）不具合を防ぐ: 1 回で読む。"""
    class Prologue(Scene):
        def on_enter(self):
            self.say("むかしむかし")
            self.say("ある村に")
    app.start(Prologue())
    assert app.reader.spoken == [("むかしむかし。ある村に", True)]


def test_polite_event_during_step(app):
    class Timer(Scene):
        title = "待つ"

        def __init__(self):
            self.t = 0.0

        def update(self, dt):
            self.t += dt
            if self.t >= 1.0 and self.t - dt < 1.0:
                self.say("1 秒たちました", polite=True)
    app.start(Timer())
    r = step(app, 1.1)
    assert r.text == "1 秒たちました" and r.said[0].interrupt is False


def test_pauses_world(app):
    game = Game()
    app.start(game)
    step(app, 0.5)
    assert 0.49 < game.t < 0.51

    class Overlay(Scene):
        pauses_world = False
    push(app, Overlay())
    step(app, 0.5)
    assert 0.99 < game.t < 1.01                    # 下の場面も進む
    app.pop()
    step(app, 0.01)
    push(app, Menu("止める", [MenuItem("a", "あ")]))
    before = game.t
    step(app, 0.5)
    assert game.t == before                        # メニューが上にある間は止まる


def test_ducking_while_speaking(app):
    app.start(Game())
    step(app, 0.02)
    held = app.audio.backend.held
    assert held == {"bgm": True, "ambient": True}  # 題名を読んでいる
    step(app, estimate_seconds("広場") + 0.1)
    assert held == {"bgm": False, "ambient": False}
    press(app, "f1")
    step(app, 0.02)
    assert held["bgm"] is True


def test_ducking_off_setting(app):
    app.settings.set("duck_db", 0)
    app.start(Game())
    step(app, 0.1)
    assert app.audio.backend.held == {} and app.audio.backend.ducking == {}


def test_ducking_trusts_reader_answer(app):
    app.reader.speaking = True
    app.start(Game())
    step(app, 5.0)
    assert app.audio.backend.held["bgm"] is True
    app.reader.speaking = False
    step(app, 0.02)
    assert app.audio.backend.held["bgm"] is False


def test_audio_failure_warned_once(tmp_path):
    class Failed(RecordingBackend):
        failed = "OSError: no device"

        @property
        def ready(self):
            return False
    app = make_app(tmp_path, audio_backend=Failed())
    app.start(Game())
    r = step(app, 0.1)
    assert r.text == "[警告] 音を出せませんでした。音なしで続けます" and r.said[0].interrupt is False
    assert step(app, 0.1).text == ""


def test_settings_reach_audio_and_speech(app):
    app.settings.set("volume_master", 50)
    app.settings.set("volume_se", 60)
    app.settings.set("speech_rate", "fast")
    app.audio.update()
    assert app.audio.backend.group_gains["se"] == 0.3
    assert app.speech.rate == "fast"


def test_is_held(tmp_path):
    app = game_app(tmp_path)
    app.held_keys.add("space")
    assert app.is_held("ping") and not app.is_held("up")
    app.held_keys.add("up")
    assert app.is_held("up")


def test_close_closes_audio(app):
    app.close()
    assert app.audio.backend.calls[-1][0] == "close"


def test_plain_app_uses_given_clock(tmp_path):
    clock = FakeClock(5.0)
    app = App("x", tmp_path, speaker=make_app(tmp_path / "y").speaker,
              audio_backend=RecordingBackend(), clock=clock)
    assert app.clock() == 5.0


def test_audio_latency_reaches_backend(tmp_path, monkeypatch):
    """App(audio_latency=...) は、音の出口（AudiospaceBackend）を開く引数に届く。既定は "low"。"""
    import audiostage.app as app_mod
    made = []

    def fake(**kw):
        made.append(kw)
        return RecordingBackend()

    monkeypatch.setattr(app_mod, "AudiospaceBackend", fake)
    speaker = make_app(tmp_path / "y").speaker
    App("x", tmp_path, speaker=speaker)
    App("x", tmp_path, speaker=speaker, audio_latency=0.05)
    assert made == [{"latency": "low"}, {"latency": 0.05}]


def test_broken_settings_and_keys_are_reported(tmp_path):
    app = make_app(tmp_path)
    app.settings.set("volume_bgm", 40)
    app.save_settings()
    app.settings.set("volume_bgm", 60)
    app.save_settings()
    (app.data_dir / "settings.json").write_bytes(b"{")
    (app.data_dir / "keys.json").write_bytes(b"[")
    app2 = make_app(tmp_path)
    app2.start(Game())
    text = app2.speech.log[-1].text
    assert text == ("[警告] 設定のファイルが壊れていたので、1 つ前に保存したものを使います。"
                    "[警告] キーの割り当てのファイルが壊れていたので、最初の状態で始めます。広場")
    assert app2.settings["volume_bgm"] == 40


def test_no_warning_on_first_start(app):
    app.start(Game())
    assert app.speech.log[-1].text == "広場"
