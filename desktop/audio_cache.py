"""Reuse library audio and keep a bounded preview cache keyed by source URL."""
import hashlib,os,threading,unicodedata,re
from pathlib import Path
import app
CACHE=app.config.CACHE/'previews'
LIMIT=50*1024*1024
_LOCK=threading.Lock()
EXTENSIONS={'.webm','.opus','.ogg','.mp3','.m4a','.flac','.wav','.aac','.mp4'}
def normalized(text):return re.sub(r'[^\w]+','',unicodedata.normalize('NFKC',text).casefold())
def find_local(title,artist,preferred=None,root=None):
 if preferred and Path(preferred).is_file():return Path(preferred)
 keys={normalized(title+' - '+artist),normalized(artist+' - '+title)}
 root=Path(root or app.config.music_home())
 roots=list(dict.fromkeys([root,app.MUSIC]))
 for p in (p for folder in roots if folder.exists() for p in folder.rglob('*')):
  if p.is_file() and p.suffix.lower() in EXTENSIONS and normalized(p.stem) in keys:return p
 return None

def cached_path(url):return CACHE/(hashlib.sha256(url.encode()).hexdigest()+'.webm')
def fetch_preview(url):
 with _LOCK:
  CACHE.mkdir(parents=True,exist_ok=True);dest=cached_path(url)
  if app.valid_audio(dest):os.utime(dest,None);return dest
  dest.unlink(missing_ok=True)
  temp=dest.with_name(dest.stem+'.loading.webm')
  try:
   app.yt(['-f','bestaudio[ext=webm]','--newline','--progress','-o',str(temp),url],900)
   if not app.valid_audio(temp):raise ValueError('Downloaded preview is not playable audio. Please try again.')
   temp.replace(dest)
  finally:
   temp.unlink(missing_ok=True)
   for partial in CACHE.glob(temp.name+'.*'):
    if partial.is_file():partial.unlink(missing_ok=True)
  total=dest.stat().st_size
  for p in sorted((p for p in CACHE.glob('*.webm') if p!=dest),key=lambda p:p.stat().st_mtime,reverse=True):
   total+=p.stat().st_size
   if total>LIMIT:p.unlink(missing_ok=True)
  return dest
