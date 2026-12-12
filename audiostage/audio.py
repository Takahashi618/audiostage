"""音の系統、BGM、操作音、読み上げ中に下げる処理。

中身は audiospace の SpatialPlayer（AudiospaceBackend）。テストでは鳴らした音を記録するだけの出口
（RecordingBackend）を使う。

- 系統（bgm、ambient、se、ui と、ゲームが足す系統）は audiospace のグループ 1 つずつに当てる。
  グループの音量は「その系統の音量 × 全体の音量」（audiospace に全体の音量が無いため）
- どの音も、どれかの系統に入れて鳴らす（グループに入れない音には音量が効かないため）
- audiospace は開くのが重い（ソースから約 1.3 秒、exe で約 4 秒）ので、裏のスレッドで開く。
  開くまでに決めた音量・BGM・環境音は、開いた後の update で反映する。開くまでの効果音は捨てる（記録は残す）
- 音の名前からファイルを探す。無ければゲームが add_sound で登録した合成の音、次に土台の合成の操作音。
  どれも無ければ鳴らさずにログへ（落ちない）
- 聞き手の位置と向き（set_listener）、鳴っている音の位置（move）と音量（set_gain）を変えられる。
  座標は audiospace と同じ（x が東、y が北、z が上。向きは北から反時計回りの度）
- ノイズの印（noise_report）: 最近鳴らした音（時刻と、初めて合成したときはその時間）と、機器の呼び出しの間隔を 1 文にする。
  遊んでいてノイズが聞こえた瞬間にキーで印を付けると、ログで原因を追える（App の mark_noise）
- 機器の呼び出しの長い間隔は、起きるたびに WARNING でログに書く（update で。出力のバッファより長ければ、音が欠けたおそれがある）。
  呼び出しは Python の GIL を待つので、ほかのスレッドが GIL を長く持つと遅れる。WASAPI 共有はそれを途切れとして知らせない。
  バッファの長さは App(audio_latency=...) で決める（既定の "low" は約 22 ミリ秒）
"""
from __future__ import annotations

import logging
import os
import sys
import threading
import time
from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import sounds, storage
from .i18n import join, tr

log = logging.getLogger(__name__)

#: 土台の系統。読み上げ中に下げるのは DUCKED の系統だけ（効果音と操作音は遊びの情報を運ぶので下げない）
CATEGORIES = ("bgm", "ambient", "se", "ui")
DUCKED = ("bgm", "ambient")
EXTENSIONS = (".wav", ".ogg", ".flac", ".mp3")
#: play(cut=...) で前の音を消すときの長さ（ミリ秒）。audiospace の説明で、これだけあればプツッと鳴らない
CUT_FADE_MS = 30.0
#: ノイズの印で振り返る、最近鳴らした音の数と、機器の呼び出しの時刻の数（2048 回は約 22 秒ぶん）
RECENT_SOUNDS = 64
CALLBACK_TIMES = 2048
#: 機器の呼び出しの間隔が、ブロックのこの回数ぶんを越えたら「長い間隔」として数える。
#: WASAPI は 10 ミリ秒ごとに動くので、512 サンプル（10.7 ミリ秒）のブロックでは、2 回ぶん（約 21 ミリ秒）の間隔がふつうに出る
LONG_GAP_BLOCKS = 3
#: 長い間隔をログに書く数の上限（重い機械で、ログが埋まらないように）と、書くときに添える、その前に鳴らした音の秒数
GAP_LOGS = 30
GAP_CONTEXT_S = 1.0
#: 土台のフォルダ（この隣に audiospace のフォルダがあれば、そこからも探す）
KIT_ROOT = Path(__file__).resolve().parent.parent


def supported_kwargs(func: Callable[..., Any], kwargs: dict[str, Any]) -> dict[str, Any]:
    """func が受け取れる引数だけを返す。受け取れない物はログに書いて外す。

    出力のバッファの長さ（latency）は audiospace 0.8.7 で足した口。0.8.6 でも音が開くように、無ければ外して既定で開く。
    """
    import inspect
    try:
        params = inspect.signature(func).parameters
    except (TypeError, ValueError):
        return dict(kwargs)
    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return dict(kwargs)
    dropped = [k for k in kwargs if k not in params]
    if dropped:
        log.warning("audiospace does not accept %s; opening with its defaults (audiospace 0.8.7 or later is needed)",
                    ", ".join(dropped))
    return {k: v for k, v in kwargs.items() if k in params}


def import_audiospace():
    """audiospace を読み込む。入れてあるもの、環境変数 AUDIOSPACE_PATH、隣のフォルダの順に探す。"""
    try:
        import audiospace  # type: ignore
        return audiospace
    except ImportError:
        pass
    candidates = [os.environ.get("AUDIOSPACE_PATH"), str(KIT_ROOT.parent / "audiospace")]
    for c in candidates:
        if c and (Path(c) / "audiospace" / "__init__.py").exists():
            if c not in sys.path:
                sys.path.append(c)
            import audiospace  # type: ignore
            log.info("audiospace found at %s", c)
            return audiospace
    raise ImportError("audiospace not found")


@dataclass
class Played:
    """鳴らした音の記録（テスト用）。"""

    name: str
    category: str
    kind: str = "play"           # "play"、"ui"、"bgm"、"ambient"
    dropped: bool = False        # 出口がまだ開いていない、または音が無くて鳴らさなかった
    options: dict = field(default_factory=dict)


class RecordingBackend:
    """鳴らさずに記録だけする出口。テストと、audiospace が開けないときに使う。"""

    sample_rate = 48000

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self._next = 1
        self.group_gains: dict[str, float] = {}
        self.ducking: dict[str, float] = {}
        self.held: dict[str, bool] = {}
        #: 最後に決めた聞き手の (位置, 向き)
        self.listener: tuple | None = None
        #: 音の番号ごとの、最後に決めた位置
        self.positions: dict[int, tuple] = {}

    def start(self) -> None:
        pass

    @property
    def ready(self) -> bool:
        return True

    failed: str | None = None

    def _handle(self) -> int:
        h = self._next
        self._next += 1
        return h

    def play(self, sound: Any, **kw: Any) -> int:
        self.calls.append(("play", kw.get("group"), kw))
        return self._handle()

    def play_ui(self, sound: Any, gain: float = 1.0, group: str | None = None) -> int:
        self.calls.append(("play_ui", group, {"gain": gain}))
        return self._handle()

    def stop(self, handle: int, fade_ms: float = 0.0) -> None:
        self.calls.append(("stop", handle, {"fade_ms": fade_ms}))

    def set_sound_gain(self, handle: int, gain: float, ramp_ms: float = 0.0) -> None:
        self.calls.append(("sound_gain", handle, {"gain": gain, "ramp_ms": ramp_ms}))

    def set_listener(self, position: tuple, yaw_deg: float) -> None:
        self.listener = (tuple(position), yaw_deg)

    def set_position(self, handle: int, position: tuple) -> None:
        self.positions[handle] = tuple(position)

    def set_group_gain(self, group: str, gain: float) -> None:
        self.group_gains[group] = gain

    def set_ducking(self, group: str, db: float) -> None:
        self.ducking[group] = db

    def clear_ducking(self, group: str) -> None:
        self.ducking.pop(group, None)
        self.held.pop(group, None)

    def hold_ducking(self, group: str, on: bool) -> None:
        self.held[group] = on

    def close(self) -> None:
        self.calls.append(("close", None, {}))


class AudiospaceBackend:
    """audiospace の SpatialPlayer を裏のスレッドで開いて使う。"""

    def __init__(self, **open_kwargs: Any) -> None:
        self.open_kwargs = {"reverb": None}
        self.open_kwargs.update(open_kwargs)
        self.player = None
        self.sample_rate = 48000
        self.failed: str | None = None
        self._done = threading.Event()
        self._thread: threading.Thread | None = None
        #: 機器の呼び出しの時刻（time.perf_counter）。ノイズの印で、直前の間隔を調べる
        self.callback_times: deque[float] = deque(maxlen=CALLBACK_TIMES)
        #: 呼び出しの間隔のいちばん長いもの（ミリ秒）と、ブロックの LONG_GAP_BLOCKS 回ぶんを越えた回数
        self.longest_gap_ms = 0.0
        self.long_gaps = 0
        #: 長い間隔の (時刻, 間隔のミリ秒, その呼び出しが Python を待ったミリ秒か None)。Audio.update がログに書く
        self.gap_events: deque[tuple[float, float, float | None]] = deque(maxlen=64)

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._open, name="audio-open", daemon=True)
            self._thread.start()

    def _open(self) -> None:
        try:
            mod = import_audiospace()
            if storage.is_silent():
                os.environ["AUDIOSPACE_SILENT"] = "1"
            player = mod.SpatialPlayer.open(**supported_kwargs(mod.SpatialPlayer.open, self.open_kwargs))
            self.sample_rate = int(player.engine.sample_rate)
            # 無音のときは機器を開かず、代わりのスレッドが time.sleep で呼ぶ。その揺れは音と関係ないので、ログに書かない
            self._watch_callbacks(player.engine, log_gaps=not getattr(player, "silent", False))
            self.player = player
            log.info("audiospace opened (%s Hz, silent=%s)", self.sample_rate,
                     os.environ.get("AUDIOSPACE_SILENT", ""))
        except Exception as e:  # noqa: BLE001 -- 音が出なくてもゲームは続ける
            self.failed = f"{type(e).__name__}: {e}"
            log.error("audiospace open failed: %s", self.failed)
        finally:
            self._done.set()

    def _watch_callbacks(self, engine: Any, log_gaps: bool = True) -> None:
        """engine.render を包み、呼ばれた時刻を覚える（機器の呼び出しの間隔を測る。1 回 1 マイクロ秒ほど）。

        audiospace が数える途切れは機器が知らせたものだけで、Python の処理に待たされて呼び出しが遅れたことは数えない。
        """
        render = engine.render
        times = self.callback_times
        limit = LONG_GAP_BLOCKS * engine.block / engine.sample_rate

        def timed() -> Any:
            now = time.perf_counter()
            if times:
                gap = now - times[-1]
                if gap > limit:
                    self.long_gaps += 1
                    if log_gaps:
                        self.gap_events.append((now, gap * 1000.0, getattr(self.player, "last_wait_ms", None)))
                if gap * 1000.0 > self.longest_gap_ms:
                    self.longest_gap_ms = gap * 1000.0
            times.append(now)
            return render()

        engine.render = timed

    def pop_gaps(self) -> list[tuple[float, float, float | None]]:
        """まだログに書いていない長い間隔を取り出す（Audio.update が呼ぶ）。"""
        out = []
        while self.gap_events:
            out.append(self.gap_events.popleft())
        return out

    @property
    def latency_ms(self) -> float | None:
        """機器が決めた出力のバッファの長さ（ミリ秒）。開いていない、または無音なら None。"""
        return getattr(self.player, "latency_ms", None)

    def wait(self, timeout: float | None = None) -> bool:
        return self._done.wait(timeout)

    @property
    def ready(self) -> bool:
        return self._done.is_set() and self.player is not None

    def play(self, sound: Any, **kw: Any) -> int:
        return self.player.play(sound, **kw)

    def play_ui(self, sound: Any, gain: float = 1.0, group: str | None = None) -> int:
        return self.player.play_ui(sound, gain=gain, group=group)

    def stop(self, handle: int, fade_ms: float = 0.0) -> None:
        self.player.stop_sound(handle, fade_ms=fade_ms)

    def set_sound_gain(self, handle: int, gain: float, ramp_ms: float = 0.0) -> None:
        self.player.set_sound_gain(handle, gain, ramp_ms=ramp_ms)

    def set_listener(self, position: tuple, yaw_deg: float) -> None:
        self.player.set_listener(tuple(position), yaw_deg=yaw_deg)

    def set_position(self, handle: int, position: tuple) -> None:
        self.player.engine.set_source_position(handle, tuple(position))

    def set_group_gain(self, group: str, gain: float) -> None:
        self.player.set_group_gain(group, gain, ramp_ms=30.0)

    def set_ducking(self, group: str, db: float) -> None:
        self.player.set_ducking(group, by=(), db=db)

    def clear_ducking(self, group: str) -> None:
        self.player.clear_ducking(group)

    def hold_ducking(self, group: str, on: bool) -> None:
        self.player.hold_ducking(group, on)

    def health(self) -> str | None:
        """音の処理の記録を 1 文にする（途切れ、処理の時間、音量の頭打ち）。開いていなければ None。"""
        p = self.player
        if p is None:
            return None
        eng = p.engine
        budget = float(getattr(p, "budget_ms", 0.0))
        callbacks = int(getattr(p, "callbacks", 0))
        parts = []
        if getattr(p, "silent", False):
            parts.append(tr("無音（機器を開いていない）", "silent (no device opened)"))
        seconds = callbacks * budget / 1000
        underruns = int(getattr(p, 'underruns', 0))
        mean, worst = float(getattr(p, 'mean_ms', 0.0)), float(getattr(p, 'worst_ms', 0.0))
        limited = int(getattr(eng, 'limited_blocks', 0))
        parts += [tr(f"処理 {callbacks} 回（{seconds:.0f} 秒ぶん）", f"{callbacks} callbacks ({seconds:.0f} seconds)"),
                  tr(f"音が途切れた {underruns} 回", f"{underruns} underruns"),
                  tr(f"処理の時間は平均 {mean:.2f} ミリ秒、最大 {worst:.2f} ミリ秒（間に合う上限 {budget:.2f} ミリ秒）",
                     f"processing time mean {mean:.2f} ms, max {worst:.2f} ms (budget {budget:.2f} ms)"),
                  tr(f"音量の頭打ち {limited} 回", f"{limited} limited blocks")]
        latency = self.latency_ms
        if latency is not None:
            parts.append(tr(f"出力のバッファ {latency:.1f} ミリ秒", f"output buffer {latency:.1f} ms"))
        if self.longest_gap_ms:
            parts.append(tr(f"呼び出しの間隔は最大 {self.longest_gap_ms:.1f} ミリ秒"
                            f"（ブロック {LONG_GAP_BLOCKS} 回ぶんを越えた {self.long_gaps} 回）",
                            f"longest callback gap {self.longest_gap_ms:.1f} ms "
                            f"({self.long_gaps} gaps longer than {LONG_GAP_BLOCKS} blocks)"))
        wait = getattr(p, "worst_wait_ms", None)
        if wait:
            parts.append(tr(f"呼び出しが Python を待った時間は最大 {float(wait):.1f} ミリ秒",
                            f"longest wait for Python in a callback {float(wait):.1f} ms"))
        for count, what, detail in ((getattr(p, "render_errors", 0), ("処理のエラー", "render errors"),
                                     getattr(p, "last_error", "")),
                                    (getattr(eng, "source_errors", 0), ("音源の異常", "source errors"),
                                     getattr(eng, "last_source_error", "")),
                                    (getattr(p, "block_mismatches", 0), ("長さのちがう処理", "block size mismatches"), "")):
            if count:
                parts.append(tr(f"{what[0]} {int(count)} 回" + (f"（{detail}）" if detail else ""),
                                f"{int(count)} {what[1]}" + (f" ({detail})" if detail else "")))
        return tr("。", ". ").join(parts)

    def close(self) -> None:
        if self.player is not None:
            try:
                line = self.health()
                if line:
                    log.info(tr("音の記録: %s", "Audio health: %s"), line)
            except Exception as e:  # noqa: BLE001 -- 記録できなくても閉じる
                log.warning("audio health failed: %s: %s", type(e).__name__, e)
            try:
                self.player.close()
            except Exception as e:  # noqa: BLE001
                log.warning("audiospace close failed: %s: %s", type(e).__name__, e)


class Audio:
    def __init__(self, sound_dirs: Iterable[Path] = (), backend: Any = None,
                 categories: Iterable[str] = ()) -> None:
        """sound_dirs: 音のファイルを探すフォルダ（前のものが先）。categories: ゲームが足す系統。"""
        self.sound_dirs = [Path(d) for d in sound_dirs]
        self.backend = backend if backend is not None else RecordingBackend()
        self.categories = list(CATEGORIES) + [c for c in categories if c not in CATEGORIES]
        #: 系統ごとの音量（パーセント）。"master" は全体
        self.volumes: dict[str, float] = {c: 100.0 for c in ["master", *self.categories]}
        self.duck_db = -12
        self.ducked = False
        #: 鳴らした音の記録（テストが見る）
        self.played: list[Played] = []
        self._applied = False
        self._paths: dict[str, Path | None] = {}
        self._synth: dict[tuple[str, int], Any] = {}
        self._missing: set[str] = set()
        self._bgm: tuple[str, float] | None = None
        self._bgm_handle: int | None = None
        self._ambient: tuple[str, float] | None = None
        self._ambient_handle: int | None = None
        self._factories: dict[str, Callable[[int], Any]] = {}
        #: play(cut=...) の名前ごとに、最後に鳴らした音の番号
        self._cuts: dict[str, int] = {}
        #: 最近鳴らした音の (時刻, 名前, 系統, 初めて合成したときはその時間のミリ秒)。ノイズの印で使う
        self.recent: deque[tuple[float, str, str, float | None]] = deque(maxlen=RECENT_SOUNDS)
        self._made: dict[str, float] = {}
        #: ログに書いた長い間隔の数（GAP_LOGS まで書く）
        self.gap_logs = 0
        #: 聞き手の (位置, 向き)。開く前に決めたものは、開いたときに反映する
        self.listener: tuple[tuple, float] = ((0.0, 0.0, 0.0), 0.0)
        self.backend.start()

    # --- 状態 ---

    @property
    def ready(self) -> bool:
        return bool(self.backend.ready)

    @property
    def failed(self) -> str | None:
        return getattr(self.backend, "failed", None)

    def update(self) -> None:
        """毎フレーム呼ぶ。出口が開いたら、決めておいた音量・下げ方・聞き手・BGM・環境音を反映する。

        音を鳴らす関数と、音量や聞き手を変える関数も、はじめにこれを呼ぶ（開いた後の最初の操作で反映する）。
        """
        self._log_gaps()
        if self._applied or not self.ready:
            return
        self._applied = True
        self._apply_gains()
        self._apply_ducking()
        self._apply_listener()
        if self._bgm is not None:
            name, gain = self._bgm
            self._bgm = None
            self.play_bgm(name, gain=gain, fade_ms=0)
        if self._ambient is not None:
            name, gain = self._ambient
            self._ambient = None
            self.play_ambient(name, gain=gain, fade_ms=0)

    def group_gain(self, category: str) -> float:
        return (self.volumes.get(category, 100.0) / 100.0) * (self.volumes["master"] / 100.0)

    def _apply_gains(self) -> None:
        if not self.ready:
            return
        for c in self.categories:
            self.backend.set_group_gain(c, self.group_gain(c))

    def set_volume(self, category: str, percent: float) -> None:
        """系統の音量（パーセント）。"master" は全体。鳴っている音にもその場で効く。"""
        if category not in self.volumes:
            raise KeyError(category)
        self.volumes[category] = float(percent)
        self.update()
        if self._applied:
            self._apply_gains()

    # --- 読み上げ中に下げる ---

    def set_duck_db(self, db: float) -> None:
        """読み上げ中に下げる量（dB、0 以下）。0 は下げない。"""
        if db > 0:
            raise ValueError("duck db must be 0 or less")
        self.duck_db = db
        self.update()
        if self._applied:
            self._apply_ducking()

    def _apply_ducking(self) -> None:
        for c in DUCKED:
            if self.duck_db == 0:
                self.backend.clear_ducking(c)
            else:
                self.backend.set_ducking(c, self.duck_db)
                self.backend.hold_ducking(c, self.ducked)

    def set_ducked(self, on: bool) -> None:
        """読み上げ中なら True。変わったときだけ出口に伝える。"""
        on = bool(on)
        if on == self.ducked:
            return
        self.ducked = on
        self.update()
        if self._applied and self.duck_db != 0:
            for c in DUCKED:
                self.backend.hold_ducking(c, on)

    # --- 音を探す ---

    def find(self, name: str) -> Path | None:
        """名前の音のファイルを探す（拡張子は .wav .ogg .flac .mp3 の順）。"""
        if name not in self._paths:
            found = None
            for d in self.sound_dirs:
                for ext in EXTENSIONS:
                    p = d / f"{name}{ext}"
                    if p.is_file():
                        found = p
                        break
                if found:
                    break
            self._paths[name] = found
        return self._paths[name]

    def add_sound(self, name: str, factory: Callable[[int], Any]) -> None:
        """ゲームが合成する音を登録する。factory(周波数) がモノラルの float32 の配列を返す。

        同じ名前のファイルが assets/sounds にあれば、そちらを使う。
        """
        self._factories[name] = factory
        for key in [k for k in self._synth if k[0] == name]:
            del self._synth[key]

    def _source(self, name: str) -> Any:
        path = self.find(name)
        if path is not None:
            return str(path)
        rate = int(getattr(self.backend, "sample_rate", 48000))
        key = (name, rate)
        if key not in self._synth:
            factory = self._factories.get(name)
            started = time.perf_counter()
            self._synth[key] = factory(rate) if factory is not None else sounds.synth(name, rate)
            self._made[name] = (time.perf_counter() - started) * 1000.0
        if self._synth[key] is None and name not in self._missing:
            self._missing.add(name)
            log.warning("sound not found: %s", name)
        return self._synth[key]

    def exists(self, name: str) -> bool:
        return self.find(name) is not None or name in self._factories or name in sounds.NAMES

    # --- 鳴らす ---

    def _record(self, name: str, category: str, kind: str, dropped: bool, options: dict) -> None:
        self.played.append(Played(name, category, kind, dropped, options))
        if not dropped:
            self.recent.append((time.perf_counter(), name, category, self._made.pop(name, None)))
        log.debug("%s %s/%s%s", kind, category, name, " (dropped)" if dropped else "")

    def play_ui(self, name: str, gain: float = 1.0, category: str = "ui") -> int | None:
        """定位しない操作音。"""
        self.update()
        if not self.ready:
            self._record(name, category, "ui", True, {})
            return None
        src = self._source(name)
        if src is None:
            self._record(name, category, "ui", True, {})
            return None
        self._record(name, category, "ui", False, {"gain": gain})
        try:
            return self.backend.play_ui(src, gain=gain, group=category)
        except Exception as e:  # noqa: BLE001 -- 音が鳴らなくても遊びは続ける
            log.warning("play_ui %s failed: %s: %s", name, type(e).__name__, e)
            return None

    def play_synth(self, name: str, factory: Callable[[int], Any], category: str = "se", *,
                   cut: str | None = None, cut_fade_ms: float = CUT_FADE_MS, **options: Any) -> int | None:
        """遊びの中で名前を作って合成する音を鳴らす（和音など、組み合わせが多くて先に全部は足せない音）。

        name が初めてなら add_sound(name, factory) で足してから鳴らす。2 回目からは前に作った音を使う。
        同じ名前は同じ音になるように名前を作ること（例: "chord_60_64_67"）。cut は play と同じ。
        """
        if name not in self._factories and self.find(name) is None:
            self.add_sound(name, factory)
        return self.play(name, category, cut=cut, cut_fade_ms=cut_fade_ms, **options)

    def play(self, name: str, category: str = "se", *, cut: str | None = None,
             cut_fade_ms: float = CUT_FADE_MS, **options: Any) -> int | None:
        """効果音など。options は audiospace の play の引数（position、gain、loop、pan、spatialise など）。

        cut: 名前を付けると、同じ名前で前に鳴らした音を cut_fade_ms で消してから鳴らす。
          メニューの項目に乗るたびに鳴らす試し聞きの音など、続けて鳴らすと重なって大きくなりすぎる音に使う
          （重なりの合計が上限を超えると audiospace が音量を抑え、そのときプツッと鳴る）。
        """
        return self._play(name, category, "play", options, cut, cut_fade_ms)

    def _play(self, name: str, category: str, kind: str, options: dict,
              cut: str | None = None, cut_fade_ms: float = CUT_FADE_MS) -> int | None:
        if category not in self.categories:
            raise KeyError(f"unknown category: {category}")
        self.update()
        if not self.ready:
            self._record(name, category, kind, True, options)
            return None
        src = self._source(name)
        if src is None:
            self._record(name, category, kind, True, options)
            return None
        self._record(name, category, kind, False, {**options, "cut": cut} if cut else options)
        if cut is not None:
            self.stop(self._cuts.pop(cut, None), fade_ms=cut_fade_ms)
        try:
            handle = self.backend.play(src, group=category, **options)
        except Exception as e:  # noqa: BLE001
            log.warning("play %s failed: %s: %s", name, type(e).__name__, e)
            return None
        if cut is not None and handle is not None:
            self._cuts[cut] = handle
        return handle

    def stop(self, handle: int | None, fade_ms: float = 0.0) -> None:
        if handle is None or not self.ready:
            return
        try:
            self.backend.stop(handle, fade_ms=fade_ms)
        except Exception as e:  # noqa: BLE001
            log.warning("stop failed: %s: %s", type(e).__name__, e)

    def set_gain(self, handle: int | None, gain: float, ramp_ms: float = 0.0) -> None:
        """鳴っている音の音量（その音だけ。系統の音量とは別にかかる）。"""
        if handle is None or not self.ready:
            return
        try:
            self.backend.set_sound_gain(handle, gain, ramp_ms=ramp_ms)
        except Exception as e:  # noqa: BLE001 -- 鳴り終わった音など
            log.warning("set_gain failed: %s: %s", type(e).__name__, e)

    def move(self, handle: int | None, position: tuple) -> None:
        """鳴っている音の位置を変える（x 東、y 北、z 上。メートル）。"""
        if handle is None or not self.ready:
            return
        try:
            self.backend.set_position(handle, tuple(float(v) for v in position))
        except Exception as e:  # noqa: BLE001 -- 鳴り終わった音など
            log.warning("move failed: %s: %s", type(e).__name__, e)

    def set_listener(self, position: tuple | None = None, yaw_deg: float | None = None) -> None:
        """聞き手の位置と向き（北から反時計回りの度。90 が西）。None は変えない。"""
        pos, yaw = self.listener
        if position is not None:
            pos = tuple(float(v) for v in position)
        if yaw_deg is not None:
            yaw = float(yaw_deg)
        self.listener = (pos, yaw)
        self.update()
        if self._applied:
            self._apply_listener()

    def _apply_listener(self) -> None:
        try:
            self.backend.set_listener(*self.listener)
        except Exception as e:  # noqa: BLE001
            log.warning("set_listener failed: %s: %s", type(e).__name__, e)

    def _loop(self, name: str, category: str, gain: float, fade_ms: float) -> int | None:
        """BGM と環境音のループ。定位せず、残響に送らない。fade_ms があれば音量 0 から上げる。"""
        h = self._play(name, category, category,
                       {"loop": True, "spatialise": False, "reverb_send": 0.0,
                        "gain": 0.0 if fade_ms > 0 else gain})
        if h is not None and fade_ms > 0:
            try:
                self.backend.set_sound_gain(h, gain, ramp_ms=fade_ms)
            except Exception as e:  # noqa: BLE001
                log.warning("fade in failed: %s: %s", type(e).__name__, e)
        return h

    @property
    def bgm(self) -> str | None:
        """いまの BGM の名前（開く前に決めたものも含む）。"""
        if self._bgm is not None:
            return self._bgm[0]
        return self._bgm_name if self._bgm_handle is not None else None

    _bgm_name: str | None = None

    def play_bgm(self, name: str, gain: float = 1.0, fade_ms: float = 800.0) -> None:
        """BGM を鳴らす。同じ曲なら鳴らし直さない。替えるときは前を下げながら次を上げる。残響には送らない。"""
        if self.bgm == name:
            return
        self.stop_bgm(fade_ms)
        if not self.ready:
            self._bgm = (name, gain)
            self._record(name, "bgm", "bgm", True, {"gain": gain})
            return
        self._bgm_handle = self._loop(name, "bgm", gain, fade_ms)
        self._bgm_name = name if self._bgm_handle is not None else None

    def stop_bgm(self, fade_ms: float = 800.0) -> None:
        self._bgm = None
        if self._bgm_handle is not None:
            self.stop(self._bgm_handle, fade_ms)
        self._bgm_handle = None
        self._bgm_name = None

    def play_ambient(self, name: str, gain: float = 1.0, fade_ms: float = 800.0) -> None:
        """環境音のループ（1 つ）。同じ音なら鳴らし直さない。"""
        current = self._ambient[0] if self._ambient else (self._ambient_name if self._ambient_handle else None)
        if current == name:
            return
        self.stop_ambient(fade_ms)
        if not self.ready:
            self._ambient = (name, gain)
            self._record(name, "ambient", "ambient", True, {"gain": gain})
            return
        self._ambient_handle = self._loop(name, "ambient", gain, fade_ms)
        self._ambient_name = name if self._ambient_handle is not None else None

    _ambient_name: str | None = None

    def stop_ambient(self, fade_ms: float = 800.0) -> None:
        self._ambient = None
        if self._ambient_handle is not None:
            self.stop(self._ambient_handle, fade_ms)
        self._ambient_handle = None
        self._ambient_name = None

    def _log_gaps(self) -> None:
        """機器の呼び出しの長い間隔を、その前に鳴らした音と一緒に WARNING で書く（GAP_LOGS 回まで）。"""
        pop = getattr(self.backend, "pop_gaps", None)
        if pop is None:
            return
        latency = getattr(self.backend, "latency_ms", None)
        for at, gap_ms, wait_ms in pop():
            self.gap_logs += 1
            if self.gap_logs > GAP_LOGS:
                if self.gap_logs == GAP_LOGS + 1:
                    log.warning(tr("呼び出しの長い間隔が %d 回を越えたので、これより後はログに書きません"
                                   "（数は、終わるときの音の記録に出ます）",
                                   "More than %d long callback gaps; no more are logged "
                                   "(the count is in the audio health line at the end)"), GAP_LOGS)
                continue
            parts = [tr(f"機器の呼び出しが {gap_ms:.1f} ミリ秒空きました", f"The device callback was {gap_ms:.1f} ms late")]
            if latency is not None:
                parts.append(tr(f"出力のバッファ {latency:.1f} ミリ秒より長いので、音が欠けたおそれがあります",
                                f"longer than the {latency:.1f} ms output buffer, so the sound may have dropped out")
                             if gap_ms > latency else
                             tr(f"出力のバッファ {latency:.1f} ミリ秒の内です", f"within the {latency:.1f} ms output buffer"))
            if wait_ms is not None:
                parts.append(tr(f"最後の呼び出しが Python を待った時間 {wait_ms:.1f} ミリ秒",
                                f"the last callback waited {wait_ms:.1f} ms for Python"))
            heard = [tr(f"{at - t:.2f} 秒前 {n}" + (f"（合成 {m:.0f} ミリ秒）" if m is not None else ""),
                        f"{n} {at - t:.2f} s ago" + (f" (synthesized in {m:.0f} ms)" if m is not None else ""))
                     for t, n, _c, m in self.recent if 0.0 <= at - t <= GAP_CONTEXT_S]
            parts.append(tr(f"直前 {GAP_CONTEXT_S:g} 秒に鳴らした音: ", f"sounds in the last {GAP_CONTEXT_S:g} s: ")
                         + join(heard) if heard
                         else tr(f"直前 {GAP_CONTEXT_S:g} 秒に鳴らした音はありません",
                                 f"no sounds in the last {GAP_CONTEXT_S:g} s"))
            log.warning(tr("。", ". ").join(parts))

    def sample(self, category: str) -> None:
        """音量を変えたときの見本の音。全体の音量の見本は操作音の系統で鳴らす（全体の音量に従う）。"""
        cat = "ui" if category == "master" else category
        self.play_ui("ui_sample", category=cat)

    def health(self) -> str | None:
        """音の処理の記録の 1 文（audiospace のとき）。閉じるときにログへ書く。"""
        fn = getattr(self.backend, "health", None)
        return fn() if fn is not None else None

    def noise_report(self, seconds: float = 4.0, now: float | None = None) -> str:
        """ノイズの印に書く文: 直前 seconds 秒に鳴らした音、機器の呼び出しの間隔、鳴っている音の数、これまでの記録。"""
        now = time.perf_counter() if now is None else now
        parts = []
        heard = [(now - t, n, c, m) for t, n, c, m in self.recent if now - t <= seconds]
        if heard:
            items = [tr(f"{ago:.2f} 秒前 {n}（{c}" + (f"、合成 {m:.0f} ミリ秒" if m is not None else "") + "）",
                        f"{n} {ago:.2f} s ago ({c}" + (f", synthesized in {m:.0f} ms" if m is not None else "") + ")")
                     for ago, n, c, m in heard]
            parts.append(tr(f"直前 {seconds:g} 秒に鳴らした音 {len(heard)} 個: ",
                            f"{len(heard)} sounds in the last {seconds:g} s: ") + join(items))
        else:
            parts.append(tr(f"直前 {seconds:g} 秒に鳴らした音はありません", f"no sounds in the last {seconds:g} s"))
        times = [t for t in list(getattr(self.backend, "callback_times", ())) if now - t <= seconds]
        if len(times) >= 2:
            gaps = [(b - a, now - b) for a, b in zip(times, times[1:])]
            gap, ago = max(gaps)
            parts.append(tr(f"直前 {seconds:g} 秒の機器の呼び出し {len(times)} 回、間隔は最大 {gap * 1000:.1f} ミリ秒"
                            f"（{ago:.2f} 秒前）",
                            f"{len(times)} device callbacks in the last {seconds:g} s, longest gap {gap * 1000:.1f} ms "
                            f"({ago:.2f} s ago)"))
        player = getattr(self.backend, "player", None)
        active = getattr(getattr(player, "engine", None), "active_sources", None)
        if active is not None:
            parts.append(tr(f"鳴っている音 {int(active)} 個", f"{int(active)} sounds playing"))
        parts.append(self.health() or tr("音の出口は開いていません", "the audio output is not open"))
        return tr("。", ". ").join(parts)

    def close(self) -> None:
        try:
            self.backend.close()
        except Exception as e:  # noqa: BLE001
            log.warning("audio close failed: %s: %s", type(e).__name__, e)
