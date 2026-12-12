"""exe を作る（PyInstaller の 1 フォルダ形式）。ゲームの tools/build_exe.py から呼ぶ。

    from audiostage.build import BuildSpec, build
    sys.exit(build(BuildSpec(root=ROOT, name="EchoHunt", version="0.1.0",
                             readme=["音のする方へ歩くゲームです。"])))

決めてあること:
- 1 フォルダ形式。1 ファイルにすると、起動のたびに展開が走って、無音の数秒ができる
- --windowed（黒い窓を出さない）
- accessible_output2 と platform_utils は --collect-all（読み上げの DLL を実行時に読むので、入れないと exe だけが黙る）
- ビルドする PC の usercustomize と sitecustomize は入れない（その PC の設定が入ってしまう）
- sounddevice が抱える ASIO 版の PortAudio は入れない（ASIO SDK は提供元との契約が要る）
- audiospace はゲームの外にあるので、パスを足して入れる。データは実行時に開く HRTF の 1 ファイルだけ
- フォルダ名と exe の名前に版を入れる。説明書き（日本語は はじめにお読みください.txt、英語は README.txt）を添える
- build の下に残る、動かない exe の写しは消す（間違えて起動しないように）
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from . import i18n
from .i18n import tr

KIT_ROOT = Path(__file__).resolve().parent.parent

#: 入れない部品（ゲームが使わない、または入れてはいけない）。ほかの部品が「使うかもしれない」と読み込むので、
#: 名前を挙げないと入ってしまう（見本で 70 MB ほど入った）。使うゲームは BuildSpec.include で戻す
EXCLUDES = ("usercustomize", "sitecustomize", "tkinter", "matplotlib", "IPython", "pytest", "_pytest",
            "pyroomacoustics", "wx", "PIL", "netCDF4", "cftime", "cryptography", "Cython", "setuptools",
            "pkg_resources")
#: 見えない所で読み込むので、名前を挙げて入れる部品
HIDDEN = ("audiostage.pygame_app", "audiospace", "sounddevice")
#: audiospace が実行時に開く HRTF（既定の設定で開くのは、この 1 ファイルだけ）
AUDIOSPACE_DATA = ("data/default_horizontal.npz",)


@dataclass
class BuildSpec:
    #: ゲームのフォルダ
    root: Path
    #: exe の名前（英字。版は自動で付ける）
    name: str
    version: str
    #: 入口のスクリプト（root からの相対）
    entry: str = "main.py"
    #: そのまま入れるフォルダやファイル（root からの相対）。読むだけの物（音、データ）
    data: list[str] = field(default_factory=lambda: ["assets"])
    hidden_imports: list[str] = field(default_factory=list)
    #: 説明書きの本文（ゲームの説明と操作）
    readme: list[str] = field(default_factory=list)
    #: 説明書きの終わりに置く文（作った人、作り方、素材の表示など）
    credits: list[str] = field(default_factory=list)
    #: 説明書きの言語（"ja" か "en"）。None なら、作る PC の言語（環境変数 AUDIOSTAGE_LANG があれば、それ）
    language: str | None = None
    #: audiospace のフォルダ（中に audiospace パッケージがある所）。None なら探す
    audiospace: Path | None = None
    #: EXCLUDES に足して外す部品
    excludes: list[str] = field(default_factory=list)
    #: EXCLUDES から外して、入れる部品（wxPython を使うゲームなら ["wx"]）
    include: list[str] = field(default_factory=list)

    @property
    def full_name(self) -> str:
        return f"{self.name}_v{self.version}"

    @property
    def out_dir(self) -> Path:
        return Path(self.root) / "dist" / self.full_name


def find_audiospace() -> Path:
    """audiospace パッケージの親のフォルダ。"""
    from .audio import import_audiospace
    mod = import_audiospace()
    return Path(mod.__file__).resolve().parent.parent


def pyinstaller_args(spec: BuildSpec) -> list[str]:
    root = Path(spec.root)
    aspace = Path(spec.audiospace) if spec.audiospace else find_audiospace()
    sep = ";" if sys.platform == "win32" else ":"
    args = [
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--windowed",
        "--name", spec.full_name,
        "--distpath", str(root / "dist"), "--workpath", str(root / "build"), "--specpath", str(root / "build"),
        "--paths", str(root), "--paths", str(KIT_ROOT), "--paths", str(aspace),
        "--collect-all", "accessible_output2", "--collect-all", "platform_utils",
    ]
    for rel in spec.data:
        src = root / rel
        if not src.exists():
            raise FileNotFoundError(tr(f"同梱する物がありません: {rel}", f"Not found (listed in data): {rel}"))
        dest = rel if src.is_dir() else (str(Path(rel).parent) if str(Path(rel).parent) != "." else ".")
        args += ["--add-data", f"{src}{sep}{dest}"]
    for rel in AUDIOSPACE_DATA:
        src = aspace / "audiospace" / rel
        if not src.exists():
            raise FileNotFoundError(tr(f"audiospace のデータがありません: {src}", f"audiospace data not found: {src}"))
        args += ["--add-data", f"{src}{sep}audiospace/{Path(rel).parent.as_posix()}"]
    for name in (*HIDDEN, *spec.hidden_imports):
        args += ["--hidden-import", name]
    for name in (*EXCLUDES, *spec.excludes):
        if name not in spec.include:
            args += ["--exclude-module", name]
    args.append(str(root / spec.entry))
    return args


def remove_asio(out_dir: Path) -> list[Path]:
    """ASIO 版の PortAudio を取り除く。取り除いたファイルを返す。"""
    removed = []
    for p in sorted(Path(out_dir).rglob("*")):
        if p.is_file() and "asio" in p.name.lower():
            p.unlink()
            removed.append(p)
    return removed


def audiospace_notice(aspace: Path) -> str:
    """audiospace の HRTF の表示文（CC BY なので、データと一緒に配る）。"""
    try:
        if str(aspace) not in sys.path:
            sys.path.insert(0, str(aspace))
        from audiospace import attribution  # type: ignore
        return attribution()
    except Exception:  # noqa: BLE001
        return ""


README_NAMES = {"ja": "はじめにお読みください.txt", "en": "README.txt"}


def write_readme(spec: BuildSpec, notice: str = "") -> Path:
    lang = i18n.normalize(spec.language) or i18n.resolve(None)
    ja = lang == "ja"
    lines = [f"{spec.name} {spec.version}", "", *spec.readme, ""]
    if ja:
        lines += [
            f"{spec.full_name}.exe を起動すると始まります。F1 キーで、その画面の説明を読みます。",
            "",
            "設定とセーブは、この exe と同じフォルダの data フォルダに保存します。",
            f"そこに書き込めないときは、%APPDATA%\\{spec.name} に保存します。",
            "",
        ]
    else:
        lines += [
            f"Start {spec.full_name}.exe to play. F1 reads help for the current screen.",
            "",
            "Settings and saves are kept in the data folder next to this exe.",
            f"If that folder cannot be written, they are kept in %APPDATA%\\{spec.name}.",
            "",
        ]
    if notice:
        lines += ["音の立体化に使っているデータの表示:" if ja else "Data used for 3D sound:", notice, ""]
    if spec.credits:
        lines += [*spec.credits, ""]
    path = spec.out_dir / README_NAMES[lang]
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def build(spec: BuildSpec, clean: bool = False) -> int:
    """exe を作る。できたら 0。"""
    root = Path(spec.root)
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print(tr("[エラー] PyInstaller が入っていません。pip install pyinstaller で入れてください。",
                 "[Error] PyInstaller is not installed. Install it with: pip install pyinstaller"))
        return 1
    try:
        args = pyinstaller_args(spec)
    except (FileNotFoundError, ImportError) as e:
        print(tr(f"[エラー] {e}", f"[Error] {e}"))
        return 1
    if clean:
        for folder in (root / "build" / spec.full_name, spec.out_dir):
            shutil.rmtree(folder, ignore_errors=True)
    print(tr(f"{spec.full_name} を作ります。", f"Building {spec.full_name}."))
    result = subprocess.run(args, cwd=str(root))
    if result.returncode:
        print(tr("[エラー] PyInstaller が失敗しました。", "[Error] PyInstaller failed."))
        return result.returncode
    exe = spec.out_dir / f"{spec.full_name}.exe"
    if not exe.exists():
        print(tr(f"[エラー] できたはずの {exe} がありません。", f"[Error] {exe} was not made."))
        return 1
    # build の下の写しは、隣に _internal が無いので動かない。名前が同じで紛らわしいので消す
    decoy = root / "build" / spec.full_name / f"{spec.full_name}.exe"
    if decoy.exists():
        decoy.unlink()
    for p in remove_asio(spec.out_dir):
        print(tr(f"  取り除いた: {p.name}", f"  removed: {p.name}"))
    aspace = Path(spec.audiospace) if spec.audiospace else find_audiospace()
    write_readme(spec, audiospace_notice(aspace))
    for name, dest in (("LICENSE", "audiospace-LICENSE.txt"), ("ATTRIBUTION.md", "audiospace-ATTRIBUTION.md")):
        if (aspace / name).exists():
            shutil.copy2(aspace / name, spec.out_dir / dest)
    size = sum(f.stat().st_size for f in spec.out_dir.rglob("*") if f.is_file())
    print(tr(f"できました: {exe}（{size / 1024 / 1024:.0f} MB）", f"Done: {exe} ({size / 1024 / 1024:.0f} MB)"))
    return 0
