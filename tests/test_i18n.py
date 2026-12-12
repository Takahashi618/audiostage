"""読み上げる文の言語（i18n）。日本語と英語のどちらでも、文がその言語だけで書かれているか。"""
from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from audiostage import Confirm, Menu, MenuItem, Quantity, SettingsScreen, SlotsScreen, TextScreen, i18n
from audiostage.i18n import join, text, tr
from audiostage.screens import ButtonHelp, KeyConfigScreen
from audiostage.testing import make_app, pad_press, press, push

KIT = Path(__file__).resolve().parents[1] / "audiostage"
#: 日本語の文字（ひらがな、カタカナ、漢字、全角の記号）
JA = re.compile(r"[　-ヿ㐀-鿿＀-￯]")
LOG_FUNCS = {"debug", "info", "warning", "error", "exception", "critical"}

#: 日本語のまま残してよいファイルと、その理由
ALLOWED_FILES = {
    # 読み上げの共通部品の写し。中は変えない（エラーと警告の頭は App が言語に合わせて入れ直す）。
    # 残る日本語は、読み上げの経路の表示名と、文の区切りの記号の表（土台は使わない）
    "speaker.py",
}
#: 日本語のまま残してよい文字列（ファイル名, 文字列）と、その理由
ALLOWED_STRINGS = {
    # 日本語の選択肢は、英語の画面でも日本語の名前を添える（言語を選ぶ所の決まった書き方）
    ("settings.py", "Japanese (日本語)"),
}
#: 日本語の読みの表（使う所で tr を通す）
ALLOWED_TABLES = {("keys.py", "_LETTERS"), ("build.py", "README_NAMES")}
#: この形の条件の if の中は、日本語の側（is_japanese()、lang == "ja" など）
JA_TEST = re.compile(r'is_japanese\(\)|== "ja"|^ja$')


def _untranslated(path: Path) -> list[str]:
    """tr も組も通していない、日本語の文字列を探す（説明の文字列とログの文は除く）。"""
    src = path.read_text(encoding="utf-8")
    tree = ast.parse(src)
    ok: set[int] = set()

    def allow(node: ast.AST) -> None:
        for sub in ast.walk(node):
            ok.add(id(sub))

    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if isinstance(body, list) and body and isinstance(body[0], ast.Expr) \
                and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str):
            allow(body[0])                                       # 説明の文字列
        if isinstance(node, ast.Call):
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
            if isinstance(func, ast.Attribute) and name in LOG_FUNCS:
                for a in node.args:
                    allow(a)                                     # ログ（開発する人が読む）
            elif name == "tr" and node.args:
                allow(node.args[0])                              # tr の日本語の側
        elif isinstance(node, ast.Tuple) and len(node.elts) == 2 \
                and isinstance(node.elts[1], (ast.Constant, ast.JoinedStr)):
            allow(node.elts[0])                                  # (日本語, 英語) の組
        elif isinstance(node, (ast.If, ast.IfExp)) and JA_TEST.search(ast.get_source_segment(src, node.test) or ""):
            for part in (node.body if isinstance(node.body, list) else [node.body]):
                allow(part)
        elif isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and (path.name, t.id) in ALLOWED_TABLES for t in node.targets):
            allow(node.value)
    found = []
    for node in ast.walk(tree):
        if id(node) in ok or not isinstance(node, ast.Constant) or not isinstance(node.value, str):
            continue
        if JA.search(node.value) and (path.name, node.value) not in ALLOWED_STRINGS:
            found.append(f"{path.name}:{node.lineno}: {node.value!r}")
    return found


def test_every_message_has_english():
    """土台の文は、すべて tr か (日本語, 英語) の組で書いてある。"""
    found = []
    for path in sorted(KIT.glob("*.py")):
        if path.name not in ALLOWED_FILES:
            found += _untranslated(path)
    assert not found, "英語の無い文:\n" + "\n".join(found)


def test_tr_and_text_follow_the_language(monkeypatch):
    monkeypatch.setenv(i18n.ENV_VAR, "en")
    i18n.init()
    assert tr("はい", "Yes") == "Yes"
    assert text(("はい", "Yes")) == "Yes" and text("そのまま") == "そのまま"
    assert join(["a", "b"]) == "a, b"
    monkeypatch.setenv(i18n.ENV_VAR, "ja")
    i18n.init()
    assert tr("はい", "Yes") == "はい"
    assert join(["a", "b"]) == "a、b"


def test_language_order(monkeypatch):
    """環境変数、設定、PC の表示言語の順に決める。"""
    monkeypatch.setenv(i18n.ENV_VAR, "en")
    assert i18n.resolve("ja") == "en"
    monkeypatch.delenv(i18n.ENV_VAR)
    assert i18n.resolve("ja") == "ja"
    assert i18n.resolve("en-US") == "en"
    monkeypatch.setattr(i18n, "system_language", lambda: "en")
    assert i18n.resolve("auto") == "en"
    monkeypatch.setattr(i18n, "system_language", lambda: "ja")
    assert i18n.resolve(None) == "ja"


def test_normalize():
    assert i18n.normalize("JA_jp") == "ja"
    assert i18n.normalize("en") == "en"
    assert i18n.normalize("fr") is None
    assert i18n.normalize(3) is None


# --- 英語で動かす ---

def _english(tmp_path, monkeypatch):
    monkeypatch.setenv(i18n.ENV_VAR, "en")
    app = make_app(tmp_path / "game")
    assert app.language == "en"
    app.start(Menu(("タイトル", "Title"), [MenuItem("a", ("あ", "Apple"))], intro=("はじめに", "Hello")))
    return app


def _no_japanese(lines):
    bad = [line for line in lines if JA.search(line)]
    assert not bad, "日本語の混ざった文:\n" + "\n".join(bad)


def _all_said(app):
    return [s.text for s in app.speech.log]


def test_english_settings(tmp_path, monkeypatch):
    app = _english(tmp_path, monkeypatch)
    keys = [s.key for s in app.settings.items if s.key != "language"]
    push(app, SettingsScreen(keys=keys))
    for _ in keys:
        press(app, "right", "left", "confirm", "f1", "f3", "down")
    press(app, "f2", "shift+f2")
    _no_japanese(_all_said(app))
    assert app.settings.line("duck_db").startswith("Lower music and ambience while speaking, ")


def test_english_language_setting(tmp_path, monkeypatch):
    app = _english(tmp_path, monkeypatch)
    push(app, SettingsScreen(keys=["language"]))
    r = press(app, "right")
    assert r.last.text == "Language, Japanese (日本語). 次に起動したときから変わります"   # 選んだ言語で言う
    r = press(app, "right")
    assert r.last.text == "Language, English. This takes effect the next time you start"


def test_english_keys(tmp_path, monkeypatch):
    app = _english(tmp_path, monkeypatch)
    push(app, KeyConfigScreen())
    press(app, "f1", "confirm", "f10", "ctrl+a", "f5")     # 割り当てられないキーの理由、割り当て
    press(app, "down", "confirm", "f5")                    # 使用中のキーと入れ替える
    press(app, "end", "confirm", "home", "confirm")        # すべて元に戻す（確かめる画面で、はい）
    app.pad.added(0, "Test pad")
    app.pad_update()
    press(app, "home", "confirm", "escape")
    _no_japanese(_all_said(app))
    assert app.keymap.reading_for("help") == "F1"
    assert app.key_reading("pad:a") == "A"


def test_english_button_help_and_pad(tmp_path, monkeypatch):
    app = _english(tmp_path, monkeypatch)
    app.pad.added(0, "Test pad")
    app.pad_update()
    push(app, ButtonHelp(app.top))
    pad_press(app, "a", "b", "x", "back", "up")
    press(app, "f3", "escape")
    press(app, "f1")
    app.pad.removed(0)
    app.pad_update()
    _no_japanese(_all_said(app))


def test_english_dialogs_and_saves(tmp_path, monkeypatch):
    app = _english(tmp_path, monkeypatch)
    push(app, Quantity(("数", "Count"), 1, 10, lambda n: None, unit=(" 個", " items")))
    press(app, "f1", "right", "f3", "return")
    push(app, Confirm(("消しますか", "Delete it?"), lambda: None))
    press(app, "f1", "down", "return")
    push(app, TextScreen(("結果", "Results"), [("一", "One"), "Two"], button=("閉じる", "Close")))
    press(app, "down", "down", "return")
    push(app, SlotsScreen("save", get_state=lambda: ({"hp": 1}, {})))
    press(app, "f1", "down", "return", "home", "down", "return", "return")   # 保存、上書き
    push(app, SlotsScreen("load", on_loaded=lambda save: None))
    press(app, "f1", "home", "return", "down", "down", "return")   # オートセーブ（空き）、1 番
    app.autosave({"hp": 2}, {})
    press(app, "escape", "escape")
    _no_japanese(_all_said(app))
    assert app.saves.slot_name(3) == "Slot 3"


def test_english_quit(tmp_path, monkeypatch):
    app = _english(tmp_path, monkeypatch)
    r = press(app, "escape")
    assert r.last.text == "Press Escape again to quit"
    press(app, "escape")
    assert not app.running
    _no_japanese(_all_said(app))


def test_english_errors(tmp_path, monkeypatch):
    app = _english(tmp_path, monkeypatch)
    app.error("Broken")
    app.warning("Careful")
    app.speech.flush()
    assert _all_said(app)[-1] == "[Error] Broken. [Warning] Careful"
