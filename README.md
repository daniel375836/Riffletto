# Riffletto

Native music search, downloads, metadata and trimming. Development preview — not a signed or App Store release.

## Platforms

- Linux: original GTK interface in `desktop/desktop.py`, plus new Qt interface.
- Windows / macOS: new Qt interface in `desktop/main.py`. Requires Python 3.12+, FFmpeg (including ffprobe) and Deno on PATH.
- iOS 17+: SwiftUI companion source in `ios/`. Requires a running desktop on the same trusted Wi-Fi for searching and downloading. Saves tagged AAC/M4A files for native playback and sharing. Desktop waveform trim, Spotify import and optional metadata editing are not yet exposed in the iOS UI.

## Desktop setup

Create a virtual environment, install `desktop/requirements-desktop.txt`, and run `python desktop/main.py` using that environment. Install FFmpeg and Deno separately from their official distributions. On macOS with Homebrew: `brew install python ffmpeg deno`. On Windows use official Python, FFmpeg and Deno distributions and add their executables to PATH. Downloaded music defaults to your Music/Riffletto folder; choose another folder in the app.

The Linux GTK setup is documented in `desktop/INSTALL.md`. The existing Linux installation is not modified by this project.

## iPhone

On a Mac with Xcode and XcodeGen installed, run `cd ios && xcodegen generate`, open Riffletto.xcodeproj, choose your signing team and run on your iPhone. Simulator builds do not require signing; installation on a device does. No signed IPA or App Store distribution is provided.

Click **Connect iPhone** in the desktop app and enter its address and session pairing key on the phone. Click the desktop button again to stop sharing. Only use a trusted private network: the local HTTP connection is not encrypted. Sharing is off by default, requires a random key, and exposes only registered music files. No cloud service or analytics. Existing phone files are not overwritten.

## Testing and builds

`python -m pytest tests -q` runs the local checks. GitHub Actions checks Linux, Windows and macOS desktop code and compiles the iOS simulator app. Native playback and real-device networking still need manual device testing. Passing these checks is not a claim of complete platform validation.

Only download recordings you are authorized to download. Spotify import reads public playlist metadata, not Spotify audio. The source excludes personal songs, account information, logs, settings and dependencies. Installed sizes vary by platform; the earlier Linux size is not an estimate for Qt packages.
