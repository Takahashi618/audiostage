# audiostage

audiostage is a toolkit for making games with sound and speech, without looking at a screen. The aim is games that sighted and blind players can enjoy together. (日本語: [README.md](README.md))

It is a Python package. It gathers the parts every keyboard and gamepad game needs to work well with screen readers (PC-Talker, NVDA): menus, settings, key remapping, save slots, 3D audio, speech, tests and building an exe. You can concentrate on writing the game itself.

This is version 0.1.0. The API may still change.

## Contents

1. [Features](#features)
2. [How this was made](#how-this-was-made)
3. [Requirements](#requirements)
4. [Downloads](#downloads)
5. [Installing](#installing)
6. [Playing the sample game](#playing-the-sample-game)
7. [Keys that work the same in every game](#keys-that-work-the-same-in-every-game)
8. [Your first game](#your-first-game)
9. [Using the parts](#using-the-parts)
10. [Tests](#tests)
11. [Building an exe](#building-an-exe)
12. [License](#license)

## Features

- You build a game from screens (scenes) stacked on top of each other. Menus, confirmation screens, number pickers and a screen that reads text line by line are included
- Speech goes straight to the running screen reader. All messages produced by one key press are spoken together, so a later message never cuts off an earlier one
- On every screen, F1 reads help, F2 repeats the last message and F3 reads the current status. Key names in help follow the player's own key settings
- Sound is played with the 3D audio library [audiospace](https://github.com/Takahashi618/audiospace). With headphones you can hear direction and distance. Volume is split into five groups (master, music, ambience, sound effects, interface sounds), and music and ambience are lowered while speech is playing
- The settings screen, the key settings screen and the save and load screens are made for you. If the settings, key or save files are damaged, the game starts with the previous copy or with the defaults
- Games can be played with a gamepad. Buttons are named the Xbox way or the PlayStation way, and there is a screen that tells you what each button does
- Speech is in Japanese and English, chosen from the PC's display language or the settings
- You can write tests that press keys and check what was spoken and which sounds played, with no window, sound or speech
- A tool builds your game into an exe (PyInstaller)

## How this was made

The code of audiostage was written by an AI (Anthropic's Claude). The author did not write code. The author's part was:

- Deciding what to make: a toolkit that can be used, and whose games can be played and checked, without looking at a screen
- Playing to check it: the author plays the sample game and games built on this toolkit with PC-Talker and a gamepad
- Deciding what to fix, and publishing and maintaining it

The code is checked by automated tests (232 for the toolkit, 38 for the sample game) and by the author's play testing. Mistakes may still remain. There is no warranty.

## Requirements

- Tested on Windows 11 with Python 3.11 or later. Not tested on macOS or Linux
- Speech goes to PC-Talker or NVDA, whichever is running (PC-Talker is tried first). If neither is running, Windows' own voices (SAPI) are used. The author has tested with PC-Talker
- Headphones are assumed, because direction is part of the game
- Gamepads that SDL handles as game controllers (Xbox, PlayStation, Switch Pro and others) can be used. The author has tested with a pad that shows up as an Xbox controller

## Downloads

There are two downloads.

- **wheel** (`audiostage-<version>-py3-none-any.whl`): the toolkit package only. Install it with pip
- **zip** (`audiostage-<version>.zip`): the full source. It contains
  - the toolkit (`audiostage/`) and its tests (`tests/`)
  - the first-game example (`examples/bell.py`), explained in "Your first game" below
  - the sample game Sound Seeker (`sample/`), a playable game and an example of how to build one
  - a template for building an exe (`tools/build_exe.py`)

## Installing

1. Install Python 3.11 or later
2. Install audiospace 0.8.7 or later. audiospace is not on PyPI, so download the wheel from the [audiospace releases](https://github.com/Takahashi618/audiospace/releases) and run this in its folder (use the real file name)
   ```
   python -m pip install "audiospace-0.8.7-py3-none-any.whl[playback]"
   ```
3. Install the audiostage wheel. numpy, pygame-ce and accessible_output2 are installed with it
   ```
   python -m pip install audiostage-0.1.0-py3-none-any.whl
   ```

To use the zip, run this in the unpacked folder. `-e` uses the code in the folder as it is, and `[test]` also installs pytest for the tests.

```
python -m pip install -e .[test]
```

Two notes:

- If plain pygame (without "ce") is installed, remove it first with `python -m pip uninstall pygame`. Both pygame and pygame-ce are imported as `pygame`, so having both causes mix-ups
- To use audiospace from its zip without installing it, set the environment variable `AUDIOSPACE_PATH` to the folder where you unpacked the audiospace zip

## Playing the sample game

Run this in the unpacked zip folder.

```
python -X utf8 sample\main.py
```

In Sound Seeker, a beacon is sounding somewhere in a square, and you walk around to find it.

- The arrow keys walk 1 meter: Up is north, Down south, Left west and Right east
- Space reads the direction and distance of the beacon
- Reaching the beacon's spot finds it. Find 5 to finish
- Escape opens the pause menu, where you can save and change settings

## Keys that work the same in every game

In games made with audiostage, these keys do the same thing on every screen.

- F1: reads help for the current screen and the keys you can use
- F2: repeats the last message. Shift + F2 goes further back
- F3: reads the current status
- Up and Down choose, Enter confirms, Left and Right change a value. Home and End go to the first and last item, and number keys jump to that item
- Escape goes back. On the bottom screen, press it twice in a row to quit

F1, F2, F3 and the others can be changed under "Key settings" on the settings screen. F10 and F12 cannot be assigned, because Windows and PC-Talker use them first.

On a gamepad, the D-pad or the left stick is up, down, left and right, A confirms and B goes back. View is F1, pressing the left stick is F2, and pressing the right stick is F3. Pressing View and Menu together opens a screen that tells you what each button does.

## Your first game

`examples/bell.py` in the zip is the smallest possible game: it rings a bell.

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

The comments in the code are in Japanese. To run it, use the command below. When you hear "Room", press Space and the bell rings on your right.

```
python -X utf8 examples\bell.py
```

What the code does:

- A `Scene` is a screen. `title` is the name spoken when you enter it, and `help_text` is the help F1 reads
- `{ring}` in the help is replaced by the name of the key assigned to the action ring ("Space"). While a gamepad is connected, it becomes the gamepad button name
- `on_action` is called with the action name when a key is pressed. Return True for actions you handled
- `self.say` adds a message. Messages added during one key press are spoken together
- An `Action` is an action whose key can be changed. It is listed under "Key settings" on the settings screen. Add `pad="pad:x"` to give it a gamepad button too
- `add_sound` names a synthesized sound. `position` in `play` is where the sound is, in meters: x is east, y is north and z is up. The listener starts facing north, so a positive x is heard on the right
- Text is written as `tr("日本語", "English")` or as a pair `("日本語", "English")`. Plain strings in one language also work

## Using the parts

### Stacking screens

- `app.push(scene)` puts a screen on top and `app.pop()` closes it. `app.replace(scene)` swaps the top screen, and `app.reset(scene)` closes all screens and then opens one
- `Menu(title, [MenuItem(name, label, on_select=function), ...])` is a menu. `enabled` and `disabled_reason` make an item unavailable and say why
- `Confirm(question, on_yes)` asks yes or no, `Quantity(title, minimum, maximum, on_done)` picks a number, and `TextScreen(title, lines)` reads text line by line
- A scene's `update(seconds)` is called every frame; put anything that moves with time there. `status_text()` is what F3 reads, and `keys_help()` is the key help at the end of F1

### Language

- Text built at run time is written as `tr("日本語", "English")`, which returns the side for the current language
- Text fixed when the game is loaded (scene titles and help, names of actions and settings) is written as a pair `("日本語", "English")`. The language is chosen when it is read
- The language is decided once, at start-up: the environment variable `AUDIOSTAGE_LANG` (ja or en), then the "Language" setting, then the Windows display language. A change in the settings takes effect the next time the game starts

### Settings

- Add your game's settings with `App(..., settings_items=[...])`. There are `Toggle` (on and off), `Choice` (a list of options) and `Range` (a number)
  ```python
  Toggle("hints", ("ヒント", "Hints"), True)
  Range("speed", ("速さ", "Speed"), 3, minimum=1, maximum=5)
  ```
- Read a value with `app.settings.get("hints")`. The settings screen is `SettingsScreen()`; `keys=[...]` chooses which items it lists and in what order
- For a volume setting use `volume_setting(group, label)` from `audiostage.settings`. Add the sound group with `App(..., categories=[...])`

### Saving

- `SlotsScreen("save", get_state=function)` opens the save screen and `SlotsScreen("load", on_loaded=function)` the load screen. `get_state` returns (data, information read in the slot list)
- `app.autosave(data, information)` autosaves
- If the shape of your data changes, `App(..., save_version=2, migrate_save=function)` converts old saves when they are loaded
- Data is stored in the game folder's `data` when run from source, and in `data` next to the exe for an exe (or `%APPDATA%\game name` if that folder cannot be written). The environment variable `AUDIOSTAGE_DATA_DIR` also sets it

### Sound

- `add_sound(name, function)` adds a synthesized sound. If a sound file with the same name (wav, ogg, flac or mp3) is in the game's `assets\sounds` folder, the file is used instead
- `play(name, group, position=..., loop=..., gain=...)` plays a sound and returns a handle for `stop` and `move`. `play_bgm` and `play_ambient` loop music and ambience, and `play_ui` plays interface sounds that are not placed in space
- `set_listener(position, facing)` moves the listener. Facing is in degrees counterclockwise from north (90 is west)
- The interface sounds (`ui_move`, `ui_confirm` and others) are synthesized by the toolkit, so they work from the start
- `app.rumble(strength, seconds)` vibrates the gamepad (players can turn this off in the settings)

## Tests

To run the toolkit's tests, run this in the unpacked zip folder. Window, sound and speech are turned off, each test file runs on its own, and a short summary is printed at the end. The messages it prints follow the PC's language.

```
python -X utf8 tests\run_all.py
```

Write tests for your game with `audiostage.testing`. `make_app` builds an App with no sound or speech (pass your game's App-making function as `factory`), and `press` presses keys and returns what was spoken and which sounds played. This is a test for the bell game above.

```python
from audiostage.testing import make_app, press
from bell import Room, make_app as bell_app


def test_ring(tmp_path):
    app = make_app(tmp_path, factory=bell_app)
    app.start(Room())
    r = press(app, "space")
    assert r.last.text == "Ding"
    assert r.last.sounds == ["bell"]
```

This example assumes English. The toolkit's own tests are checked in Japanese: `tests/conftest.py` sets `AUDIOSTAGE_LANG` to ja. Set it to en in your own `conftest.py` to test in English.

## Building an exe

1. Copy the template `tools/build_exe.py` to your game's `tools` folder
2. Change `NAME` (a name in English letters), `VERSION`, `README` (the text of the readme) and the rest
3. Install PyInstaller (`python -m pip install pyinstaller`) and run this in your game's folder
   ```
   python -X utf8 tools\build_exe.py
   ```

The exe and a readme (`README.txt` in English, `はじめにお読みください.txt` in Japanese) are made in `dist\name_vversion`. The exe is a folder rather than a single file, because a single-file exe unpacks itself at every start and leaves a few silent seconds.

When you share it: the exe also contains other parts, such as pygame-ce (LGPL-2.1). Include their license notices. This tool adds only audiospace's license and the notice for its default HRTF (CC BY 4.0).

## License

audiostage is under the MIT License ([LICENSE](LICENSE)). You may share the games you make freely, including selling them.

Licenses of the parts it uses:

- audiospace: MIT. Its default HRTF data is under CC BY 4.0, which requires a notice when you share it
- pygame-ce: LGPL-2.1
- numpy: BSD-3-Clause and others
- accessible_output2: MIT
