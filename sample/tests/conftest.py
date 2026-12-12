"""見本のテストの共通の準備。1 本だけ走らせるときも、音と読み上げと窓を止める。"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT.parent):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

# テストの文は日本語で確かめる（英語での確かめは、テストの中で AUDIOSTAGE_LANG を en にする）
os.environ.setdefault("AUDIOSTAGE_LANG", "ja")

if os.environ.get("AUDIOSTAGE_TEST_WITH_SOUND") != "1":
    os.environ.setdefault("AUDIOSTAGE_SILENT", "1")
    os.environ.setdefault("AUDIOSPACE_SILENT", "1")
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    os.environ.setdefault("SDL_AUDIODRIVER", "dummy")


@pytest.fixture(autouse=True)
def _data_dir(tmp_path, monkeypatch):
    """テストごとに、データの置き場を一時フォルダにする（本物の sample/data に触れない）。"""
    monkeypatch.setenv("AUDIOSTAGE_DATA_DIR", str(tmp_path / "data"))
    yield
    from audiostage import i18n
    i18n.reset()   # テストの中で言語を変えても、次のテストは日本語に戻す


@pytest.fixture
def app(tmp_path):
    from audiostage.testing import make_app
    from oto_sagashi import make_app as game_app
    a = make_app(tmp_path / "game", factory=lambda root, **kw: game_app(root, seed=1, **kw))
    yield a
    a.close()
