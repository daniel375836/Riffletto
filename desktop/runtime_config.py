"""OS-native user locations and dependency discovery."""
import json, os, shutil, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent
HOME = Path.home()
if sys.platform == 'win32':
    CONFIG = Path(os.environ.get('APPDATA', HOME/'AppData/Roaming'))/'Riffletto'
    DATA = Path(os.environ.get('LOCALAPPDATA', HOME/'AppData/Local'))/'Riffletto'
    CACHE = DATA/'Cache'
elif sys.platform == 'darwin':
    CONFIG = HOME/'Library/Application Support/Riffletto'
    DATA = CONFIG
    CACHE = HOME/'Library/Caches/Riffletto'
else:
    CONFIG = Path(os.environ.get('XDG_CONFIG_HOME', HOME/'.config'))/'riffletto'
    DATA = Path(os.environ.get('XDG_DATA_HOME', HOME/'.local/share'))/'riffletto'
    CACHE = Path(os.environ.get('XDG_CACHE_HOME', HOME/'.cache'))/'riffletto'
def music_home():
    try:
        from PySide6.QtCore import QStandardPaths
        return Path(QStandardPaths.writableLocation(QStandardPaths.MusicLocation) or HOME/'Music')
    except ImportError:
        return HOME/'Music'
def settings():
    try:
        value=json.loads((CONFIG/'settings.json').read_text(encoding='utf-8'))
        return value if isinstance(value,dict) else {}
    except (OSError,ValueError): return {}
def save_setting(key,value):
    CONFIG.mkdir(parents=True,exist_ok=True)
    data=settings(); data[key]=value
    temp=CONFIG/'settings.tmp';temp.write_text(json.dumps(data,indent=2),encoding='utf-8');temp.replace(CONFIG/'settings.json')
def output_folder(): return Path(settings().get('music_folder') or music_home()/'Riffletto').expanduser().resolve()
def save_folder(path):
    path=Path(path).expanduser().resolve();path.mkdir(parents=True,exist_ok=True)
    save_setting('music_folder',str(path));return path
def executable(name,extras=()):
    filename=name+'.exe' if sys.platform=='win32' else name
    override=os.environ.get('RIFFLETTO_'+name.upper().replace('-','_'))
    candidates=[override, shutil.which(filename), str(Path(sys.executable).parent/filename)]
    candidates += [str(Path(base)/filename) for base in ['/opt/homebrew/bin','/usr/local/bin',HOME/'.local/bin',HOME/'.deno/bin',HOME/'scoop/shims']]
    candidates += [str(p) for p in extras]
    return next((str(Path(p).resolve()) for p in candidates if p and Path(p).is_file() and os.access(p,os.X_OK)),filename)
YTDLP=executable('yt-dlp')
FFMPEG=executable('ffmpeg')
FFPROBE=executable('ffprobe',[Path(FFMPEG).with_name('ffprobe.exe' if sys.platform=='win32' else 'ffprobe')])
DENO=executable('deno')
def missing_dependencies():
    return [name for name,path in [('FFmpeg',FFMPEG),('ffprobe',FFPROBE),('Deno',DENO)] if not shutil.which(path)]
