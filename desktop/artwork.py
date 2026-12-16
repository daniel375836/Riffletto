"""Conservative release matching and bounded, validated cover image cache."""
import hashlib,json,re,time,threading,unicodedata,uuid,subprocess
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.parse import urlencode
import runtime_config as config
_LOCK=threading.Lock();_last=0
USER_AGENT='Riffletto/0.2 (https://github.com/daniel375836/Riffletto)'
def normalize(value):return re.sub(r'[^\w]','',unicodedata.normalize('NFKC',value).casefold())
def key(row):return hashlib.sha256(json.dumps([normalize(row.get(k,'')) for k in ('title','artist','album')]).encode()).hexdigest()
def enabled(row):return row.get('cover_enabled',True) not in (False,'0','false')
def valid_image(path):
    try:
        with Path(path).open('rb') as stream:
            if stream.read(3)!=b'\xff\xd8\xff':return False
            stream.seek(-2,2);return stream.read()==b'\xff\xd9'
    except (OSError,ValueError):return False

def current(row):
    path=Path(row.get('cover_path') or '/nonexistent')
    return path if enabled(row) and row.get('cover_key')==key(row) and valid_image(path) else None
def request(url,limit=2_000_000):
    with urlopen(Request(url,headers={'User-Agent':USER_AGENT}),timeout=12) as response:
        data=response.read(limit+1)
        if len(data)>limit:raise ValueError('Artwork response too large')
        return data

def releases(data,row):
    result={}
    for recording in data.get('recordings',[]):
        if normalize(recording.get('title',''))!=normalize(row['title']):continue
        artists=[c.get('artist',{}).get('name','') for c in recording.get('artist-credit',[]) if isinstance(c,dict)]
        if normalize(row['artist']) not in [normalize(a) for a in artists]:continue
        for release in recording.get('releases',[]):
            if release.get('status')!='Official':continue
            if row.get('album') and normalize(release.get('title',''))!=normalize(row['album']):continue
            try:uuid.UUID(release['id'])
            except (ValueError,KeyError):continue
            group=release.get('release-group',{})
            if 'Compilation' in group.get('secondary-types',[]):continue
            result[release['id']]=release
    return sorted(result.values(),key=lambda r:(r.get('release-group',{}).get('primary-type')!='Album',r.get('date') or '9999',r['id']))[:3]

def match(row):
    global _last
    if not enabled(row):row['cover_status']='Cover art off';return None
    if current(row):return current(row)
    row.pop('cover_path',None);row['cover_key']=key(row)
    if not row.get('title') or not row.get('artist'):return None
    folder=config.CACHE/'covers'
    try:folder.mkdir(parents=True,exist_ok=True)
    except OSError:row['cover_status']='Cover cache unavailable; audio can still download';return None
    target=folder/(key(row)+'.jpg');meta=target.with_suffix('.json')
    with _LOCK:
        try:
            if valid_image(target) and meta.is_file():
                try:
                    info=json.loads(meta.read_text());album=info['album']
                    row.update(cover_path=str(target),cover_album=album,cover_status='Album: '+album);return target
                except (ValueError,KeyError,TypeError):pass
            target.unlink(missing_ok=True);meta.unlink(missing_ok=True)
            time.sleep(max(0,1.1-(time.monotonic()-_last)));_last=time.monotonic()
            quote=lambda s:'"'+s.replace('\\','\\\\').replace('"','\\"')+'"'
            query='recording:'+quote(row['title'])+' AND artist:'+quote(row['artist'])
            try:data=json.loads(request('https://musicbrainz.org/ws/2/recording/?'+urlencode({'query':query,'fmt':'json','limit':25})))
            except Exception:
                time.sleep(1.2);_last=time.monotonic()
                query='recording:'+re.sub(r'[^\w ]',' ',row['title'])+' AND artist:'+re.sub(r'[^\w ]',' ',row['artist'])
                data=json.loads(request('https://musicbrainz.org/ws/2/recording/?'+urlencode({'query':query,'fmt':'json','limit':25})))
            for release in releases(data,row):
                raw=target.with_suffix('.download');tmp=target.with_suffix('.tmp.jpg')
                try:
                    raw.write_bytes(request('https://coverartarchive.org/release/'+release['id']+'/front-250',5_000_000))
                    subprocess.run([config.FFMPEG,'-nostdin','-v','error','-y','-i',str(raw),'-frames:v','1','-vf','scale=250:250:force_original_aspect_ratio=decrease',str(tmp)],check=True,capture_output=True,timeout=20)
                    tmp.replace(target);meta.write_text(json.dumps({'album':release.get('title',''),'release':release['id']}))
                    row.update(cover_path=str(target),cover_album=release.get('title',''),cover_status='Album: '+release.get('title',''))
                    # Limit disk use to 20 MB, retaining the current image.
                    used=target.stat().st_size
                    for old in sorted((p for p in folder.glob('*.jpg') if p!=target),key=lambda p:p.stat().st_mtime,reverse=True):
                        used+=old.stat().st_size
                        if used>20_000_000:old.unlink(missing_ok=True);old.with_suffix('.json').unlink(missing_ok=True)
                    return target
                except Exception:continue
                finally:raw.unlink(missing_ok=True);tmp.unlink(missing_ok=True)
            row['cover_status']='No confident album cover match'
        except Exception:row['cover_status']='Cover lookup unavailable; audio can still download'
    return None
