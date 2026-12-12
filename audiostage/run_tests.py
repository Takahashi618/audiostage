"""テストをまとめて走らせる。ゲームの tests/run_all.py から呼ぶ。

    python -X utf8 tests\\run_all.py              全部
    python -X utf8 tests\\run_all.py save menu    名前に save か menu を含むものだけ
    python -X utf8 tests\\run_all.py --with-sound 音と読み上げを出したまま

- tests/test_*.py を 1 本ずつ別のプロセスの pytest で走らせ、TIMEOUT_SEC 秒で打ち切る
- 音、読み上げ、窓を止め（AUDIOSTAGE_SILENT、AUDIOSPACE_SILENT、SDL のダミー）、
  データの置き場はテストごとの一時フォルダにする（AUDIOSTAGE_DATA_DIR）
- 守るフォルダ（本物のデータ）の全ファイルの sha256 を前後で比べ、変わっていたら失敗にする
- 出力は失敗した所の最後の TAIL_LINES 行と集計だけ（読み上げで追いやすくする）
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import tempfile
from collections.abc import Iterable, Sequence
from pathlib import Path

from .i18n import join, tr

TIMEOUT_SEC = 120
TAIL_LINES = 15
KIT_ROOT = Path(__file__).resolve().parent.parent


def snapshot(folder: Path) -> dict[str, str]:
    """フォルダの中のファイルの名前と、中身の sha256。"""
    if not folder.exists():
        return {}
    out: dict[str, str] = {}
    for p in sorted(folder.rglob("*")):
        if p.is_file():
            out[p.relative_to(folder).as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def describe_change(before: dict[str, str], after: dict[str, str]) -> list[str]:
    lines: list[str] = []
    for name in sorted(set(before) | set(after)):
        if name not in after:
            lines.append(tr(f"消えたファイル: {name}", f"removed: {name}"))
        elif name not in before:
            lines.append(tr(f"増えたファイル: {name}", f"added: {name}"))
        elif before[name] != after[name]:
            lines.append(tr(f"書き換わったファイル: {name}", f"changed: {name}"))
    return lines


def find_tests(tests_dir: Path, filters: Sequence[str]) -> list[Path]:
    tests = sorted(tests_dir.glob("test_*.py"))
    if filters:
        tests = [p for p in tests if any(f in p.stem for f in filters)]
    return tests


def child_env(data_dir: str, root: Path, with_sound: bool) -> dict[str, str]:
    env = dict(os.environ)
    paths = [str(root), str(KIT_ROOT)]
    if env.get("PYTHONPATH"):
        paths.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(dict.fromkeys(paths))
    env["PYTHONIOENCODING"] = "utf-8"
    env["AUDIOSTAGE_DATA_DIR"] = data_dir
    if with_sound:
        # conftest.py が音と読み上げを止めないように知らせる
        env["AUDIOSTAGE_TEST_WITH_SOUND"] = "1"
        for name in ("AUDIOSTAGE_SILENT", "AUDIOSPACE_SILENT", "SDL_VIDEODRIVER", "SDL_AUDIODRIVER"):
            env.pop(name, None)
    else:
        env.pop("AUDIOSTAGE_TEST_WITH_SOUND", None)
        env["AUDIOSTAGE_SILENT"] = "1"
        env["AUDIOSPACE_SILENT"] = "1"
        env["SDL_VIDEODRIVER"] = "dummy"
        env["SDL_AUDIODRIVER"] = "dummy"
    return env


def run_one(path: Path, root: Path, with_sound: bool, timeout: float) -> tuple[bool, str]:
    """1 本を別のプロセスで走らせ、(通ったか, 出力) を返す。"""
    with tempfile.TemporaryDirectory(prefix="audiostage_test_") as d:
        try:
            proc = subprocess.run(
                [sys.executable, "-X", "utf8", "-m", "pytest", "-q", "-p", "no:cacheprovider", str(path)],
                cwd=root, env=child_env(d, root, with_sound), capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=timeout)
        except subprocess.TimeoutExpired:
            return False, tr(f"{timeout:g} 秒たっても終わりませんでした", f"Did not finish in {timeout:g} seconds")
    return proc.returncode == 0, (proc.stdout or "") + (proc.stderr or "")


def _summary_line(output: str) -> str:
    """pytest の最後の集計の行（"12 passed in 0.31s"）。"""
    for line in reversed(output.strip().splitlines()):
        if " passed" in line or " failed" in line or " error" in line or "no tests ran" in line:
            return line.strip("= ").strip()
    return ""


def main(argv: Sequence[str] | None = None, *, root: Path, protect: Iterable[Path] = (),
         timeout: float = TIMEOUT_SEC) -> int:
    """root: ゲームのフォルダ（tests がある所）。protect: 変わってはいけない本物のデータのフォルダ。"""
    argv = list(sys.argv[1:] if argv is None else argv)
    root = Path(root).resolve()
    with_sound = "--with-sound" in argv
    filters = [a for a in argv if not a.startswith("--")]
    tests = find_tests(root / "tests", filters)
    if not tests:
        print(tr("当てはまるテストがありません。", "No matching tests."))
        return 1
    protect = [Path(p) for p in protect]
    print(tr(f"テストのファイル {len(tests)} 本を走らせます。", f"Running {len(tests)} test files."))
    before = {p: snapshot(p) for p in protect}
    failed: list[str] = []
    counts: list[str] = []
    for path in tests:
        ok, output = run_one(path, root, with_sound, timeout)
        summary = _summary_line(output)
        if summary:
            counts.append(summary)
        if not ok:
            failed.append(path.name)
            print(tr(f"失敗: {path.name}", f"FAILED: {path.name}"))
            for line in output.strip().splitlines()[-TAIL_LINES:]:
                print(f"  {line}")
    passed_cases = sum(_count(c, "passed") for c in counts)
    failed_cases = sum(_count(c, "failed") + _count(c, "error") for c in counts)
    print(tr(f"結果: ファイル {len(tests)} 本のうち、通った {len(tests) - len(failed)} 本、失敗 {len(failed)} 本。"
             f"テストの数は、通った {passed_cases} 件、失敗 {failed_cases} 件。",
             f"Result: of {len(tests)} files, {len(tests) - len(failed)} passed and {len(failed)} failed. "
             f"Tests: {passed_cases} passed, {failed_cases} failed."))
    if failed:
        print(tr("失敗したファイル: ", "Failed files: ") + join(failed))
    changed = False
    for p in protect:
        lines = describe_change(before[p], snapshot(p))
        if lines:
            changed = True
            print(tr(f"注意: 本物のデータ {p} が、テストの前後で変わりました。",
                     f"Warning: the real data in {p} changed during the tests."))
            for line in lines:
                print(f"  {line}")
    if protect and not changed:
        print(tr("本物のデータは変わっていません。", "The real data did not change."))
    return 1 if failed or changed else 0


def _count(summary: str, word: str) -> int:
    """"3 failed, 12 passed in 0.5s" から word の前の数を取る。"""
    for part in summary.replace(" in ", ",").split(","):
        bits = part.strip().split()
        if len(bits) >= 2 and bits[1].startswith(word) and bits[0].isdigit():
            return int(bits[0])
    return 0
