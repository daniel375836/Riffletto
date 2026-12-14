# Riffletto for Linux

Riffletto is a native GTK 3 music downloader, previewer and waveform trim editor.
This source release targets desktop Linux. It is tested on this Linux Mint
laptop; other distributions, architectures, Windows and macOS are not yet
validated. It is not an Android/iPhone application.

## Install

Extract the archive, open a terminal in its folder, and run `./install.sh`.
The installer checks dependencies, creates a private Python environment,
installs yt-dlp from PyPI, and adds Riffletto to your applications menu.
It does not use sudo, execute downloaded installation scripts, or copy personal
music. Internet access is needed to install yt-dlp.

On Ubuntu/Mint/Debian, the prerequisite packages are:

```
sudo apt install python3-gi python3-gi-cairo python3-venv python3-pip gir1.2-gtk-3.0 gir1.2-gstreamer-1.0 gstreamer1.0-plugins-base gstreamer1.0-plugins-good gstreamer1.0-libav ffmpeg
```

Install Deno using its official instructions:
https://docs.deno.com/runtime/getting_started/installation/
Other distributions need equivalent GTK 3, PyGObject, Cairo, GStreamer audio
plugins, Python venv, and FFmpeg packages from their package manager.

## Files and settings

- File/folder dialogs use GtkFileChooserNative and the system portal when available.
- A new installation saves songs to the user's Music/Riffletto folder.
- Change download folder in the app chooses another location and remembers it.
- Settings: `$XDG_CONFIG_HOME/riffletto` (normally `~/.config/riffletto`).
- Reports/app installation: `$XDG_DATA_HOME/riffletto` (normally `~/.local/share/riffletto`).
- Preview cache: `$XDG_CACHE_HOME/riffletto` (normally `~/.cache/riffletto`).
- Logs: `$XDG_STATE_HOME/riffletto` (normally `~/.local/state/riffletto`).
- Dependencies are found in the private environment, PATH, or standard user locations.
  Optional overrides: RIFFLETTO_FFMPEG, RIFFLETTO_FFPROBE, RIFFLETTO_YT_DLP, RIFFLETTO_DENO.

The release excludes private settings, reports, caches, songs, logs, the existing
virtual environment, and this laptop's Ubuntu-specific FFmpeg binaries.
The small archive is source code: required libraries are installed separately.

To update yt-dlp, run the installed `python3 -m pip --python .venv/bin/python install -U "yt-dlp[default]"`.
To uninstall, remove the installed app folder and `applications/riffletto.desktop`.
Keep the selected download folder to preserve your music.

## Appearance

The upper-right appearance button switches Dark / Light with one click for the app and its custom
dialogs together. Dark is the default; your preference is saved per user.
Native file dialogs continue to follow the operating system appearance.

## Disk usage

The app folder size excludes external dependencies. On the development laptop,
Riffletto uses about 2 MB, the separate yt-dlp environment 50 MB, and Deno
96 MB: about 148 MB together, or 152 MB including the current preview cache.
Shared system libraries and downloaded songs are excluded. The app environment
uses the system pip installer instead of retaining a duplicate 16 MB copy. Fresh-install sizes vary; the source archive is not the
full installed footprint.

## Song actions

Download all downloads the rows with a selected recording; Don’t Download rows
are skipped. Each song has equal-width Listen / trim and Download song buttons.
Trim ranges are chosen on the waveform; the old from/to fields are hidden.

Riffletto opens maximized, with normal window controls rather than fullscreen.

Each song has a collapsed Optional details section for Album, Genre and Year.
All are optional; supplied values are embedded in the downloaded audio.
Year accepts four digits. Existing library files are still skipped.
