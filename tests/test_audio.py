"""音の系統、BGM、読み上げ中に下げる処理（記録する出口で）。"""
from __future__ import annotations

import numpy as np
import pytest

from audiostage import sounds
from audiostage.audio import DUCKED, Audio, RecordingBackend


class LateBackend(RecordingBackend):
    """まだ開いていない出口。"""

    def __init__(self):
        super().__init__()
        self.open = False

    @property
    def ready(self):
        return self.open


def test_group_gain_is_category_times_master():
    a = Audio(backend=RecordingBackend())
    a.update()
    a.set_volume("master", 50)
    a.set_volume("bgm", 80)
    assert a.backend.group_gains["bgm"] == pytest.approx(0.4)
    assert a.backend.group_gains["ui"] == pytest.approx(0.5)


def test_game_categories():
    a = Audio(backend=RecordingBackend(), categories=["voice"])
    a.update()
    assert "voice" in a.volumes and "voice" in a.backend.group_gains
    a.play("ui_move", "voice")
    with pytest.raises(KeyError):
        a.play("ui_move", "nothing")


def test_ducking_follows_speech():
    a = Audio(backend=RecordingBackend())
    a.update()
    assert all(a.backend.ducking[c] == -12 for c in DUCKED)
    a.set_ducked(True)
    assert all(a.backend.held[c] for c in DUCKED)
    a.set_ducked(False)
    assert not any(a.backend.held[c] for c in DUCKED)
    assert "se" not in a.backend.ducking and "ui" not in a.backend.ducking   # 効果音は下げない


def test_duck_zero_means_never():
    a = Audio(backend=RecordingBackend())
    a.update()
    a.set_duck_db(0)
    assert a.backend.ducking == {}
    a.set_ducked(True)
    assert a.backend.held == {}
    with pytest.raises(ValueError):
        a.set_duck_db(3)


def test_before_open_effects_dropped_bgm_kept():
    b = LateBackend()
    a = Audio(backend=b)
    a.set_volume("bgm", 70)
    a.play_bgm("ui_sample")
    a.play_ui("ui_move")
    assert [p.dropped for p in a.played] == [True, True]
    assert a.bgm == "ui_sample"
    a.update()
    assert b.calls == []
    b.open = True
    a.update()
    assert b.group_gains["bgm"] == pytest.approx(0.7)
    plays = [c for c in b.calls if c[0] == "play"]
    assert len(plays) == 1 and plays[0][2]["loop"] is True and plays[0][2]["reverb_send"] == 0.0
    assert a.bgm == "ui_sample"


def test_bgm_same_name_not_restarted():
    a = Audio(backend=RecordingBackend())
    a.update()
    a.play_bgm("ui_sample", fade_ms=500)
    a.play_bgm("ui_sample")
    assert len([c for c in a.backend.calls if c[0] == "play"]) == 1
    fade = [c for c in a.backend.calls if c[0] == "sound_gain"]
    assert fade and fade[0][2]["ramp_ms"] == 500       # 音量 0 から上げる
    a.play_bgm("ui_open")
    assert any(c[0] == "stop" for c in a.backend.calls)
    assert a.played[-1].kind == "bgm" and a.bgm == "ui_open"
    a.stop_bgm()
    assert a.bgm is None


def test_ambient():
    a = Audio(backend=RecordingBackend())
    a.update()
    a.play_ambient("ui_sample")
    a.play_ambient("ui_sample")
    assert [p.kind for p in a.played] == ["ambient"]
    a.stop_ambient()


def test_missing_sound_does_not_crash():
    a = Audio(backend=RecordingBackend())
    a.update()
    assert a.play("no_such_sound") is None
    assert a.played[-1].dropped
    assert not a.exists("no_such_sound")


def test_file_found_before_synth(tmp_path):
    (tmp_path / "ui_move.ogg").write_bytes(b"x")
    a = Audio([tmp_path], backend=RecordingBackend())
    a.update()
    assert a.find("ui_move") == tmp_path / "ui_move.ogg"
    a.play_ui("ui_move")
    assert a.played[-1].dropped is False


def test_sample_master_uses_ui_group():
    a = Audio(backend=RecordingBackend())
    a.update()
    a.sample("master")
    a.sample("bgm")
    assert [c[1] for c in a.backend.calls if c[0] == "play_ui"] == ["ui", "bgm"]


def test_backend_error_does_not_crash():
    class Broken(RecordingBackend):
        def play_ui(self, *a, **k):
            raise RuntimeError("device lost")
    a = Audio(backend=Broken())
    a.update()
    assert a.play_ui("ui_move") is None


@pytest.mark.parametrize("name", sounds.NAMES)
def test_synth_sounds(name):
    data = sounds.synth(name, 48000)
    assert data.dtype == np.float32 and data.ndim == 1 and 0 < len(data) < 48000
    assert np.max(np.abs(data)) <= 1.0
    assert abs(data[0]) < 0.05 and abs(data[-1]) < 0.05      # 端は小さく（ぷつっと鳴らない）


def test_add_sound_and_file_wins(tmp_path):
    made = []

    def beep(rate):
        made.append(rate)
        return np.zeros(rate // 10, dtype=np.float32)
    a = Audio([tmp_path], backend=RecordingBackend())
    a.update()
    a.add_sound("beep", beep)
    assert a.exists("beep")
    a.play("beep")
    a.play("beep")
    assert made == [48000] and a.played[-1].dropped is False     # 1 回だけ作る
    (tmp_path / "beep.wav").write_bytes(b"x")
    a2 = Audio([tmp_path], backend=RecordingBackend())
    a2.update()
    a2.add_sound("beep", beep)
    a2.play("beep")
    assert made == [48000]                                         # ファイルがあれば作らない


def test_play_synth_makes_once(tmp_path):
    """遊びの中で名前を作る音: 初めてなら足して鳴らし、2 回目からは前に作った音を使う。ファイルがあればファイル。"""
    made = []

    def tone(rate, f=440):
        made.append(f)
        return np.zeros(rate // 10, dtype=np.float32)
    a = Audio([tmp_path], backend=RecordingBackend())
    a.update()
    a.play_synth("chord_60_64", lambda rate: tone(rate, 1), "se", gain=0.5)
    a.play_synth("chord_60_64", lambda rate: tone(rate, 2), "se")
    a.play_synth("chord_60_67", lambda rate: tone(rate, 3), "se")
    assert made == [1, 3]
    assert [p.name for p in a.played] == ["chord_60_64", "chord_60_64", "chord_60_67"]
    assert a.played[0].options == {"gain": 0.5}
    (tmp_path / "chord_62.wav").write_bytes(b"x")
    a.play_synth("chord_62", lambda rate: tone(rate, 4), "se")
    assert made == [1, 3]                                          # ファイルがあれば作らない


def test_cut_stops_previous_of_same_name():
    """cut に名前を付けると、同じ名前で前に鳴らした音を 30 ミリ秒で消してから鳴らす。名前がちがえば消さない。"""
    a = Audio(backend=RecordingBackend())
    a.update()
    b = a.backend
    h1 = a.play("ui_move", "se", cut="card")
    h2 = a.play("ui_edge", "se", cut="card")
    h3 = a.play("ui_move", "se", cut="chord")
    a.play("ui_move", "se")                                            # cut なしは何も消さない
    h5 = a.play_synth("tone", lambda rate: np.zeros(10, dtype=np.float32), "se", cut="card", cut_fade_ms=15)
    stops = [c for c in b.calls if c[0] == "stop"]
    assert stops == [("stop", h1, {"fade_ms": 30.0}), ("stop", h2, {"fade_ms": 15})]
    assert h3 not in [s[1] for s in stops] and h5 is not None
    assert a.played[0].options == {"cut": "card"} and a.played[3].options == {}
    assert all("cut" not in c[2] for c in b.calls if c[0] == "play")  # audiospace には渡さない


def test_health_line_and_close_log(caplog):
    """閉じるときに、audiospace が数えた途切れ・処理の時間・頭打ちを 1 文でログに書く。"""
    import logging
    from types import SimpleNamespace
    from audiostage.audio import AudiospaceBackend

    closed = []
    eng = SimpleNamespace(limited_blocks=4, source_errors=0, last_source_error="")
    player = SimpleNamespace(engine=eng, silent=False, budget_ms=10.6667, callbacks=5625, underruns=2,
                             mean_ms=0.21, worst_ms=4.3, render_errors=1, last_error="ValueError: x",
                             block_mismatches=0, close=lambda: closed.append(1))
    backend = AudiospaceBackend()
    backend.player = player
    line = backend.health()
    assert line == ("処理 5625 回（60 秒ぶん）。音が途切れた 2 回。処理の時間は平均 0.21 ミリ秒、最大 4.30 ミリ秒"
                    "（間に合う上限 10.67 ミリ秒）。音量の頭打ち 4 回。処理のエラー 1 回（ValueError: x）")
    with caplog.at_level(logging.INFO, logger="audiostage"):
        backend.close()
    assert closed == [1] and any(r.getMessage() == "音の記録: " + line for r in caplog.records)
    assert AudiospaceBackend().health() is None and Audio(backend=RecordingBackend()).health() is None


def test_noise_report_and_callback_gaps():
    """機器の呼び出しの時刻を覚え、間隔の最大と長い間隔の数を記録の 1 文に足す。ノイズの印は直前の音と間隔を書く。"""
    from types import SimpleNamespace
    from audiostage.audio import AudiospaceBackend

    calls = []
    eng = SimpleNamespace(block=512, sample_rate=48000, render=lambda: calls.append(1) or "out",
                          limited_blocks=0, source_errors=0, last_source_error="", active_sources=3)
    backend = AudiospaceBackend()
    backend._watch_callbacks(eng)
    clock = iter([1.0, 1.0107, 1.0214, 1.0614, 1.0721])         # 3 回目と 4 回目の間が 40 ミリ秒
    import audiostage.audio as mod
    real = mod.time.perf_counter
    mod.time.perf_counter = lambda: next(clock)
    try:
        assert [eng.render() for _ in range(5)] == ["out"] * 5
    finally:
        mod.time.perf_counter = real
    assert len(calls) == 5 and backend.long_gaps == 1 and round(backend.longest_gap_ms) == 40
    backend.player = SimpleNamespace(engine=eng, silent=False, budget_ms=10.6667, callbacks=5, underruns=0,
                                     mean_ms=0.2, worst_ms=0.5, render_errors=0, block_mismatches=0)
    assert backend.health().endswith("呼び出しの間隔は最大 40.0 ミリ秒（ブロック 3 回ぶんを越えた 1 回）")
    a = Audio(backend=backend)
    a.recent.append((1.05, "chord_x", "chord", 66.4))
    a.recent.appendleft((-5.0, "old", "se", None))               # 4 秒より前は書かない
    text = a.noise_report(now=1.08)
    assert text.startswith("直前 4 秒に鳴らした音 1 個: 0.03 秒前 chord_x（chord、合成 66 ミリ秒）。"
                           "直前 4 秒の機器の呼び出し 5 回、間隔は最大 40.0 ミリ秒（0.02 秒前）。鳴っている音 3 個。処理 5 回")
    assert Audio(backend=RecordingBackend()).noise_report().startswith("直前 4 秒に鳴らした音はありません")


def test_open_without_latency_on_old_audiospace(caplog):
    """latency を受け取れない audiospace（0.8.6）では、latency を外して開き、ログに書く。受け取れるなら渡す。"""
    import logging
    from audiostage.audio import supported_kwargs

    def old_open(reverb=None):
        return reverb

    def new_open(reverb=None, latency="low"):
        return reverb, latency

    def any_open(**kw):
        return kw

    with caplog.at_level(logging.WARNING, logger="audiostage.audio"):
        assert supported_kwargs(old_open, {"reverb": None, "latency": 0.05}) == {"reverb": None}
    assert any("latency" in r.getMessage() and "0.8.7" in r.getMessage() for r in caplog.records)
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="audiostage.audio"):
        assert supported_kwargs(new_open, {"reverb": None, "latency": 0.05}) == {"reverb": None, "latency": 0.05}
        assert supported_kwargs(any_open, {"latency": "low"}) == {"latency": "low"}
    assert not caplog.records


def test_long_gaps_are_logged(caplog):
    """長い間隔は、起きるたびに WARNING で書く。バッファより長いか、Python を待った時間、その前に鳴らした音を添える。"""
    import logging
    from types import SimpleNamespace
    from audiostage import audio as mod
    from audiostage.audio import AudiospaceBackend

    eng = SimpleNamespace(block=512, sample_rate=48000, render=lambda: "out", limited_blocks=0,
                          source_errors=0, last_source_error="")
    backend = AudiospaceBackend(latency=0.05)
    assert backend.open_kwargs["latency"] == 0.05
    backend._watch_callbacks(eng)
    backend.player = SimpleNamespace(engine=eng, silent=False, budget_ms=10.6667, callbacks=4, underruns=0,
                                     mean_ms=0.2, worst_ms=0.5, render_errors=0, block_mismatches=0,
                                     latency_ms=22.0, last_wait_ms=25.0, worst_wait_ms=25.0)
    clock = iter([1.0, 1.0107, 1.0451, 1.0558])                   # 2 回目と 3 回目の間が 34.4 ミリ秒
    real = mod.time.perf_counter
    mod.time.perf_counter = lambda: next(clock)
    try:
        for _ in range(4):
            eng.render()
    finally:
        mod.time.perf_counter = real
    assert backend.long_gaps == 1 and len(backend.gap_events) == 1
    quiet = AudiospaceBackend()
    eng2 = SimpleNamespace(block=512, sample_rate=48000, render=lambda: "out")
    quiet._watch_callbacks(eng2, log_gaps=False)                 # 無音（代わりのスレッド）の揺れは書かない
    clock = iter([1.0, 1.05])
    mod.time.perf_counter = lambda: next(clock)
    try:
        eng2.render()
        eng2.render()
    finally:
        mod.time.perf_counter = real
    assert quiet.long_gaps == 1 and not quiet.gap_events
    assert "出力のバッファ 22.0 ミリ秒" in backend.health()
    assert backend.health().endswith("呼び出しが Python を待った時間は最大 25.0 ミリ秒")

    class Fake(RecordingBackend):
        latency_ms = 22.0

        def __init__(self, gaps):
            super().__init__()
            self.gaps = gaps

        def pop_gaps(self):
            out, self.gaps = self.gaps, []
            return out

    a = Audio(backend=Fake([(backend.gap_events[0]), (2.0, 15.0, None)]))
    a.recent.append((0.70, "chord_piano_60_64_67", "chord", 76.2))
    a.recent.append((0.01, "old", "se", None))                   # 1 秒より前は添えない
    with caplog.at_level(logging.WARNING, logger="audiostage.audio"):
        a.update()
        a.update()                                                # 2 回目は書くものが無い
    lines = [r.getMessage() for r in caplog.records]
    assert lines == [
        "機器の呼び出しが 34.4 ミリ秒空きました。出力のバッファ 22.0 ミリ秒より長いので、音が欠けたおそれがあります。"
        "最後の呼び出しが Python を待った時間 25.0 ミリ秒。直前 1 秒に鳴らした音: 0.35 秒前 chord_piano_60_64_67（合成 76 ミリ秒）",
        "機器の呼び出しが 15.0 ミリ秒空きました。出力のバッファ 22.0 ミリ秒の内です。直前 1 秒に鳴らした音はありません"], lines

    caplog.clear()
    many = Audio(backend=Fake([(1.0, 40.0, None)] * (mod.GAP_LOGS + 5)))
    with caplog.at_level(logging.WARNING, logger="audiostage.audio"):
        many.update()
    assert len(caplog.records) == mod.GAP_LOGS + 1 and "書きません" in caplog.records[-1].getMessage()


def test_listener_before_and_after_open():
    b = LateBackend()
    a = Audio(backend=b)
    a.set_listener((1, 2, 0), 90)
    assert b.listener is None
    b.open = True
    a.update()
    assert b.listener == ((1.0, 2.0, 0.0), 90.0)
    a.set_listener(yaw_deg=0)
    assert b.listener == ((1.0, 2.0, 0.0), 0.0)


def test_move_and_set_gain():
    a = Audio(backend=RecordingBackend())
    a.update()
    h = a.play("ui_move", position=(0, 1, 0), loop=True)
    a.move(h, (3, 4, 0))
    a.set_gain(h, 0.5, ramp_ms=100)
    assert a.backend.positions[h] == (3.0, 4.0, 0.0)
    assert a.backend.calls[-1] == ("sound_gain", h, {"gain": 0.5, "ramp_ms": 100})
    a.move(None, (0, 0, 0))                                        # 鳴らせなかった音は何もしない
