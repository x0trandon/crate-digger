"""crate-digger — a local web app for fast, keyboard-first culling of a music folder.

Open a folder, fly through each track (waveform + art + metadata), and keep or
toss with a keypress. Rejected files go to the macOS Trash and can be undone.
"""
from __future__ import annotations

import argparse
import hashlib
import shutil
import threading
import webbrowser
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from mutagen import File as MutagenFile

AUDIO_EXTS = {
    ".flac", ".mp3", ".m4a", ".aac", ".wav", ".aiff", ".aif",
    ".ogg", ".opus", ".wma", ".alac",
}
STATIC = Path(__file__).parent / "static"

app = FastAPI(title="crate-digger")

# ---- in-memory session state -------------------------------------------------
_tracks: dict[str, Path] = {}            # track id -> current path
_undo: list[tuple[Path, Path]] = []      # (path_in_trash, original_path)
_initial_folder: str | None = None


def _tid(path: Path) -> str:
    return hashlib.sha1(str(path).encode()).hexdigest()[:16]


def _scan(folder: Path) -> list[Path]:
    return [
        p for p in sorted(folder.rglob("*"))
        if p.is_file() and p.suffix.lower() in AUDIO_EXTS and not p.name.startswith(".")
    ]


def _extract_art(mf) -> tuple[bytes, str] | None:
    """Return (bytes, mime) of embedded cover art across FLAC / MP3 / MP4."""
    try:
        pics = getattr(mf, "pictures", None)          # FLAC
        if pics:
            return pics[0].data, pics[0].mime or "image/jpeg"
        tags = mf.tags
        if not tags:
            return None
        for k in tags.keys():                          # ID3 APIC
            if k.startswith("APIC"):
                apic = tags[k]
                return apic.data, apic.mime or "image/jpeg"
        if "covr" in tags:                             # MP4
            cov = tags["covr"][0]
            mime = "image/png" if getattr(cov, "imageformat", None) == 14 else "image/jpeg"
            return bytes(cov), mime
    except Exception:
        return None
    return None


def _meta(path: Path) -> dict:
    info = {
        "id": _tid(path),
        "path": str(path),
        "name": path.name,
        "folder": str(path.parent),
        "album_folder": path.parent.name,
        "size": path.stat().st_size if path.exists() else 0,
        "title": path.stem,
        "artist": "",
        "album": "",
        "track_no": None,
        "year": None,
        "duration": None,
        "bit_depth": None,
        "sample_rate": None,
        "bitrate": None,
        "format": path.suffix.lstrip(".").upper(),
        "has_art": False,
    }
    try:
        mf = MutagenFile(path)
        if mf is not None:
            tags = mf.tags
            if tags:
                def g(*keys):
                    for k in keys:
                        v = tags.get(k)
                        if v:
                            return str(v[0]) if isinstance(v, list) else str(v)
                    return None
                info["title"] = g("title", "TIT2", "\xa9nam") or info["title"]
                info["artist"] = g("artist", "TPE1", "\xa9ART") or ""
                info["album"] = g("album", "TALB", "\xa9alb") or ""
                info["track_no"] = g("tracknumber", "TRCK", "trkn")
                info["year"] = g("date", "year", "TDRC", "\xa9day")
            i = getattr(mf, "info", None)
            if i is not None:
                info["duration"] = round(getattr(i, "length", 0) or 0, 1)
                info["sample_rate"] = getattr(i, "sample_rate", None)
                info["bit_depth"] = getattr(i, "bits_per_sample", None)
                info["bitrate"] = getattr(i, "bitrate", None)
            info["has_art"] = _extract_art(mf) is not None
    except Exception:
        pass
    return info


def _move_to_trash(path: Path) -> Path:
    """Move a file into ~/.Trash (macOS), returning its new location."""
    trash = Path.home() / ".Trash"
    trash.mkdir(exist_ok=True)
    dest = trash / path.name
    if dest.exists():
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        dest = trash / f"{path.stem} {stamp}{path.suffix}"
    shutil.move(str(path), str(dest))
    return dest


# ---- static -----------------------------------------------------------------
@app.get("/", response_class=HTMLResponse)
def index():
    return (STATIC / "index.html").read_text()


@app.get("/app.js")
def app_js():
    return Response((STATIC / "app.js").read_text(), media_type="application/javascript")


@app.get("/style.css")
def style_css():
    return Response((STATIC / "style.css").read_text(), media_type="text/css")


# ---- api --------------------------------------------------------------------
@app.get("/api/config")
def api_config():
    return {"initial_folder": _initial_folder}


@app.get("/api/tracks")
def api_tracks(folder: str = Query(...)):
    root = Path(folder).expanduser()
    if not root.exists() or not root.is_dir():
        raise HTTPException(404, f"Not a folder: {root}")
    files = _scan(root)
    _tracks.clear()
    for f in files:
        _tracks[_tid(f)] = f
    return {"folder": str(root), "count": len(files), "tracks": [_meta(f) for f in files]}


@app.get("/api/art/{tid}")
def api_art(tid: str):
    p = _tracks.get(tid)
    if not p or not p.exists():
        raise HTTPException(404)
    mf = MutagenFile(p)
    art = _extract_art(mf) if mf else None
    if not art:
        raise HTTPException(404, "no embedded art")
    data, mime = art
    return Response(data, media_type=mime)


@app.get("/api/audio/{tid}")
def api_audio(tid: str):
    p = _tracks.get(tid)
    if not p or not p.exists():
        raise HTTPException(404)
    # Starlette's FileResponse honors Range requests, so seeking works.
    return FileResponse(p)


@app.post("/api/delete/{tid}")
def api_delete(tid: str):
    p = _tracks.get(tid)
    if not p or not p.exists():
        raise HTTPException(404)
    dest = _move_to_trash(p)
    _undo.append((dest, p))
    return {"ok": True, "trashed": str(dest)}


@app.post("/api/undo")
def api_undo():
    if not _undo:
        return JSONResponse({"ok": False, "reason": "nothing to undo"})
    dest, orig = _undo.pop()
    if dest.exists():
        orig.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(dest), str(orig))
        _tracks[_tid(orig)] = orig
    return {"ok": True, "id": _tid(orig), "path": str(orig)}


def main():
    global _initial_folder
    ap = argparse.ArgumentParser(prog="crate-digger", description=__doc__)
    ap.add_argument("folder", nargs="?", help="folder of audio files to cull")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-open", action="store_true", help="don't auto-open the browser")
    args = ap.parse_args()

    if args.folder:
        _initial_folder = str(Path(args.folder).expanduser().resolve())

    import uvicorn

    url = f"http://127.0.0.1:{args.port}/"
    if _initial_folder:
        url += f"?folder={quote(_initial_folder)}"
    if not args.no_open:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    print(f"crate-digger → {url}")
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
