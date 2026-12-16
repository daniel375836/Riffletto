#!/bin/sh
# Linux user-local installation. No sudo or system modifications.
set -eu
SOURCE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
TARGET="${XDG_DATA_HOME:-$HOME/.local/share}/riffletto/app"
if [ "$(uname -s)" != Linux ]; then
 echo 'This installer supports Linux. Windows and macOS packages are not available yet.'; exit 1
fi
if ! python3 -c 'import gi; gi.require_version("Gtk","3.0"); gi.require_version("Gst","1.0"); from gi.repository import Gtk,Gst; import cairo; import venv; import pip' 2>/dev/null; then
 echo 'Install the desktop dependencies first. On Ubuntu, Debian or Mint:'
 echo 'sudo apt install python3-gi python3-gi-cairo python3-venv python3-pip gir1.2-gtk-3.0 gir1.2-gstreamer-1.0 gstreamer1.0-plugins-base gstreamer1.0-plugins-good gstreamer1.0-libav ffmpeg'
 exit 1
fi
if ! command -v ffmpeg >/dev/null || ! command -v ffprobe >/dev/null; then
 echo 'Install FFmpeg using your Linux package manager (Ubuntu/Mint: sudo apt install ffmpeg).';exit 1
fi
mkdir -p "$TARGET/assets"
if [ "$SOURCE" != "$TARGET" ]; then
 for file in app.py desktop.py player.py trim_timeline.py audio_cache.py artwork.py runtime_config.py spotify_import.py launch.sh install.sh requirements.txt INSTALL.md; do cp "$SOURCE/$file" "$TARGET/$file"; done
 cp "$SOURCE"/assets/riffletto* "$TARGET/assets/"
fi
python3 -m venv --system-site-packages --without-pip "$TARGET/.venv"
python3 -m pip --python "$TARGET/.venv/bin/python" install -r "$TARGET/requirements.txt"
chmod +x "$TARGET/launch.sh"
RIFFLETTO_INSTALL="$TARGET" python3 - <<'PY'
import os
from pathlib import Path
root=Path(os.environ['RIFFLETTO_INSTALL'])
apps=Path(os.environ.get('XDG_DATA_HOME',Path.home()/'.local/share'))/'applications';apps.mkdir(parents=True,exist_ok=True)
def quoted(p):return '"'+str(p).replace('\\','\\\\').replace('"','\\"').replace('`','\\`').replace('$','\\$').replace('%','%%')+'"'
(apps/'riffletto.desktop').write_text('[Desktop Entry]\nType=Application\nName=Riffletto\nComment=Download, tag and trim your music\nExec='+quoted(root/'launch.sh')+'\nIcon='+str(root/'assets/riffletto.svg')+'\nTerminal=false\nCategories=AudioVideo;Audio;\n')
PY
if command -v update-desktop-database >/dev/null; then update-desktop-database "${XDG_DATA_HOME:-$HOME/.local/share}/applications"; fi
printf '\nInstalled Riffletto. Open it from your applications menu.\n'
if ! command -v deno >/dev/null && [ ! -x "$HOME/.deno/bin/deno" ]; then
 echo 'YouTube extraction also requires Deno: https://docs.deno.com/runtime/getting_started/installation/'
fi
