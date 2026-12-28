# Kirinuki

A desktop tool for anime music video editors and manga animators, built for Apple silicon Macs. Processing runs locally.

## Modes

### AMV scene masking
Cut a character, or part of one, out of a clip and export it with transparency.

- MP4 or MOV clips up to 20 seconds
- Anime character detection and SAM 2.1 tracking
- Part selection, hole export and optional hair edge refinement
- ProRes 4444 or PNG sequence export

### Manga animation
Turn a panel into a layered PSD for After Effects.

- PNG or JPG import and character isolation
- Named parts, selected by click, lasso or brush
- Flat or blended fill for areas hidden behind other parts
- Layer ordering, nudge preview and PSD export

## Requirements

- Apple silicon Mac
- [Homebrew](https://brew.sh)
- `brew install python@3.11 ffmpeg`
- Internet on first use, to download libraries and models

## Run

```
bash run.command
```

This creates a virtual environment, installs the libraries, runs the self-check and opens the app.

In VS Code, run these in the terminal, then pick `./venv/bin/python` as the interpreter:

```
python3.11 -m venv venv
./venv/bin/python -m pip install -r requirements.txt
./venv/bin/python main.py
```

## Controls

| Action | Control |
| --- | --- |
| Add | Left-drag or Shift + left-drag |
| Remove | Option + left-drag or right-drag |
| Zoom | Pinch, or Command + scroll |
| Move around | Two-finger scroll |
| Fit to window | Command + 0 |
| Undo / redo | Command + Z / Command + Shift + Z |

## Manga workflow

1. Import a panel and isolate the character.
2. Add a part and select it. Tidy it with the brush or lasso.
3. Order the layers, with the front layer at the top.
4. Select the layer underneath and paint any hidden fill.
5. Export the PSD and import it into After Effects as **Composition - Retain Layer Sizes**.

## Files

| File | Purpose |
| --- | --- |
| `main.py` | Start menu |
| `app.py` | AMV mode and shared canvas |
| `manga.py` | Manga mode |
| `core.py` | Masks, fill, video and PSD export (`python core.py` runs the self-check) |

## Limitations

- AMV mode tracks only the shot containing the selected frame.
- The app does not learn across clips. AMV corrections are only stored, in `~/Library/Application Support/AMVCutout/corrections`.
- Fill does not redraw hidden line art or facial features.
- Manga mode has no project saving, so export before quitting.
- Apple GPU support in SAM 2 is preliminary, and masks may need manual cleanup.
- No audio export and no packaged `.app`.
