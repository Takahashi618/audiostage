"""exe を作る設定（PyInstaller は動かさない。本当に作るのは見本のゲームで確かめる）。"""
from __future__ import annotations

import pytest

from audiostage.build import KIT_ROOT, BuildSpec, pyinstaller_args, remove_asio, write_readme


@pytest.fixture
def fake_audiospace(tmp_path):
    a = tmp_path / "audiospace_root"
    (a / "audiospace" / "data").mkdir(parents=True)
    (a / "audiospace" / "__init__.py").write_text("")
    (a / "audiospace" / "data" / "default_horizontal.npz").write_bytes(b"x")
    return a


@pytest.fixture
def game(tmp_path):
    g = tmp_path / "game"
    (g / "assets" / "sounds").mkdir(parents=True)
    (g / "main.py").write_text("")
    return g


def test_args(game, fake_audiospace):
    spec = BuildSpec(root=game, name="Echo", version="0.2.0", audiospace=fake_audiospace)
    args = pyinstaller_args(spec)
    joined = " ".join(args)
    assert "--windowed" in args and "--onefile" not in args
    assert args[args.index("--name") + 1] == "Echo_v0.2.0"
    for name in ("accessible_output2", "platform_utils"):
        assert f"--collect-all {name}" in joined
    for name in ("usercustomize", "sitecustomize"):
        assert f"--exclude-module {name}" in joined
    assert f"--paths {KIT_ROOT}" in joined and f"--paths {fake_audiospace}" in joined
    assert "--hidden-import audiostage.pygame_app" in joined
    assert any(a.endswith("audiospace/data") and "default_horizontal.npz" in a for a in args)
    assert any(a.startswith(str(game / "assets")) and a.endswith("assets") for a in args)
    assert args[-1] == str(game / "main.py")
    assert spec.out_dir == game / "dist" / "Echo_v0.2.0"


def test_include_and_extra_excludes(game, fake_audiospace):
    joined = " ".join(pyinstaller_args(BuildSpec(root=game, name="E", version="1", audiospace=fake_audiospace)))
    assert "--exclude-module wx " in joined
    spec = BuildSpec(root=game, name="E", version="1", audiospace=fake_audiospace, include=["wx"], excludes=["foo"])
    joined = " ".join(pyinstaller_args(spec))
    assert "--exclude-module wx " not in joined and "--exclude-module foo" in joined


def test_missing_data_is_reported(game, fake_audiospace):
    spec = BuildSpec(root=game, name="Echo", version="1", data=["nothing"], audiospace=fake_audiospace)
    with pytest.raises(FileNotFoundError, match="nothing"):
        pyinstaller_args(spec)


def test_remove_asio(tmp_path):
    d = tmp_path / "_internal" / "_sounddevice_data" / "portaudio-binaries"
    d.mkdir(parents=True)
    (d / "libportaudio64bit.dll").write_bytes(b"")
    (d / "libportaudio64bit-asio.dll").write_bytes(b"")
    removed = remove_asio(tmp_path)
    assert [p.name for p in removed] == ["libportaudio64bit-asio.dll"]
    assert (d / "libportaudio64bit.dll").exists()


def test_readme(game, fake_audiospace):
    spec = BuildSpec(root=game, name="Echo", version="0.2.0", readme=["音を探すゲームです。"],
                     audiospace=fake_audiospace)
    spec.out_dir.mkdir(parents=True)
    text = write_readme(spec, "HRTF: 表示文").read_text(encoding="utf-8")
    assert text.startswith("Echo 0.2.0\n\n音を探すゲームです。")
    assert "Echo_v0.2.0.exe を起動すると始まります" in text and "HRTF: 表示文" in text
    spec.credits = ["AI が書きました"]
    text = write_readme(spec, "HRTF: 表示文").read_text(encoding="utf-8")
    assert text.index("HRTF: 表示文") < text.index("AI が書きました")


def test_template_builds_spec():
    """雛形（tools/build_exe.py）が読み込めて、名前が埋まっている。"""
    import importlib.util
    path = KIT_ROOT / "tools" / "build_exe.py"
    module_spec = importlib.util.spec_from_file_location("build_exe_template", path)
    module = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(module)
    assert module.NAME and module.VERSION and module.ENTRY == "main.py"
