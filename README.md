# audiostage（オーディオステージ）

audiostage は、画面を見ずに、音と読み上げでゲームを作れる道具です。作ったゲームは、目の見える人も見えない人も一緒に遊べることを目指しています。（English: [README.en.md](README.en.md)）

Python のパッケージです。キーボードとゲームパッドで遊べて、スクリーンリーダー（PC-Talker、NVDA）で読めるゲームに、どのゲームでも要る部品をまとめました。メニュー、設定、キーの割り当て、セーブ、立体音響、読み上げ、テスト、exe 作りです。ゲームを作る人は、遊びの中身を書くことに集中できます。

版は 0.1.0 です。使い方は、これから変わることがあります。

## 目次

1. [できること](#できること)
2. [この作り方について](#この作り方について)
3. [動く環境](#動く環境)
4. [配布物](#配布物)
5. [入れ方](#入れ方)
6. [見本のゲームを遊ぶ](#見本のゲームを遊ぶ)
7. [どのゲームでも同じキー](#どのゲームでも同じキー)
8. [最初のゲームを作る](#最初のゲームを作る)
9. [部品の使い方](#部品の使い方)
10. [テスト](#テスト)
11. [exe にして配る](#exe-にして配る)
12. [ライセンス](#ライセンス)

## できること

- 画面（場面）を重ねて、ゲームを組み立てます。メニュー、確かめる画面、数を選ぶ画面、文を 1 行ずつ読む画面が、はじめからあります
- 読み上げは、動いているスクリーンリーダーへ直接送ります。1 回のキーで出た文は、まとめて 1 回で読みます（続けて送って前の文が切れることを、作りで防ぎます）
- どの画面でも、F1 で説明、F2 で直前の文をもう一度、F3 でいまの状況を読みます。説明の中のキーの名前は、利用者が割り当てたキーで読みます
- 音は、立体音響のライブラリ [audiospace](https://github.com/Takahashi618/audiospace) で鳴らします。ヘッドホンで、前後左右と距離が分かります。音量は 5 つの系統（全体、BGM、環境音、効果音、操作音）に分かれ、読み上げている間は BGM と環境音を下げます
- 設定の画面、キーの割り当ての画面、セーブとロードの画面を、自動で作ります。設定とキーとセーブのファイルが壊れていても、1 つ前の保存か最初の状態で起動します
- ゲームパッドで遊べます。ボタンの名前は Xbox か PlayStation の呼び方で読み、押したボタンが何をするかを聞く画面もあります
- 読み上げる文は日本語と英語です。どちらで読むかは、PC の表示言語か設定で決まります
- 窓も音も読み上げも出さずに、キーを押して、読んだ文と鳴った音を確かめるテストを書けます
- ゲームを exe にする道具があります（PyInstaller）

## この作り方について

audiostage のコードは、AI（Anthropic の Claude）が書きました。作者はコードを書いていません。作者が担ったのは次のことです。

- 何を作るかを決めること。画面を見ずに作れて遊べること、キーボードと読み上げだけで確かめられること
- 遊んで確かめること。見本のゲームと、この土台で作ったゲームを、作者が PC-Talker とゲームパッドで遊んで確かめています
- 直すか直さないかの判断と、公開と保守

コードは自動テスト（土台 232 件、見本のゲーム 38 件）と、作者が遊んだ確認で検証しています。それでも誤りが残っている可能性があります。無保証です。

## 動く環境

- Windows 11 で確かめています。Python は 3.11 以上です。macOS と Linux では確かめていません
- 読み上げは、PC-Talker、NVDA の順に探して、動いているものへ送ります。どちらも動いていなければ、Windows の音声合成（SAPI）で読みます。作者が確かめたのは PC-Talker です
- ヘッドホンで遊ぶことを前提にしています。音の方向で場所を伝えるためです
- ゲームパッドは、SDL がゲームコントローラーとして扱えるもの（Xbox、PlayStation、Switch Pro などのパッド）が使えます。作者が確かめたのは、Xbox のパッドとして見えるパッドです

## 配布物

配布物は 2 種類あります。

- **wheel**（`audiostage-<版>-py3-none-any.whl`）: 土台のパッケージだけです。pip で入れて使います
- **zip**（`audiostage-<版>.zip`）: ソース一式です。次のものが入っています
  - 土台（`audiostage/`）と、そのテスト（`tests/`）
  - 最初のゲームの見本（`examples/bell.py`）。下の「最初のゲームを作る」で説明します
  - 見本のゲーム「音さがし」（`sample/`）。遊べるゲームで、作り方の見本です
  - exe を作る道具の雛形（`tools/build_exe.py`）

## 入れ方

1. Python 3.11 以上を入れます
2. audiospace 0.8.7 以上を入れます。audiospace は PyPI に無いので、[audiospace のリリース](https://github.com/Takahashi618/audiospace/releases)から wheel を取ってきて、そのフォルダで次を実行します（ファイル名は実物に合わせてください）
   ```
   python -m pip install "audiospace-0.8.7-py3-none-any.whl[playback]"
   ```
3. audiostage の wheel を入れます。numpy、pygame-ce、accessible_output2 も一緒に入ります
   ```
   python -m pip install audiostage-0.1.0-py3-none-any.whl
   ```

zip から使うときは、展開したフォルダで次を実行します。`-e` を付けると、フォルダの中のコードをそのまま使います。`[test]` を付けると、テストに使う pytest も入ります。

```
python -m pip install -e .[test]
```

注意が 2 つあります。

- pygame（ce の付かないほう）が入っている環境では、先に `python -m pip uninstall pygame` で外してください。pygame と pygame-ce は、どちらも `pygame` という名前で読み込まれるため、両方あると取り違えます
- audiospace を pip で入れずに zip のまま使うときは、環境変数 `AUDIOSPACE_PATH` に、audiospace の zip を展開したフォルダを書いてください。そこから読み込みます

## 見本のゲームを遊ぶ

zip を展開したフォルダで、次を実行します。

```
python -X utf8 sample\main.py
```

「音さがし」は、広場のどこかで鳴っている目印の音を、歩いて探すゲームです。

- 矢印キーで歩きます。上で北、下で南、左で西、右で東へ 1 メートル進みます
- スペースで、目印の方角と距離を読みます
- 目印の場所に着くと見つけたことになり、5 つ見つけると終わりです
- エスケープで一時停止のメニューを開きます。保存と設定はそこからできます

## どのゲームでも同じキー

audiostage で作ったゲームでは、次のキーがどの画面でも同じ働きをします。

- F1: いまの画面の説明と、使えるキーを読みます
- F2: 直前の文をもう一度読みます。Shift を押しながら F2 で、さらに前の文を読みます
- F3: いまの状況を読みます
- 上と下で選び、エンターで決めます。左と右で値を変えます。Home と End で最初と最後へ、数字キーでその番号の項目へ移ります
- エスケープで戻ります。一番下の画面では、2 回続けて押すと終わります

F1、F2、F3 などは、設定の画面の「キーの割り当て」で変えられます。F10 と F12 は、Windows と PC-Talker が先に使うので割り当てません。

ゲームパッドでは、十字キーか左スティックが上下左右、A が決める、B が戻るです。ビューが F1、左スティックの押し込みが F2、右スティックの押し込みが F3 です。ビューとメニューを一緒に押すと、押したボタンが何をするかを聞く画面を開きます。

## 最初のゲームを作る

zip の `examples/bell.py` は、ベルを鳴らすだけのいちばん小さなゲームです。

```python
from pathlib import Path

import numpy as np

from audiostage import Action, App, Scene, run
from audiostage.i18n import tr


def bell(rate: int) -> np.ndarray:
    """ベルの音。rate（1 秒あたりのサンプル数）を受け取り、モノラルの float32 の配列を返す。"""
    t = np.arange(int(rate * 0.8)) / rate
    wave = sum(np.sin(2 * np.pi * 660 * k * t) / k for k in (1, 2, 3))
    return (0.25 * wave * np.exp(-t / 0.25)).astype(np.float32)


class Room(Scene):
    """ベルのある部屋。"""

    title = ("部屋", "Room")
    help_text = ("ベルのある部屋です。{ring}で鳴らします", "A room with a bell. {ring} rings it")

    def on_action(self, action: str, inp) -> bool:
        if action == "ring":
            self.app.audio.play("bell", position=(2.0, 0.0, 0.0))   # 2 メートル右（東）
            self.say(tr("鳴らしました", "Ding"))
            return True
        return super().on_action(action, inp)   # 戻るキーなど、土台に任せる


def make_app(root: Path, **kwargs) -> App:
    app = App("BellRoom", root,
              actions=[Action("ring", ("ベルを鳴らす", "Ring the bell"), "space")], **kwargs)
    app.audio.add_sound("bell", bell)
    return app


if __name__ == "__main__":
    run(make_app(Path(__file__).resolve().parent), Room())
```

動かすには、次を実行します。「部屋」と読んだら、スペースを押してください。右からベルが聞こえます。

```
python -X utf8 examples\bell.py
```

書いてあることは次のとおりです。

- `Scene` は場面（画面）です。`title` は入ったときに読む名前、`help_text` は F1 で読む説明です
- 説明の中の `{ring}` は、動作 ring に割り当てたキーの読み（「スペース」）に置き換わります。パッドをつないでいる間は、パッドのボタンの名前になります
- `on_action` は、キーを押したときに動作の名前で呼ばれます。自分で扱った動作なら True を返します
- `self.say` で読む文を足します。1 回のキーで足した文は、まとめて 1 回で読みます
- `Action` は、割り当てを変えられる動作です。設定の画面の「キーの割り当て」に並びます。`pad="pad:x"` を付けると、パッドのボタンにも置けます
- `add_sound` は、合成した音に名前を付けます。`play` の `position` は、聞き手から見た位置です。単位はメートルで、x が東、y が北、z が上です。聞き手ははじめ北を向いているので、x が正なら右から聞こえます
- 文は `tr("日本語", "English")` か `("日本語", "English")` の組で書きます。日本語だけ（ただの文字列）で書いても動きます

## 部品の使い方

### 場面を重ねる

- `app.push(場面)` で上に重ね、`app.pop()` で閉じます。`app.replace(場面)` は入れ替え、`app.reset(場面)` は全部を閉じてから入れます
- `Menu(題, [MenuItem(名前, 表示名, on_select=関数), ...])` がメニューです。`enabled` と `disabled_reason` で、選べない項目とその理由を読めます
- `Confirm(問い, はいのときの関数)` は確かめる画面、`Quantity(題, 最小, 最大, 決めたときの関数)` は数を選ぶ画面、`TextScreen(題, 行の並び)` は文を 1 行ずつ読む画面です
- 場面の `update(秒)` は毎フレーム呼ばれます。時間で進む遊びはここに書きます。`status_text()` は F3 で読む文、`keys_help()` は F1 の終わりに読むキーの説明です

### 文の言語

- 組み立てる文は `tr("日本語", "English")` で書きます。呼んだときの言語の側を返します
- ゲームを読み込んだときに決まる文（場面の題と説明、動作と設定の項目の名前）は、`("日本語", "English")` の組で書きます。読むときに言語が選ばれます
- 言語は起動のときに 1 回だけ決まります。順は、環境変数 `AUDIOSTAGE_LANG`（ja か en）、設定の「言語 (Language)」、Windows の表示言語です。設定で変えたときは、次の起動から変わります

### 設定

- ゲームの設定の項目は、`App(..., settings_items=[...])` で足します。`Toggle`（入と切）、`Choice`（選択肢）、`Range`（数）があります
  ```python
  Toggle("hints", ("ヒント", "Hints"), True)
  Range("speed", ("速さ", "Speed"), 3, minimum=1, maximum=5)
  ```
- 値は `app.settings.get("hints")` で読みます。設定の画面は `SettingsScreen()` です。`keys=[...]` で、並べる項目と順を決められます
- 音量の項目を足すときは `volume_setting(系統, 表示名)` を使います（`audiostage.settings`）。系統は `App(..., categories=[...])` で足します

### セーブ

- `SlotsScreen("save", get_state=関数)` で保存の画面、`SlotsScreen("load", on_loaded=関数)` で読み込みの画面を開きます。`get_state` は (データ, 一覧で読む情報) を返す関数です
- `app.autosave(データ, 情報)` でオートセーブします
- データの形を変えたら、`App(..., save_version=2, migrate_save=関数)` で古い版を直して読めます
- 置き場所は、ソースから動かすときはゲームのフォルダの `data`、exe のときは exe の隣の `data` です（書き込めなければ `%APPDATA%\ゲームの名前`）。環境変数 `AUDIOSTAGE_DATA_DIR` でも変えられます

### 音

- `add_sound(名前, 関数)` で合成の音を足します。ゲームのフォルダの `assets\sounds` に同じ名前の音のファイル（wav、ogg、flac、mp3）を置くと、そちらを使います
- `play(名前, 系統, position=..., loop=..., gain=...)` で鳴らし、戻り値で `stop` や `move` をします。`play_bgm`、`play_ambient` は BGM と環境音のループ、`play_ui` は定位しない操作音です
- `set_listener(位置, 向き)` で聞き手を動かします。向きは北から反時計回りの度です（90 が西）
- 操作音（`ui_move`、`ui_confirm` など）は、土台が合成したものがはじめから鳴ります
- `app.rumble(強さ, 秒)` でパッドを震わせます（設定で切れます）

## テスト

土台のテストは、zip を展開したフォルダで次を実行します。窓と音と読み上げを止めて、ファイルごとに走らせ、最後に件数をまとめて読みます。

```
python -X utf8 tests\run_all.py
```

ゲームのテストは、`audiostage.testing` の道具で書きます。`make_app` が音も読み上げも出さない App を作り（`factory` にゲームの App を作る関数を渡します）、`press` がキーを押して、読んだ文と鳴った音を返します。次は、上のベルのゲームのテストです。

```python
from audiostage.testing import make_app, press
from bell import Room, make_app as bell_app


def test_ring(tmp_path):
    app = make_app(tmp_path, factory=bell_app)
    app.start(Room())
    r = press(app, "space")
    assert r.last.text == "鳴らしました"
    assert r.last.sounds == ["bell"]
```

この例は日本語で確かめています。土台のテストは、`tests/conftest.py` で `AUDIOSTAGE_LANG` を ja にして、PC の言語によらず日本語の文で確かめています。ゲームのテストでも、自分の `conftest.py` で同じようにしておくと、どの PC でも同じ文で確かめられます。

## exe にして配る

1. 雛形の `tools/build_exe.py` を、ゲームのフォルダの `tools` へ写します
2. 中の `NAME`（英字の名前）、`VERSION`、`README`（説明書きの本文）などを書き換えます
3. PyInstaller を入れて（`python -m pip install pyinstaller`）、ゲームのフォルダで次を実行します
   ```
   python -X utf8 tools\build_exe.py
   ```

`dist\名前_v版` のフォルダに、exe と説明書き（日本語は `はじめにお読みください.txt`、英語は `README.txt`）ができます。1 ファイルの exe にしないのは、起動のたびに展開が走り、音の出ない数秒ができるためです。

配るときの注意: exe には、pygame-ce（LGPL-2.1）など、ほかの部品も入ります。それぞれのライセンスの表示を添えてください。この道具が添えるのは、audiospace のライセンスと、既定の HRTF の表示（CC BY 4.0）だけです。

## ライセンス

audiostage は MIT ライセンスです（[LICENSE](LICENSE)）。作ったゲームは、売ることも含めて自由に配れます。

使っている部品のライセンスは次のとおりです。

- audiospace: MIT。ただし、既定の HRTF のデータは CC BY 4.0 で、配るときは表示が必要です
- pygame-ce: LGPL-2.1
- numpy: BSD-3-Clause ほか
- accessible_output2: MIT
