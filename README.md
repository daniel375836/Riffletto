# Riffletto

Native music search, downloads, metadata and trimming. Development preview — not a signed or App Store release.

## Platforms

- Linux: original GTK interface in `desktop/desktop.py`, plus new Qt interface.
- Windows / macOS: new Qt interface in `desktop/main.py`. Requires Python 3.12+, FFmpeg (including ffprobe) and Deno on PATH.

## Desktop setup

Create a virtual environment, install `desktop/requirements-desktop.txt`, and run `python desktop/main.py` using that environment. Install FFmpeg and Deno separately from their official distributions. On macOS with Homebrew: `brew install python ffmpeg deno`. On Windows use official Python, FFmpeg and Deno distributions and add their executables to PATH. Downloaded music defaults to your Music/Riffletto folder; choose another folder in the app.

The Linux GTK setup is documented in `desktop/INSTALL.md`. The existing Linux installation is not modified by this project.

## Testing and builds

`python -m pytest tests -q` runs the local checks. GitHub Actions checks Linux, Windows and macOS desktop code. Native playback on physical devices still need manual device testing. Passing these checks is not a claim of complete platform validation.

Only download recordings you are authorized to download. Spotify import reads public playlist metadata, not Spotify audio. The source excludes personal songs, account information, logs, settings and dependencies. Installed sizes vary by platform; the earlier Linux size is not an estimate for Qt packages.
