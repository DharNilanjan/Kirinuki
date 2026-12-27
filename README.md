# AMV Cutout

A desktop app for anime music video editors that cuts characters, or parts of them, out of short clips and exports them with transparency. It runs locally on Apple silicon Macs.

## Features

- Import MP4 or MOV clips up to 20 seconds
- Anime character detection, with click-to-select
- Tracking across frames with SAM 2.1
- Smart brush that fills the shape you paint over, with undo, redo and zoom
- Part selection (eyes, hands and so on) and hole export
- ProRes 4444 or PNG sequence export with alpha
- Local storage of your corrections, which you can turn off or delete

## Requirements

- Apple silicon Mac
- [Homebrew](https://brew.sh)
- Python 3.11 and FFmpeg: `brew install python@3.11 ffmpeg`
- Internet for the first run, to download libraries and models

## Run

```
bash run.command
```

The script creates a virtual environment, installs the libraries, runs the self-check and opens the app.

In VS Code, open this folder, run `python3.11 -m venv venv`, `source venv/bin/activate` and `pip install -r requirements.txt` in its terminal, select `./venv/bin/python` as the interpreter, then run `app.py`.

## Use

1. Import a clip.
2. Pick a clear frame and click the character. For an eye or hand, tick **Select a part** first.
3. Brush to fix the selection, then press **Confirm and process**.
4. Review the frames. Brush any mistakes, press **Propagate fixes**, then **Keep** or **Revert**.
5. To cut a second part, press **Add another part**.
6. Export. Tick **Remove the selection** to keep everything except what you selected.

| Action | Control |
| --- | --- |
| Add / erase | Left-drag / right-drag |
| Zoom | Pinch, or Command + scroll |
| Move around | Two-finger scroll |
| Fit to window | Command + 0 |
| Undo / redo | Command + Z / Command + Shift + Z |

## Files

- `app.py`: the interface and model calls
- `core.py`: video, mask, export and feedback logic (`python core.py` runs the self-check)

Saved corrections are kept in `~/Library/Application Support/AMVCutout/corrections`.

## Limitations

- Only the shot containing your selected frame is tracked.
- The app does not learn across clips yet. Corrections are only stored.
- Fine hair, lashes and fast motion may need manual fixes.
- SAM 2 support for Apple GPUs is preliminary.
- There is no audio in exports and no packaged `.app`.
