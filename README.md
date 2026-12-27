# Crimson Dialogue

![Crimson Dialogue](branding/logo.png)

This is the source code of [Crimson Dialogue](https://www.nexusmods.com/crimsondesert/mods/4855), my mod for Crimson Desert. It gives Kliff, Damiane and Oongka more to say between quests. It has two parts:

- **The plugin** (`src/`), written in C++. It watches what happens in the game and plays the dialogues.
- **Crimson Dialogue Studio** (`studio/`), written in Python and JavaScript. It's the editor I write the dialogues with. It runs on your own PC and opens in your browser.

It's an early alpha. Changing cutscenes is an experiment and can go wrong, so save first.

## If you just want to play

Get the ASI Plugin and the Original Pack from the [Nexus page](https://www.nexusmods.com/crimsondesert/mods/4855). You don't need anything from here.

## If you want to write your own dialogues

Download `Crimson.Dialogue.Studio.0.5.0.7z` from the [Releases](../../releases) page, unpack it outside the game folder and run `Start Crimson Dialogue Studio.bat`. You need 64-bit Python 3.12 or newer, and the two player files from Nexus. That download is ready to use and has my dialogue packs in it.

## Building the plugin

You need Windows 10 or 11 (64-bit) and the Visual Studio 2022 Build Tools with "Desktop development with C++".

1. If your Build Tools are not in the default folder, change the path at the top of `build.bat`.
2. Run `build.bat`.
3. The plugin is in `out\CrimsonDialogue.asi`.

The plugin on Nexus is the same code, built with `build.bat player`. That puts the dialogues of the Original Pack (`out\player-alpha\conversations.json`, a file Studio exports) inside the ASI, so players need one file less.

`python re\selftest.py out\CrimsonDialogue.asi out\test` runs the plugin's own checks without the game.

## Running the Studio from this code

You need 64-bit Python 3.12 or newer and the game installed.

1. `py -3.12 -m pip install -r requirements.txt`
2. Copy the `Studio\gamedata` folder from the [Studio download](../../releases) into `studio\gamedata`. It holds the names of the game's quests, places and scenes. I left it out here because it's the game's text and not my code.
3. Run `studio\start.bat`. It reads your game files once and then opens the editor at http://127.0.0.1:8765/.

To listen to the game's own lines, add the free program [vgmstream](https://github.com/vgmstream/vgmstream/releases/tag/r2168). Studio shows you how.

**When does it go online?** Only when you ask it to: to install missing Python packages, to make a voice with ElevenLabs, or to translate subtitles with DeepL, Claude or an OpenAI-compatible service. The last two need your own account and key. There is no automatic update and nothing is sent anywhere by itself.

## What is in here

| Folder | What it is |
| --- | --- |
| `src/` | the plugin. The files ending in `_data.h` are lists of names and numbers from the game, made by the scripts in `re/` |
| `studio/` | the editor, with its tests in `studio/tests/` |
| `re/` | the plugin's checks and the scripts that make the `_data.h` files. Some of those need tools that are not in here |
| `CONTRACT.md` | how the plugin and the Studio talk to each other |
| `licenses/` | the licences of Vue and three.js, which the Studio's page uses |

The voices and the dialogues themselves are not in the code here. Players get them with the files on Nexus, and the Studio download has the dialogues too.

## AI

AI helped build the plugin and the Studio. I wrote and directed almost every line of dialogue myself. The voices are made with ElevenLabs.

## Using this code

Please contact TTheTrainWreck on Nexus about reuse or redistribution of Crimson Dialogue or its Original Pack. Third-party parts keep their own licences.

Crimson Desert belongs to Pearl Abyss. This is an unofficial fan project. Thanks to AerowynX for Definitive Mod Manager and to the developers of vgmstream.
