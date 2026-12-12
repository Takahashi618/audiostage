"""スクリーンリーダーへの読み上げ送信を抽象化するモジュール（共通の部品）。

各アプリへ speaker.py として写して使う。アプリごとに変えるのは、下の「アプリごとに変える所」の
SILENT_ENV だけ。ほかの所は変えない。直すときは元を直し、各アプリへ写し直す
（下の「# shared-part: speaker」の行は消さない。この行で写しを見つけ、元と比べる）。

使い方:

    from .speaker import Speaker
    speaker = Speaker.auto_detect(project_root)   # project_root は assets/dll を探す場所
    speaker.speak("文", interrupt=True)
    speaker.speak_lines(["保存しました", "3 件"])      # 1 回にまとめて読む
    speaker.error("開けません")                       # [エラー] を付けて読む
    speaker.repeat()                                  # 直前の文をもう一度読む

なぜ必要か:
- wxPython のネイティブコントロールは PC-Talker や NVDA, VoiceOver が
  自動で読み上げてくれるが、「フォーカスを動かさずに何かを話してほしい」
  「画面遷移直後に見出しを必ず読ませたい」といった場面では能動的な通知が要る
- このモジュールは「いま、これを話して」という命令を、利用可能な手段で送る

サポート対象(この順に探す):
- PC-Talker: PCTKUSR.dll を直接呼ぶ。動いていれば最優先(画面を読む PC-Talker の声と、別の声が重ならないように)
- NVDA: nvdaControllerClient.dll/lib があれば使う（accessible_output2 の同梱も探す）
- macOS (NSSpeechSynthesizer): say コマンド経由
- SAPI5: Windows標準のTTS。外部SRが無い時のフォールバック
- それ以外: 何もしない(wxPythonのネイティブコントロール読み上げに任せる)

無音: 環境変数 SILENT_ENV が "1" なら、どの経路も読み込まず、何も読まない
（テストのたびに本物のスクリーンリーダーが喋らないように。読み込む時ではなく auto_detect の時に見る）。

設計:
- Speaker クラスがファサード。実装は内部で自動切替
- speak(text, interrupt=True): いま話す。interrupt=True なら現在の読み上げを止めて即座に
- speak_polite(text): 現在の読み上げを止めずにキューに追加
- silence(): いま話している内容を止める
- is_speaking(): いま読み上げ中か（True、False、分からなければ None）。読み上げ中に BGM を下げるときに使う
- auto_detect で作った Speaker は、後から起動したスクリーンリーダーを見つける（RETRY_SEC に 1 回まで）。
  読み上げ先が止まったときと、送るのに失敗したときも探し直す
- 1 つの操作から出る文は speak_lines で 1 回にまとめる。続けて speak すると前の文が切れる
- 接頭辞は [エラー] と [警告] だけ。情報と成功は本文だけを読む
"""
# shared-part: speaker
from __future__ import annotations

import ctypes
import importlib.util
import logging
import os
import platform
import subprocess
import sys
import threading
import time
from abc import ABC, abstractmethod
from collections import deque
from collections.abc import Callable, Iterable
from pathlib import Path

log = logging.getLogger(__name__)

# --- アプリごとに変える所（ここから） ---
#: 無音にする環境変数の名前。"1" のとき何も読まない
SILENT_ENV = "AUDIOSTAGE_SILENT"
# --- アプリごとに変える所（ここまで） ---


class SpeakerBackend(ABC):
    """読み上げバックエンドの基底。"""

    #: スクリーンリーダーか（動いているかを話すたびに見て、止まったら探し直す）
    is_reader = False

    @abstractmethod
    def speak(self, text: str, interrupt: bool = True) -> bool:
        """テキストを読み上げる。

        interrupt=True: いま話している内容を止めて、新しい内容を話す
        interrupt=False: 現在の読み上げを邪魔しない(キューに入れる、無視する等)

        Returns: 読み上げを送れたら True
        """
        ...

    @abstractmethod
    def silence(self) -> None:
        """現在の読み上げを停止する。"""
        ...

    @property
    @abstractmethod
    def name(self) -> str:
        ...

    def is_alive(self) -> bool:
        """読み上げ先が今も動いているか。確かめられないものは True。"""
        return True

    def is_speaking(self) -> bool | None:
        """いま読み上げ中なら True、終わっていれば False、確かめられなければ None。"""
        return None


class NullSpeaker(SpeakerBackend):
    """何もしないバックエンド。"""

    def speak(self, text: str, interrupt: bool = True) -> bool:
        return False

    def silence(self) -> None:
        pass

    def is_speaking(self) -> bool | None:
        return False

    @property
    def name(self) -> str:
        return "null"


# cp932 に無い文字のうち、日本語の文でよく使うものを、読みが同じ cp932 の文字に置き換える
_CP932_SUBSTITUTES = str.maketrans({
    "〜": "～",  # 〜(波ダッシュ) → ～
    "−": "－",  # −(マイナス) → －
    "—": "―",  # —(全角ダッシュ) → ―
    "‖": "∥",  # ‖ → ∥
    " ": " ",       # 改行しない空白
})


def to_cp932(text: str) -> bytes:
    """PC-Talker に渡す文字列(cp932)にする。表せない文字は ? になる。"""
    return text.translate(_CP932_SUBSTITUTES).encode("cp932", errors="replace")


class PCTalkerSpeaker(SpeakerBackend):
    """PC-Talker に直接読ませる(PCTKUSR.dll)。

    呼び方は、耳で確かめたもの:
    - 割り込み: PCTKVReset() で止めてから PCTKPRead(文, "TTSPRIORITY_HIGHEST", 2)
    - 割り込みなし: PCTKVReset() を省く(第 3 引数 2 は「続けて読む」)
    - 第 2 引数は優先度の名前(文字列)。フラグではない
    - 文字列は cp932
    - 動いているかは PCTKStatus() != 0
    - 読み上げ中かは PCTKGetVStatus() == 1。PC-Talker 全体の状態で、ほかのアプリの読み上げでも 1 になる

    DLL の探す順:
    1. 環境変数 PCTALKER_DLL
    2. プロジェクト内 assets/dll/PCTKUSR64.dll(32bit の Python なら PCTKUSR.dll)
    3. Windows のシステムフォルダの PCTKUSR.dll(PC-Talker 自身が入れたもの。
       64bit の Python からは System32 のものが 64bit 版として読める)
    4. accessible_output2 が同梱している DLL(入っていれば)
    PC-Talker のインストール先(Program Files (x86)\\KSD\\PCTalker)には無い。
    """

    PRIORITY = b"TTSPRIORITY_HIGHEST"
    MODE = 2
    #: PCTKGetVStatus() が読み上げ中に返す値
    READING = 1
    is_reader = True

    @staticmethod
    def dll_candidates(project_root: Path | None = None) -> list[Path]:
        bits = 64 if ctypes.sizeof(ctypes.c_void_p) == 8 else 32
        own_name = "PCTKUSR64.dll" if bits == 64 else "PCTKUSR.dll"
        candidates: list[Path] = []
        env = os.environ.get("PCTALKER_DLL")
        if env:
            candidates.append(Path(env))
        if project_root is not None:
            candidates.append(project_root / "assets" / "dll" / own_name)
        system_root = os.environ.get("SystemRoot") or os.environ.get("WINDIR")
        if system_root:
            candidates.append(Path(system_root) / "System32" / "PCTKUSR.dll")
            candidates.append(Path(system_root) / "System32" / "PCTKUSR64.dll")
        try:
            spec = importlib.util.find_spec("accessible_output2")
        except (ImportError, ValueError):
            spec = None
        if spec is not None and spec.origin:
            candidates.append(Path(spec.origin).parent / "lib" / own_name)
        return candidates

    @classmethod
    def try_load(cls, project_root: Path | None = None, loader=None):
        """DLL を読み、PC-Talker が動いていれば PCTalkerSpeaker を返す。"""
        if platform.system() != "Windows":
            return None
        if loader is None:
            loader = ctypes.windll.LoadLibrary
        for path in cls.dll_candidates(project_root):
            if not path.exists():
                continue
            try:
                dll = loader(str(path))
            except OSError:
                continue
            speaker = cls.from_dll(dll, path)
            if speaker is not None:
                return speaker
            # DLL は読めたが PC-Talker が動いていない。ほかの DLL でも同じなので探すのをやめる
            return None
        return None

    @classmethod
    def from_dll(cls, dll, dll_path: Path):
        """読み込んだ DLL を確かめて包む。PC-Talker が動いていなければ None。"""
        try:
            read = dll.PCTKPRead
            dll.PCTKVReset  # 無ければ AttributeError(割り込みに使う)
            status = dll.PCTKStatus
        except AttributeError:
            return None
        read.argtypes = (ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int)
        try:
            if status() == 0:
                return None
        except Exception:  # noqa: BLE001 -- 呼べない DLL は使わない
            return None
        return cls(dll, dll_path)

    def __init__(self, dll, dll_path: Path) -> None:
        self._dll = dll
        self._dll_path = dll_path
        self._lock = threading.Lock()

    @property
    def dll_path(self) -> Path:
        return self._dll_path

    def speak(self, text: str, interrupt: bool = True) -> bool:
        try:
            data = to_cp932(text)
            with self._lock:
                if interrupt:
                    self._dll.PCTKVReset()
                self._dll.PCTKPRead(data, self.PRIORITY, self.MODE)
            return True
        except Exception:  # noqa: BLE001
            return False

    def silence(self) -> None:
        try:
            with self._lock:
                self._dll.PCTKVReset()
        except Exception:  # noqa: BLE001
            pass

    def is_alive(self) -> bool:
        try:
            return self._dll.PCTKStatus() != 0
        except Exception:  # noqa: BLE001
            return False

    def is_speaking(self) -> bool | None:
        try:
            with self._lock:
                return int(self._dll.PCTKGetVStatus()) == self.READING
        except Exception:  # noqa: BLE001 -- 関数の無い DLL も、分からないとして扱う
            return None

    @property
    def name(self) -> str:
        return "pctalker"


class NVDASpeaker(SpeakerBackend):
    """NVDA Controller Client 経由で NVDA に読み上げを依頼する。

    使う前に nvdaControllerClient.dll (32/64bit対応版) を Python の bitness と
    合わせて配置する必要がある。
    検索順:
    1. 環境変数 NVDA_CONTROLLER_DLL
    2. プロジェクト内 assets/dll/nvdaControllerClient<bits>.dll
    3. NVDAインストールディレクトリ(よくあるパス)
    """

    is_reader = True

    @staticmethod
    def try_load(project_root: Path | None = None):
        """DLLをロード試行。成功すれば NVDASpeaker を返す。"""
        if platform.system() != "Windows":
            return None

        import os
        bits = 64 if ctypes.sizeof(ctypes.c_void_p) == 8 else 32

        candidates: list[Path] = []
        env = os.environ.get("NVDA_CONTROLLER_DLL")
        if env:
            candidates.append(Path(env))
        if project_root is not None:
            candidates.append(project_root / "assets" / "dll" / f"nvdaControllerClient{bits}.dll")
            candidates.append(project_root / "assets" / "dll" / "nvdaControllerClient.dll")
        # よくあるインストール先
        for base in (
            os.environ.get("PROGRAMFILES", ""),
            os.environ.get("PROGRAMFILES(X86)", ""),
        ):
            if base:
                candidates.append(Path(base) / "NVDA" / f"nvdaControllerClient{bits}.dll")
        try:
            spec = importlib.util.find_spec("accessible_output2")
        except (ImportError, ValueError):
            spec = None
        if spec is not None and spec.origin:
            candidates.append(Path(spec.origin).parent / "lib" / f"nvdaControllerClient{bits}.dll")

        for path in candidates:
            if not path.exists():
                continue
            try:
                dll = ctypes.windll.LoadLibrary(str(path))
                # 関数の存在確認
                _ = dll.nvdaController_speakText
                _ = dll.nvdaController_cancelSpeech
                _ = dll.nvdaController_testIfRunning
                # NVDAが起動していなければスキップ
                if dll.nvdaController_testIfRunning() != 0:
                    continue
                return NVDASpeaker(dll, path)
            except Exception:
                continue
        return None

    def __init__(self, dll, dll_path: Path) -> None:
        self._dll = dll
        self._dll_path = dll_path

    def speak(self, text: str, interrupt: bool = True) -> bool:
        try:
            if interrupt:
                self._dll.nvdaController_cancelSpeech()
            # 第1引数は LPCWSTR(UTF-16)
            self._dll.nvdaController_speakText(ctypes.c_wchar_p(text))
            return True
        except Exception:
            return False

    def silence(self) -> None:
        try:
            self._dll.nvdaController_cancelSpeech()
        except Exception:
            pass

    def is_alive(self) -> bool:
        try:
            return self._dll.nvdaController_testIfRunning() == 0
        except Exception:  # noqa: BLE001
            return False

    @property
    def name(self) -> str:
        return "nvda"


class SAPISpeaker(SpeakerBackend):
    """Windows SAPI5 経由で TTS する。pywin32 or comtypes が必要。

    両方とも入っていれば pywin32 を優先(より広く使われているため)。
    """

    @staticmethod
    def try_load():
        if platform.system() != "Windows":
            return None

        # pywin32 (win32com.client) を試す
        try:
            import win32com.client  # type: ignore
            voice = win32com.client.Dispatch("SAPI.SpVoice")
            return SAPISpeaker(voice, "win32com")
        except Exception:
            pass

        # comtypes を試す
        try:
            import comtypes.client  # type: ignore
            voice = comtypes.client.CreateObject("SAPI.SpVoice")
            return SAPISpeaker(voice, "comtypes")
        except Exception:
            pass

        return None

    # SpVoice.Speak の flag 定数
    SVSFDefault = 0
    SVSFlagsAsync = 1
    SVSFPurgeBeforeSpeak = 2

    def __init__(self, voice, backend_name: str) -> None:
        self._voice = voice
        self._backend = backend_name
        self._lock = threading.Lock()

    def speak(self, text: str, interrupt: bool = True) -> bool:
        try:
            flags = self.SVSFlagsAsync
            if interrupt:
                flags |= self.SVSFPurgeBeforeSpeak
            with self._lock:
                self._voice.Speak(text, flags)
            return True
        except Exception:
            return False

    def silence(self) -> None:
        try:
            with self._lock:
                self._voice.Speak("", self.SVSFlagsAsync | self.SVSFPurgeBeforeSpeak)
        except Exception:
            pass

    #: Status.RunningState が読み上げ中に返す値（SRSEIsSpeaking）
    SRSEIsSpeaking = 2

    def is_speaking(self) -> bool | None:
        try:
            with self._lock:
                return int(self._voice.Status.RunningState) == self.SRSEIsSpeaking
        except Exception:  # noqa: BLE001
            return None

    @property
    def name(self) -> str:
        return f"sapi5({self._backend})"


class MacSaySpeaker(SpeakerBackend):
    """macOS の `say` コマンド経由で TTS する。VoiceOverへのプッシュは別途検討。"""

    @staticmethod
    def try_load():
        if platform.system() != "Darwin":
            return None
        try:
            # `say` が PATH にあるか確認
            r = subprocess.run(["which", "say"], capture_output=True, text=True)
            if r.returncode != 0:
                return None
        except Exception:
            return None
        return MacSaySpeaker()

    def __init__(self) -> None:
        self._proc: subprocess.Popen | None = None
        self._lock = threading.Lock()

    def speak(self, text: str, interrupt: bool = True) -> bool:
        try:
            with self._lock:
                if interrupt and self._proc is not None and self._proc.poll() is None:
                    try:
                        self._proc.terminate()
                    except Exception:
                        pass
                self._proc = subprocess.Popen(
                    ["say", text],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            return True
        except Exception:
            return False

    def silence(self) -> None:
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                try:
                    self._proc.terminate()
                except Exception:
                    pass

    def is_speaking(self) -> bool | None:
        with self._lock:
            try:
                return self._proc is not None and self._proc.poll() is None
            except Exception:  # noqa: BLE001
                return None

    @property
    def name(self) -> str:
        return "macos_say"


#: 読み上げ先を探し直す間隔の下限（秒）
RETRY_SEC = 5.0
#: 覚えておく文の数
HISTORY_SIZE = 50
#: フォーカスが動いた直後に読ませるまでの待ち時間（ミリ秒）
LATER_MS = 250
#: 文の終わりと見る記号。この後ろには区切りを入れない
_SENTENCE_ENDS = "。．.！!？?、,，…"


def join_lines(lines: Iterable[str], sep: str = "。") -> str:
    """複数の文を 1 つにつなぐ。空の行は捨て、文末の記号が無い行の後ろにだけ sep を入れる。"""
    parts = [str(line).strip() for line in lines]
    parts = [part for part in parts if part]
    joined = ""
    for index, part in enumerate(parts):
        joined += part
        if index < len(parts) - 1 and part[-1] not in _SENTENCE_ENDS:
            joined += sep
    return joined


class Speaker:
    """読み上げチャネルのファサード。

    起動時に最適なバックエンドを選び、以降は同一インタフェースで使う。

    使い方:
        speaker = Speaker.auto_detect(project_root)
        speaker.speak("ひびき", interrupt=True)
        speaker.silence()
    """

    def __init__(self, backend: SpeakerBackend, enabled: bool = True,
                 finder: Callable[[bool], SpeakerBackend | None] | None = None) -> None:
        self._backend = backend
        self._enabled = enabled
        # 探し直しの関数（引数が True ならスクリーンリーダーだけを探す）。None なら探し直さない
        self._finder = finder
        self._find_lock = threading.Lock()
        self._last_find = time.monotonic()
        self._history: deque[str] = deque(maxlen=HISTORY_SIZE)
        self._repeat_pos: int | None = None
        self._hook: Callable[[str], None] | None = None
        self._silent = False     # SILENT_ENV で黙らせている
        #: True なら speak_later も待たずに読む（テスト用）
        self.immediate = False
        #: speak_later が使う予約の関数。(ミリ秒, 関数) を受け取る。None なら wx.CallLater を使う
        self.scheduler: Callable[[int, Callable[[], object]], object] | None = None
        self.error_prefix = "[エラー]"
        self.warning_prefix = "[警告]"

    @classmethod
    def auto_detect(cls, project_root: Path | None = None, allow_tts: bool = True) -> "Speaker":
        """利用可能なバックエンドを探して Speaker を返す。

        優先順位:
        1. PC-Talker(動作中なら)
        2. NVDA(動作中なら)
        3. macOS say
        4. SAPI5(Windowsならほぼ確実に動く。スクリーンリーダーとは別の声になる)
        5. NullSpeaker(何もしない)

        allow_tts=False なら 3 と 4 を使わない（スクリーンリーダーが無ければ黙る）。
        """
        if os.environ.get(SILENT_ENV, "") == "1":
            log.info("speech backend: silent")
            speaker = cls(NullSpeaker(), enabled=False)
            speaker._silent = True
            return speaker

        def find(readers_only: bool) -> SpeakerBackend | None:
            return cls._find_backend(project_root, allow_tts and not readers_only)

        backend = find(False)
        if backend is not None:
            log.info("speech backend: %s", backend.name)
            return cls(backend, finder=find)
        log.info("speech backend: none")
        # 今は無くても、後から起動したスクリーンリーダーを見つけられるよう、有効のままにする
        # （is_enabled は、読み上げ先が無い間は False を返す）
        return cls(NullSpeaker(), finder=find)

    @staticmethod
    def _find_backend(project_root: Path | None, with_tts: bool) -> SpeakerBackend | None:
        loaders = [
            lambda: PCTalkerSpeaker.try_load(project_root),
            lambda: NVDASpeaker.try_load(project_root),
        ]
        if with_tts:
            loaders += [lambda: MacSaySpeaker.try_load(), lambda: SAPISpeaker.try_load()]
        for load in loaders:
            try:
                backend = load()
            except Exception as e:  # noqa: BLE001 -- 1 つ壊れていても次を試す
                log.warning("speech backend load failed: %s: %s", type(e).__name__, e)
                backend = None
            if backend is not None:
                return backend
        return None

    def _refresh_backend(self, failed: bool = False) -> bool:
        """必要なら読み上げ先を探し直す。切り替えたら True。"""
        if self._finder is None:
            return False
        with self._find_lock:
            nothing = isinstance(self._backend, NullSpeaker)
            dead = not nothing and (failed or not self._backend.is_alive())
            if self._backend.is_reader and not dead:
                return False
            # 毎回探すと、話すたびに待たされる
            now = time.monotonic()
            if now - self._last_find < RETRY_SEC:
                return False
            self._last_find = now
            # 動いていたものが止まったのなら全部から、落ち先で話しているだけならスクリーンリーダーだけを探す
            found = self._finder(not dead and not nothing)
            if found is None:
                if not dead:
                    return False
                found = NullSpeaker()
            log.info("speech backend changed: %s -> %s", self._backend.name, found.name)
            old, self._backend = self._backend, found
        if not nothing and not dead:
            old.silence()      # 別の声が話し続けて重ならないように
        return True

    @property
    def is_enabled(self) -> bool:
        return self._enabled and not isinstance(self._backend, NullSpeaker)

    @property
    def backend_name(self) -> str:
        return self._backend.name

    @property
    def display_name(self) -> str:
        """読み上げ先の名前(画面に出す日本語)。"""
        name = self._backend.name
        if name.startswith("sapi5"):
            return "Windows の音声合成(SAPI)"
        return _DISPLAY_NAMES.get(name, name)

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled

    def set_hook(self, hook: Callable[[str], None] | None) -> None:
        """送る文を受け取る関数を付ける（テスト用。無音でも呼ばれる）。"""
        self._hook = hook

    def speak(self, text: str, interrupt: bool = True, remember: bool = True,
              force: bool = False) -> bool:
        """テキストを読み上げる。

        remember=False: 履歴に残さない（進捗のパーセントなど、流れてよいもの）
        force=True: set_enabled(False) でも読ませる（利用者がキーを押して求めた読み上げ）
        """
        if not text:
            return False
        if remember:
            self._history.append(text)
            self._repeat_pos = None
        return self._send(text, interrupt, force)

    def _send(self, text: str, interrupt: bool, force: bool = False) -> bool:
        wanted = self._enabled or force
        if self._hook is not None and (wanted or self._silent):
            self._hook(text)
        if not wanted:
            return False
        self._refresh_backend()
        # 何を読ませたかを動作ログに残す(不具合の報告を受けたときに追えるように)
        log.info("speak %s%s: %s", self._backend.name, "" if interrupt else " (queued)", text)
        if self._backend.speak(text, interrupt=interrupt):
            return True
        if self._refresh_backend(failed=True):
            return self._backend.speak(text, interrupt=interrupt)
        return False

    def speak_polite(self, text: str) -> bool:
        """現在の読み上げを邪魔せず追加する(interrupt=False の別名)。"""
        return self.speak(text, interrupt=False)

    def speak_lines(self, lines: Iterable[str], interrupt: bool = True) -> bool:
        """複数の文を 1 回にまとめて読む。"""
        return self.speak(join_lines(lines), interrupt=interrupt)

    def error(self, text: str, interrupt: bool = True) -> bool:
        return self.speak(self._with_prefix(self.error_prefix, text), interrupt=interrupt)

    def warning(self, text: str, interrupt: bool = True) -> bool:
        return self.speak(self._with_prefix(self.warning_prefix, text), interrupt=interrupt)

    @staticmethod
    def _with_prefix(prefix: str, text: str) -> str:
        if not text or not prefix or text.startswith(prefix):
            return text
        return f"{prefix} {text}"

    def speak_later(self, text: str, delay_ms: int = LATER_MS, interrupt: bool = True) -> None:
        """少し待ってから読む。画面の処理をするスレッドから呼ぶ。

        フォーカスが動いた直後・ダイアログを閉じた直後に speak すると、そのあとに始まる
        スクリーンリーダー自身の読み上げに切られる。
        """
        if not text:
            return

        def run() -> None:
            self.speak(text, interrupt=interrupt)

        if delay_ms > 0 and self._enabled and not self.immediate and self._hook is None:
            schedule = self.scheduler
            if schedule is None:
                wx = sys.modules.get("wx")
                if wx is not None and wx.GetApp() is not None:
                    schedule = wx.CallLater
            if schedule is not None:
                try:
                    schedule(delay_ms, run)
                    return
                except Exception as e:  # noqa: BLE001 -- 予約できなければすぐ読む
                    log.warning("speak_later failed: %s: %s", type(e).__name__, e)
        run()

    @property
    def history(self) -> list[str]:
        """読んだ文（新しい順）。"""
        return list(reversed(self._history))

    @property
    def last(self) -> str | None:
        return self._history[-1] if self._history else None

    def repeat(self, older: bool = False) -> str | None:
        """読んだ文をもう一度読み、その文を返す。

        older=True なら、呼ぶたびに 1 つ前へさかのぼる。読むものが無いときと、これより前が
        無いときは、何も読まずに None を返す（何と言うかはアプリが決める）。
        """
        if not self._history:
            return None
        newest = len(self._history) - 1
        if older:
            pos = (newest if self._repeat_pos is None else self._repeat_pos) - 1
            if pos < 0:
                return None
        else:
            pos = newest
        self._repeat_pos = pos
        text = self._history[pos]
        self._send(text, True, force=True)
        return text

    def silence(self) -> None:
        """現在の読み上げを止める。"""
        if not self._enabled:
            return
        self._backend.silence()

    def is_speaking(self) -> bool | None:
        """いま読み上げ中なら True、終わっていれば False、確かめられなければ None（NVDA など）。

        PC-Talker は PC-Talker 全体の状態を返す（ほかのアプリの読み上げでも True になる）。
        使う側は、自分が最後に読ませてから一定時間の間だけ信じる。無音のときと切ってあるときは False。
        """
        if self._silent or not self._enabled:
            return False
        try:
            return self._backend.is_speaking()
        except Exception:  # noqa: BLE001
            return None


_DISPLAY_NAMES = {
    "pctalker": "PC-Talker",
    "nvda": "NVDA",
    "macos_say": "macOS の say",
    "null": "なし",
}
