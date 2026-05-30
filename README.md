# crate-digger

Fast, keyboard-first culling of a music folder. Point it at a folder, fly
through each track — waveform, album art, metadata, file path — and **keep** or
**toss** with a single keypress. Tossed files go to the macOS Trash and can be
undone.

Built for the "I just downloaded 5 albums, now which tracks do I actually
want?" moment.

![demo placeholder](docs/demo.png)

## Features

- 🎵 **SoundCloud-style waveform** (wavesurfer.js) — click to seek, space to play
- 🖼️ **Embedded album art**, title/artist/album, bit depth · sample rate · format · duration · size
- 📁 **Open any folder** (recurses into album subfolders) with X / N progress
- ⌨️ **Keyboard-first** triage — rip through a crate without touching the mouse
- 🗑️ **Toss to Trash, with undo** — never an unrecoverable delete
- ⚠️ Flags tracks with **no embedded art**

## Install

```bash
cd crate-digger
pip install -e .
```

Requires Python 3.9+. Works best in **Chrome** (Web Audio decodes FLAC for the
waveform; Safari may not).

## Usage

```bash
crate-digger ~/audio/library/qobuz/2026-05-30_traveler
# or the short alias:
cdig ~/path/to/folder
```

It starts a local server and opens your browser. You can also launch it bare
(`crate-digger`) and paste a folder path into the box at the top.

### Keys

| Key | Action |
|-----|--------|
| `Space` | play / pause |
| `←` / `→` | seek ∓5s |
| `J` / `K` | previous / next track (`K` = keep & advance) |
| `D` | toss current → Trash |
| `U` | undo last toss |

Keep is the default — you only ever *explicitly* toss. Tossed files move to
`~/.Trash` and `U` puts the last one back.

## How it works

A small FastAPI server (`crate_digger/server.py`) scans the folder, reads tags
and cover art with `mutagen`, and streams audio with HTTP range support so the
waveform can seek. The UI is a single static page (`static/`) using
`wavesurfer.js` from a CDN. Deletes move files to `~/.Trash`; the server keeps
an in-memory undo stack to restore them.

## Roadmap

- Spectrogram view (spot lossy-sourced "fake" hi-res)
- Cached waveform peaks for instant re-open
- Configurable reject target (`_rejected/` folder vs Trash)
- Multi-select / batch toss
- Vendored wavesurfer for fully offline use

## License

MIT
