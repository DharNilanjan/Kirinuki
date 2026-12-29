"""Save and reopen work. Files are compressed numpy archives plus JSON, never pickle."""
import json, os, tempfile
from pathlib import Path
import numpy as np
import core

FOLDER = core.DATA.parent / "projects"

def write(path, meta, arrays):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "wb") as f:
        np.savez_compressed(f, meta=np.array(json.dumps(meta)), **arrays)
    os.replace(tmp, path)  # a failed save leaves the old file intact

def save_manga(s, path):
    if s.rgb is None: raise ValueError("Import a panel first.")
    index = {id(p): n for n, p in enumerate(s.parts)}
    arrays, parts = {"rgb": s.rgb, "char": s.char["mask"]}, []
    for n, p in enumerate(s.parts):
        if p["within"] is not None and id(p["within"]) not in index:
            p["mask"], p["within"] = p["mask"] & s.limit(p), None  # its parent was deleted
        parts.append({"name": p["name"], "body": p["body"], "copy": p["copy"],
                      "within": None if p["within"] is None else index[id(p["within"])]})
        for k in ("mask", "fill", "paint"): arrays[f"{k}{n}"] = p[k]
    write(path, {"mode": "manga", "parts": parts, "color": s.color}, arrays)

def load_manga(s, meta, z):
    s.load(z["rgb"])
    s.char["mask"] = z["char"]
    parts = [dict(s.blank(d["name"], d["body"]), copy=d["copy"], mask=z[f"mask{n}"], fill=z[f"fill{n}"],
                  paint=z[f"paint{n}"]) for n, d in enumerate(meta["parts"])]
    for p, d in zip(parts, meta["parts"]):
        if d["within"] is not None: p["within"] = parts[d["within"]]
    s.parts, s.color = parts, tuple(meta["color"]) if meta["color"] else None
    s.refresh(0)

SETS = ("masks", "kept", "before")

def save_amv(s, path):
    if not s.frames or s.state_name not in ("select", "review"): raise ValueError("Import a clip and let it finish first.")
    source = next(s.work.glob("source.*"))
    arrays = {"video": np.frombuffer(source.read_bytes(), np.uint8)}
    for name in SETS:
        for i, (bits, shape) in getattr(s, name).items():
            arrays[f"{name}_{i}"] = np.frombuffer(bits, np.uint8)
    w, h = s.canvas.full
    write(path, {"mode": "amv", "ext": source.suffix, "shape": [h, w], "state": s.state_name, "seed": s.seed,
                 "points": s.points, "fixed": sorted(s.fixed), "frame": s.slider.value(),
                 "part": s.part.isChecked(), "hole": s.hole.isChecked()}, arrays)

def load_amv(s, meta, z):
    data = {name: {int(k.split("_")[1]): (z[k].tobytes(), tuple(meta["shape"]))
                   for k in z.files if k.startswith(name + "_")} for name in SETS}
    def restore():
        s.part.setChecked(meta["part"]); s.hole.setChecked(meta["hole"])
        for name in SETS: setattr(s, name, data[name])
        s.seed, s.points, s.fixed = meta["seed"], [tuple(p) for p in meta["points"]], set(meta["fixed"])
        s.stage(meta["state"]); s.slider.setValue(meta["frame"]); s.draw()
        s.info.setText("Project reopened.")
    with tempfile.TemporaryDirectory() as d:
        clip = Path(d) / ("clip" + meta["ext"])
        clip.write_bytes(z["video"].tobytes())
        s.open(str(clip), restore)

def read(path):
    z = np.load(path, allow_pickle=False)
    return json.loads(str(z["meta"])), z
