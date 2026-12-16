# Riffletto

**Turn a song list into an organized music folder.**

Riffletto is a native desktop app that brings yt-dlp downloads, artist tags, audio previews and trimming into one place. Paste your list, choose the recordings you want, and save audio files ready for a local player such as VLC.

![Riffletto desktop interface with song list, recording controls and activity panel](docs/images/desktop.png)
*Actual desktop interface on Linux, showing fictional example song names. Appearance varies by operating system.*

## Why use Riffletto?

- **Prepare a whole list at once.** Paste song titles and artists instead of entering a separate terminal command for every track.
- **Keep your library recognizable.** Save files as `Song - Artist.webm`, with title and artist tags embedded. Album, genre and year are optional. The optional File type selector offers WebM (default), MP3, M4A (AAC), Opus, OGG (Vorbis), FLAC, or WAV. FLAC and WAV take more space and cannot restore quality missing from the source. MP3 uses high-quality variable-bitrate encoding; converting does not improve the source quality.
- **Choose the right recording.** Review search matches before downloading. Every song starts on Don’t Download; selecting first matches for all songs is an explicit shortcut.
- **Keep the part you want.** Listen in the app and drag the waveform handles to cut an intro or a long ending. Editing a saved song creates a separate copy.
- **See what is happening.** The activity panel shows commands, progress, completed song counts, downloaded MB and transfer speed.
- **Build a local collection.** Choose your save folder, then copy the files to another device or open them in VLC. Existing matching files are skipped.

It is useful for people who already use yt-dlp, maintain an offline music folder, or want downloading and tagging in one desktop workflow.

## Listen and trim

![Audio preview and trim selection with draggable mint handles](docs/images/trim.png)
*Actual trim editor using a generated test tone. The highlighted region is the section to keep.*

Click **Listen / trim** beside a song, preview the audio, and adjust the selection. Use **Trim a saved song** for an existing audio file. Cached previews can be reused for the download.

## A simple workflow

1. Type a title and artist into the cards—three blank cards are always available as you type. You can also paste one `Song - Artist` per line or import the publicly visible titles from a Spotify playlist.
2. Click **Find Recordings All** and review the results.
3. Choose a recording, optionally edit its tags, and preview or trim it.
4. Click **Download song** for one track or **Download all** for the selected recordings.
5. Open **Music folder** to find the saved audio.

Spotify import reads playlist names and artists, not Spotify audio. Downloads come from the selected YouTube recording. Only download recordings you are authorized to download.

## Download a preview

Open [GitHub Actions](https://github.com/daniel375836/Riffletto/actions), select the latest successful **Platform checks** run, and download the artifact for your operating system. Extract the entire archive before opening it. GitHub sign-in is required to download artifacts.

These are **unsigned development previews**. FFmpeg (including ffprobe) and Deno must be installed separately. Automated tests and builds pass on Windows, macOS and Linux; physical-device playback still needs manual testing. There is no iOS release.

## Platforms

- Linux: original GTK interface in `desktop/desktop.py`, plus new Qt interface.
- Windows / macOS: new Qt interface in `desktop/main.py`. Requires Python 3.12+, FFmpeg (including ffprobe) and Deno on PATH.

## Desktop setup

Create a virtual environment, install `desktop/requirements-desktop.txt`, and run `python desktop/main.py` using that environment. Install FFmpeg and Deno separately from their official distributions. On macOS with Homebrew: `brew install python ffmpeg deno`. On Windows use official Python, FFmpeg and Deno distributions and add their executables to PATH. Downloaded music defaults to your Music/Riffletto folder; choose another folder in the app.

The Linux GTK setup is documented in `desktop/INSTALL.md`. The existing Linux installation is not modified by this project.

## Testing and builds

`python -m pytest tests -q` runs the local checks. GitHub Actions checks Linux, Windows and macOS desktop code. Native playback on physical devices still need manual device testing. Passing these checks is not a claim of complete platform validation.

Only download recordings you are authorized to download. Spotify import reads public playlist metadata, not Spotify audio. The source excludes personal songs, account information, logs, settings and dependencies. Installed sizes vary by platform; the earlier Linux size is not an estimate for Qt packages.

## Album artwork

Cover art is enabled by default under Optional details. Find Recordings All searches MusicBrainz for matching song and artist names and fetches a release cover from the Cover Art Archive. Entering an album narrows the match. Without an album, official non-compilation albums are preferred, then earlier releases. Matching can still choose a different edition; inspect the preview and turn it off if necessary.

The button beside Select First Matches All toggles all current cards between Turn all cover art off and Turn all cover art on. It does not modify saved files. MP3, M4A and FLAC embed images; WebM, Opus, OGG and WAV save a separate same-named JPEG. Whether a player displays separate images depends on the player. Missing artwork or an unavailable service does not block audio downloads. Queries send the entered title, artist and album-derived selection to public artwork services.

Artwork cache is limited to 20 MB. Desktop dependencies include only Qt Essentials and Addons, without the separate WebEngine/PDF packages.
