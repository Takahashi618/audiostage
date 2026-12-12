"""読み上げの層: まとめて読む、読み直し、読み上げ中か。"""
from __future__ import annotations

from audiostage.speaker import NullSpeaker, Speaker
from audiostage.speech import TRUST_SEC, Speech, estimate_seconds
from audiostage.testing import FakeClock, FakeReader


def make():
    reader = FakeReader()
    clock = FakeClock()
    return Speech(Speaker(reader), clock), reader, clock


def test_batch_is_read_once():
    sp, reader, _ = make()
    sp.say("一")
    sp.say("二")
    assert reader.spoken == []
    assert sp.flush() == "一。二"
    assert reader.spoken == [("一。二", True)]
    assert sp.flush() is None


def test_polite_only_does_not_interrupt():
    sp, reader, _ = make()
    sp.say("時間の知らせ", polite=True)
    sp.flush()
    assert reader.spoken == [("時間の知らせ", False)]
    sp.say("知らせ", polite=True)
    sp.say("キーの答え")
    sp.flush()
    assert reader.spoken[-1] == ("知らせ。キーの答え", True)


def test_repeat_and_older():
    sp, reader, _ = make()
    assert sp.repeat() is None
    assert reader.spoken[-1][0] == "まだ何も読んでいません"
    sp.say_now("一")
    sp.say_now("二")
    assert sp.repeat() == "二"
    assert sp.repeat(older=True) == "一"
    assert sp.repeat(older=True) is None
    assert reader.spoken[-1][0] == "これより前はありません"
    assert [s.text for s in sp.log][-1] == "これより前はありません"


def test_speaking_estimated_when_reader_cannot_tell():
    sp, reader, clock = make()
    assert sp.is_speaking() is False
    sp.say_now("あいうえお")
    assert sp.is_speaking() is True
    clock.advance(estimate_seconds("あいうえお") + 0.01)
    assert sp.is_speaking() is False


def test_speaking_trusts_reader_for_a_while():
    sp, reader, clock = make()
    reader.speaking = True
    sp.say_now("あ")
    clock.advance(10)
    assert sp.is_speaking() is True           # 見積もりより長くても、読み上げ先の答えを使う
    reader.speaking = False
    assert sp.is_speaking() is False
    reader.speaking = True
    clock.advance(TRUST_SEC)
    assert sp.is_speaking() is False          # ほかのアプリの読み上げかもしれないので、もう信じない


def test_rate_changes_estimate():
    assert estimate_seconds("あいう", "slow") > estimate_seconds("あいう", "fast")


def test_silent_speaker_never_speaking(monkeypatch):
    monkeypatch.setenv("AUDIOSTAGE_SILENT", "1")
    speaker = Speaker.auto_detect()
    assert isinstance(speaker._backend, NullSpeaker)
    sp = Speech(speaker, FakeClock())
    sp.say_now("あいうえお")
    assert sp.is_speaking() is False
    assert sp.log[-1].text == "あいうえお"     # 無音でも記録は残る
