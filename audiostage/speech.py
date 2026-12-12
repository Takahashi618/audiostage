"""土台の読み上げの層。

- 1 つの操作から出る文を集めて、操作の処理の終わりに 1 回で読む（続けて読ませると前の文が切れるため）
- まとまりの中に割り込む文が 1 つでもあれば、まとまり全体を割り込んで読む
- 読んだ文を（文、割り込むか）で記録する（テスト用。無音でも残る）
- 読み上げ中かを判定する（読み上げ中に BGM を下げるため）
  - 読み上げ先が答えられるとき（PC-Talker、SAPI）はその答え。PC-Talker の答えは PC-Talker 全体の状態なので、
    最後に読ませてから TRUST_SEC 秒の間だけ信じる
  - 答えられないとき（NVDA など）は、文の長さから見積もる
"""
from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass

from .i18n import tr
from .speaker import Speaker, join_lines

log = logging.getLogger(__name__)

#: PC-Talker の「読み上げ中」を、土台が最後に読ませてから信じる秒数
TRUST_SEC = 30.0
#: 見積もりの土台の秒数と、1 文字あたりの秒数
BASE_SEC = 0.65
PER_CHAR_SEC = {"slow": 0.130, "normal": 0.090, "fast": 0.055}

#: 詳しさ
FULL, NORMAL, BRIEF = "full", "normal", "brief"


@dataclass
class Said:
    """読んだ文の記録。"""

    text: str
    interrupt: bool


def estimate_seconds(text: str, rate: str = "normal") -> float:
    return BASE_SEC + len(text) * PER_CHAR_SEC.get(rate, PER_CHAR_SEC["normal"])


class Speech:
    def __init__(self, speaker: Speaker, clock: Callable[[], float] = time.monotonic) -> None:
        self.speaker = speaker
        self.clock = clock
        self._batch: list[tuple[str, bool]] = []
        #: 読んだ文の記録（新しいものが後ろ）。テストが見る
        self.log: list[Said] = []
        self.verbosity = NORMAL
        #: 見積もりに使う速さ（"slow"、"normal"、"fast"）
        self.rate = "normal"
        self._last_at: float | None = None
        self._estimated_end = 0.0

    # --- 文を集める ---

    def say(self, text: str, polite: bool = False) -> None:
        """文を足す。読むのは flush のとき。polite=True は割り込まない文（時間で起きる知らせなど）。"""
        if text:
            self._batch.append((text, not polite))

    @property
    def pending(self) -> list[str]:
        return [t for t, _ in self._batch]

    def discard(self) -> None:
        self._batch.clear()

    def flush(self) -> str | None:
        """集めた文を 1 回で読む。読んだ文を返す（無ければ None）。"""
        if not self._batch:
            return None
        text = join_lines((t for t, _ in self._batch), sep=tr("。", ". "))
        interrupt = any(i for _, i in self._batch)
        self._batch.clear()
        self._send(text, interrupt)
        return text

    def say_now(self, text: str, polite: bool = False) -> None:
        """すぐ読む（集めている文があれば一緒に）。"""
        self.say(text, polite)
        self.flush()

    def _send(self, text: str, interrupt: bool, remember: bool = True) -> None:
        self.log.append(Said(text, interrupt))
        self.speaker.speak(text, interrupt=interrupt, remember=remember)
        self._spoke(text)

    def _spoke(self, text: str) -> None:
        now = self.clock()
        self._last_at = now
        self._estimated_end = now + estimate_seconds(text, self.rate)

    # --- 読み直し ---

    def repeat(self, older: bool = False) -> str | None:
        """読んだ文をもう一度読む。集めている文は先に読む。読むものが無ければ短い文で知らせる。"""
        self.flush()
        text = self.speaker.repeat(older=older)
        if text is None:
            message = (tr("これより前はありません", "Nothing earlier") if older and self.speaker.last
                       else tr("まだ何も読んでいません", "Nothing has been spoken yet"))
            self._send(message, True, remember=False)
            return None
        self.log.append(Said(text, True))
        self._spoke(text)
        return text

    # --- 読み上げ中か ---

    def is_speaking(self) -> bool:
        if self._last_at is None:
            return False
        now = self.clock()
        answer = self.speaker.is_speaking()
        if answer is None:
            return now < self._estimated_end
        return bool(answer) and now - self._last_at < TRUST_SEC
