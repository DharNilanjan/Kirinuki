# Kirinuki 切り抜き

<<<<<<< HEAD
AI-assisted cutouts for anime music video editors and manga animators. Kirinuki ("cutting out") runs on your Mac and has two modes:

- **AMV scene masking:** video clip in, transparent ProRes or PNG sequence out
- **Manga animation:** manga panel in, layered PSD out

[Quick start](#quick-start) · [Controls](#controls) · [AI models](#ai-models) · [Limitations](#limitations)

## Quick start

> [!IMPORTANT]
> Requires an Apple silicon Mac, [Homebrew](https://brew.sh) and an internet connection for the first run.

```bash
brew install python@3.11 ffmpeg
=======
Kirinuki (切り抜き, "cutting out") is a desktop tool for anime music video editors and manga animators, built for Apple silicon Macs. It has two modes: **AMV scene masking** and **Manga animation**. Processing runs on your Mac.

## AI models

| Model | Used for |
| --- | --- |
| **SAM 2.1 (Hiera Small)**, by Meta | Selecting by click in both modes, and tracking the selection across video frames |
| **ISNet anime** (`isnet-anime`, run through rembg) | Detecting characters in clips, isolating the character in a panel, and refining hair edges |

SAM 2.1 uses the Apple GPU for video where available, and the processor for manga panels. Both models download on first use.

These tools are classic image processing, not AI models:

| Method | Used for |
| --- | --- |
| GrabCut (OpenCV) | Smart brush |
| Telea inpainting (OpenCV) | Filling from surroundings |
| Connected regions | Ink-line wand |
| Brightness differences | Detecting camera cuts |

## AMV scene masking

**Import and select**
- MP4 or MOV clips up to 20 seconds, by dialog or drag-and-drop
- Automatic character detection, with click and right-click to refine
- Part selection (eyes, hands and so on) and multiple parts from one shot

**Process and review**
- Tracking with progress and cancel
- Playback, frame slider, and overlay, original and cutout views
- Smart or exact brush, undo, redo and reset frame
- Propagate fixes to other frames, then keep or revert
- Optional hair edge refinement for whole characters

**Export**
- ProRes 4444 or PNG sequence with transparency
- Keep only the selection, or remove it and leave a hole

**Corrections**
- Optionally stores your hand-fixed frames and masks locally, with a button to delete them

## Manga animation

**Setup**
- Import a PNG or JPG panel
- Isolate the character, then fix the outline by hand

**Layers**
- Add, rename (double-click), delete and reorder parts
- **Split selected part:** cut a smaller piece out of a part
- **Duplicate layer:** copies can overlap and be trimmed separately
- A **body** layer holds whatever no other layer uses

**Tools**

| Tool | What it does |
| --- | --- |
| Smart brush | Click to select a new part, or paint to grow into the shape |
| Brush | Changes exactly what you paint |
| Lasso / bucket | Circle an area to select or fill it |
| Wand | Takes the area inside ink lines |
| Stamp | Option-click a source, then paint a copy of it (fill mode) |

**Filling hidden areas**
- **Auto-fill gaps** under front layers, with an adjustable overlap distance
- Fill from surroundings or with a chosen color
- Blue highlight for areas that may need fill
- **Nudge** a layer to check for holes

**Export**
- Layered PSD. In After Effects, import as **Composition - Retain Layer Sizes**.

## Saved projects

Click **Save project** in either mode, and reopen or delete projects from the start menu. There is no autosave, and undo history is not saved.

## Requirements

- Apple silicon Mac
- [Homebrew](https://brew.sh)
- `brew install python@3.11 ffmpeg`
- Internet for the first run

## Run

```
>>>>>>> 3ee3a43 (Add manga editing tools, project saving and new README)
bash run.command
```

`run.command` creates a virtual environment, installs the libraries, runs the self-check and opens the app.

<<<<<<< HEAD
<details>
<summary><b>Run from VS Code instead</b></summary>
=======
In VS Code, run these in the terminal and pick `./venv/bin/python` as the interpreter:
>>>>>>> 3ee3a43 (Add manga editing tools, project saving and new README)

```bash
python3.11 -m venv venv
./venv/bin/python -m pip install -r requirements.txt
./venv/bin/python main.py
```

Then select `./venv/bin/python` as the interpreter.

</details>

## AMV scene masking

**Import and select**
- MP4 or MOV clips up to 20 seconds, by dialog or drag-and-drop
- Automatic character detection, with click and right-click to refine
- Part selection (eyes, hands and so on) and multiple parts from one shot

**Process and review**
- Tracking with progress and cancel
- Playback, frame slider, and overlay, original and cutout views
- Smart or exact brush, undo, redo and reset frame
- Propagate fixes to other frames, then keep or revert
- Optional hair edge refinement for whole characters

**Export**
- ProRes 4444 or PNG sequence with transparency
- Keep only the selection, or remove it and leave a hole

**Corrections**
- Optionally stores your hand-fixed frames and masks locally, with a button to delete them

## Manga animation

**Setup**
- Import a PNG or JPG panel
- Isolate the character, then fix the outline by hand

**Layers**
- Add, rename (double-click), delete and reorder parts
- **Split selected part:** cut a smaller piece out of a part
- **Duplicate layer:** copies can overlap and be trimmed separately
- A **body** layer holds whatever no other layer uses

**Tools**

| Tool | What it does |
| --- | --- |
| Smart brush | Click to select a new part, or paint to grow into the shape |
| Brush | Changes exactly what you paint |
| Lasso / bucket | Circle an area to select or fill it |
| Wand | Takes the area inside ink lines |
| Stamp | Option-click a source, then paint a copy of it (fill mode) |

**Filling hidden areas**
- **Auto-fill gaps** under front layers, with an adjustable overlap distance
- Fill from surroundings or with a chosen color
- Blue highlight for areas that may need fill
- **Nudge** a layer to check for holes

**Export**
- Layered PSD. In After Effects, import as **Composition - Retain Layer Sizes**.

## Saved projects

Click **Save project** in either mode, and reopen or delete projects from the start menu. 
> [!WARNING]
> There is no autosave, and undo history is not saved.

## Controls

| Action | Control |
| --- | --- |
| Add | Left-drag or Shift + left-drag |
| Remove | Option + left-drag or right-drag |
| Zoom | Pinch, or Command + scroll |
| Move around | Two-finger scroll |
| Fit to window | Command + 0 |
| Undo / redo | Command + Z / Command + Shift + Z |

<<<<<<< HEAD
## AI models

| Model | Used for |
| --- | --- |
| **SAM 2.1 (Hiera Small)**, by Meta | Selecting by click in both modes, and tracking the selection across video frames |
| **ISNet anime** (`isnet-anime`, run through rembg) | Detecting characters in clips, isolating the character in a panel, and refining hair edges |

SAM 2.1 uses the Apple GPU for video where available, and the processor for manga panels. Both models download on first use.

These tools are classic image processing, not AI models:

| Method | Used for |
| --- | --- |
| GrabCut (OpenCV) | Smart brush |
| Telea inpainting (OpenCV) | Filling from surroundings |
| Connected regions | Ink-line wand |
| Brightness differences | Detecting camera cuts |
=======
## Files

| File | Purpose |
| --- | --- |
| `main.py` | Start menu and saved projects list |
| `app.py` | AMV mode and shared canvas |
| `manga.py` | Manga mode |
| `projects.py` | Saving and reopening projects |
| `core.py` | Masks, fill, video and PSD export (`python core.py` runs the self-check) |
>>>>>>> 3ee3a43 (Add manga editing tools, project saving and new README)

Data is stored in `~/Library/Application Support/AMVCutout/`.

## Limitations

- AMV mode tracks only the shot containing the selected frame.
- The models do not learn from your edits. Corrections are only stored.
- Fine hair, fast motion and black-and-white art may need manual cleanup.
- Filling does not redraw hidden line art or facial features.
- Adding, deleting and reordering layers cannot be undone.
- Apple GPU support in SAM 2 is preliminary.
- No audio export and no packaged `.app`.

<details>
<summary><b>Project structure</b></summary>

| File | Purpose |
| --- | --- |
| `main.py` | Start menu and saved projects list |
| `app.py` | AMV mode and shared canvas |
| `manga.py` | Manga mode |
| `projects.py` | Saving and reopening projects |
| `core.py` | Masks, fill, video and PSD export (`python core.py` runs the self-check) |

Data is stored in `~/Library/Application Support/AMVCutout/`.

</details>
