"""Video, mask, export and feedback logic. `python core.py` runs the self-check."""
import json, os, shutil, subprocess, tempfile, time, uuid
from pathlib import Path
import numpy as np
from PIL import Image

MAX_SECONDS = 20
MODEL = "facebook/sam2.1-hiera-small"
DATA = Path.home() / "Library/Application Support/AMVCutout/corrections"

def ffmpeg(*args):
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, args)], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr[-600:])

def check_duration(seconds):
    if not 0 < seconds <= MAX_SECONDS + 0.05:
        raise ValueError(f"Clip is {seconds:.1f}s. It must be {MAX_SECONDS}s or shorter.")

def load(path, work):
    if Path(path).suffix.lower() not in (".mp4", ".mov"):
        raise ValueError("Only MP4 and MOV are supported.")
    out = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
        "stream=avg_frame_rate:format=duration", "-of", "json", str(path)])
    info = json.loads(out)
    seconds = float(info["format"]["duration"])
    check_duration(seconds)
    fps = info["streams"][0]["avg_frame_rate"]
    for ext, extra in (("png", []), ("jpg", ["-q:v", "2"])):
        (work / ext).mkdir()
        ffmpeg("-i", path, "-vf", f"fps={fps}", "-start_number", 0, *extra, work / ext / f"%05d.{ext}")
    return sorted((work / "png").glob("*.png")), fps, seconds

def cuts(frames):
    """Indices where a new shot starts. shortcut: brightness difference only; misses dissolves."""
    small = [np.asarray(Image.open(f).convert("L").resize((64, 36)), np.int16) for f in frames]
    return [0] + [i for i in range(1, len(small)) if np.abs(small[i] - small[i-1]).mean() > 45] + [len(small)]

def pack(m): return np.packbits(m).tobytes(), m.shape
def unpack(p): return np.unpackbits(np.frombuffer(p[0], np.uint8), count=p[1][0]*p[1][1]).reshape(p[1]).astype(bool)

def smart_fill(rgb, mask, stroke, radius, add):
    """Grow (or erase) the region of similar art under a brush stroke, using GrabCut near the stroke."""
    import cv2
    s = np.zeros(mask.shape, np.uint8)
    cv2.polylines(s, [np.array(stroke, np.int32)], False, 1, max(1, 2 * radius))
    cv2.circle(s, stroke[0], radius, 1, -1)
    ys, xs = np.nonzero(s); pad = max(6 * radius, 30)
    box = np.s_[max(ys.min()-pad, 0):ys.max()+pad, max(xs.min()-pad, 0):xs.max()+pad]
    m, p, out = mask[box], s[box] > 0, mask.copy()
    g = np.where(m, cv2.GC_PR_FGD, cv2.GC_PR_BGD).astype(np.uint8)
    g[p] = cv2.GC_FGD if add else cv2.GC_BGD
    change = np.zeros_like(p)
    fg = (g == cv2.GC_FGD) | (g == cv2.GC_PR_FGD)
    if fg.any() and not fg.all():
        cv2.grabCut(np.ascontiguousarray(rgb[box][..., ::-1]), g, None, np.zeros((1, 65)), np.zeros((1, 65)),
                    5, cv2.GC_INIT_WITH_MASK)
        fg = (g == cv2.GC_FGD) | (g == cv2.GC_PR_FGD)
        change = fg & ~m if add else m & ~fg
    labels = cv2.connectedComponents((change | p).astype(np.uint8))[1]
    keep = np.isin(labels, np.unique(labels[p]))  # only pieces that touch the stroke
    out[box] = m | (keep & change) | p if add else m & ~((keep & change) | p)
    return out

def refine(mask, detail, before=None):
    """0-255 alpha: tracked mask inside, detector's soft edge in a band around it, hand edits kept."""
    import cv2
    m = mask.astype(np.uint8)
    r = max(3, m.shape[1] // 100)  # shortcut: strands further than this from the mask are missed
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
    band = cv2.dilate(m, k).astype(bool) & ~cv2.erode(m, k).astype(bool)
    out = np.where(band, detail, m * 255).astype(np.uint8)
    if before is not None:
        out[mask & ~before] = 255
        out[before & ~mask] = 0
    return out

def paint(rgb, own, area, color=None):
    """Colors for `area`: flat, or blended from the layer's own pixels (ink edge excluded)."""
    import cv2
    out = np.zeros_like(rgb)
    if color:
        out[area] = color
    elif area.any():
        ys, xs = np.nonzero(area)
        box = np.s_[max(ys.min()-40, 0):ys.max()+41, max(xs.min()-40, 0):xs.max()+41]
        inner = cv2.erode(own[box].astype(np.uint8), np.ones((9, 9), np.uint8)).astype(bool)
        if not inner.any(): inner = own[box]
        out[box] = cv2.inpaint(np.ascontiguousarray(rgb[box]), (~inner).astype(np.uint8), 3, cv2.INPAINT_TELEA)
    return out

def wand(rgb, x, y):
    """The connected area inside ink lines: all light (or all dark) pixels joined to the click."""
    import cv2
    light = rgb.mean(axis=2) > 90
    same = (light == light[y, x]).astype(np.uint8)
    labels = cv2.connectedComponents(same, connectivity=4)[1]
    return cv2.dilate((labels == labels[y, x]).astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)

def render(rgb, own, fill, painted):
    hidden = fill & ~own
    out = np.where(hidden[..., None], painted, rgb)
    return np.dstack([out, (own | fill).astype(np.uint8) * 255])

def save_psd(layers, size, target):
    """layers: (name, rgba) listed front to back."""
    from psd_tools import PSDImage
    psd = PSDImage.new("RGBA", size)
    for name, rgba in reversed(layers):
        ys, xs = np.nonzero(rgba[..., 3])
        if len(ys):
            top, left = int(ys.min()), int(xs.min())
            crop = Image.fromarray(rgba[top:ys.max()+1, left:xs.max()+1])
            psd.append(psd.create_pixel_layer(crop, name=name, top=top, left=left))
    psd.save(target)

def export(frames, masks, fps, target, sequence, progress=lambda i, n: None, hole=False, soft=None):
    """sequence: target is a new or empty folder; otherwise a .mov file. Missing masks are transparent."""
    target = Path(target)
    if sequence and target.exists() and any(target.iterdir()):
        raise ValueError("Choose an empty folder.")
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        tmp = Path(tmp); seq = tmp / "seq"; seq.mkdir()
        for i, f in enumerate(frames):
            rgb = np.asarray(Image.open(f).convert("RGB"))
            a = unpack(masks[i]) if i in masks else np.zeros(rgb.shape[:2], bool)
            assert a.shape == rgb.shape[:2], "Mask size does not match the video"
            a = soft(i, a) if soft and i in masks else a.astype(np.uint8) * 255
            if hole: a = 255 - a
            Image.fromarray(np.dstack([rgb, a])).save(seq / f"{i:05d}.png")
            progress(i + 1, len(frames))
        if sequence:
            if target.exists(): target.rmdir()
            seq.rename(target)
        else:
            ffmpeg("-framerate", fps, "-i", seq / "%05d.png", "-c:v", "prores_ks", "-profile:v", "4444",
                   "-pix_fmt", "yuva444p10le", tmp / "out.mov")
            os.replace(tmp / "out.mov", target)

def save_feedback(frames, before, after, points, root=DATA):
    clip = f"{int(time.time())}-{uuid.uuid4().hex[:6]}"
    for i, old in before.items():
        d = Path(root) / f"{clip}_{i:05d}"; d.mkdir(parents=True)
        shutil.copy(frames[i], d / "frame.png")
        Image.fromarray(unpack(old)).save(d / "before.png")
        Image.fromarray(unpack(after[i])).save(d / "after.png")
        (d / "meta.json").write_text(json.dumps({"frame": i, "model": MODEL, "points": points}))

if __name__ == "__main__":
    for bad in (0, 20.5):
        try: check_duration(bad); raise SystemExit("validation failed")
        except ValueError: pass
    art = np.full((100, 100, 3), 230, np.uint8); art[40:60, 10:90] = (40, 90, 50)
    have = np.zeros((100, 100), bool); have[40:60, 10:50] = True
    got = smart_fill(art, have, [(55, 50), (65, 50)], 3, True)
    assert got[40:60, 10:75].mean() > 0.9 and got[:35].sum() == 0
    sq = np.zeros((300, 300), bool); sq[100:200, 100:200] = True
    soft = refine(sq, np.full(sq.shape, 128, np.uint8))
    assert soft[150, 150] == 255 and soft[150, 200] == 128 and soft[10, 10] == 0
    with tempfile.TemporaryDirectory() as t:
        from psd_tools import PSDImage
        own = np.zeros((40, 40), bool); own[10:30, 10:20] = True
        fill = np.zeros_like(own); fill[10:30, 15:25] = True
        art = np.full((40, 40, 3), 90, np.uint8)
        layer = render(art, own, fill, paint(art, own, fill, (255, 0, 0)))
        assert layer[15, 12, 0] == 90 and layer[15, 22, 0] == 255 and layer[0, 0, 3] == 0
        assert abs(int(paint(art, own, fill)[15, 22, 0]) - 90) < 6
        art[:] = 200; art[:, 20] = 0
        assert wand(art, 5, 5)[5, 5] and not wand(art, 5, 5)[5, 30]
        save_psd([("front", layer), ("body", layer)], (40, 40), Path(t) / "a.psd")
        got = list(PSDImage.open(Path(t) / "a.psd"))
        assert [l.name for l in got] == ["body", "front"] and got[0].bbox == (10, 10, 25, 30)
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        ffmpeg("-f", "lavfi", "-i", "testsrc=size=64x48:rate=24:duration=1", "-pix_fmt", "yuv420p", t / "a.mp4")
        frames, fps, _ = load(t / "a.mp4", t)
        m = np.zeros((48, 64), bool); m[:, :32] = True
        assert len(frames) == 24 and (unpack(pack(m)) == m).all()
        export(frames, {0: pack(m)}, fps, t / "seq", True)
        a = np.asarray(Image.open(t / "seq/00000.png"))[..., 3]
        assert len(list((t / "seq").glob("*.png"))) == 24 and a[0, 0] == 255 and a[0, 63] == 0
        export(frames, {0: pack(m)}, fps, t / "a.mov", False)
        n = subprocess.check_output(["ffprobe", "-v", "error", "-count_frames", "-show_entries",
            "stream=nb_read_frames,pix_fmt", "-of", "csv=p=0", str(t / "a.mov")], text=True)
        assert "24" in n and "yuva" in n, n
        export(frames, {0: pack(m)}, fps, t / "hole", True, hole=True)
        h = np.asarray(Image.open(t / "hole/00000.png"))[..., 3]
        assert h[0, 0] == 0 and h[0, 63] == 255
        save_feedback(frames, {0: pack(~m)}, {0: pack(m)}, [], t / "fb")
        assert len(list((t / "fb").glob("*/after.png"))) == 1
    print("self-check passed")
