#!/usr/bin/env python3
import unicodedata
import sys, shutil, errno
import json, os, re, subprocess, tempfile, threading, time, shlex
from collections import deque
from pathlib import Path
ROOT=Path(__file__).resolve().parent
import runtime_config as config
MUSIC=config.output_folder()
YTDLP=config.YTDLP
FFMPEG=config.FFMPEG
FFPROBE=config.FFPROBE
STATE={'busy':False,'message':'Ready','rows':[], 'progress':{'total':0,'done':0,'processed':0,'skipped':0,'failed':0,'bytes':0,'received_bytes':0,'current_bytes':0,'current_fraction':0,'speed':0}}
LOCK=threading.RLock()

LOG=deque(maxlen=2000)
LOG_COUNTER=0

def log(message):
    global LOG_COUNTER
    with LOCK:
        LOG_COUNTER+=1
        LOG.append((LOG_COUNTER,str(message)))

PROGRESS_PREFIX='__MUSIC_PROGRESS__'
PROGRESS_TEMPLATE='download:'+PROGRESS_PREFIX+'{"downloaded":%(progress.downloaded_bytes)j,"total":%(progress.total_bytes)j,"estimate":%(progress.total_bytes_estimate)j,"speed":%(progress.speed)j}'

def update_transfer(line):
    if not line.startswith(PROGRESS_PREFIX):return False
    try:
        data=json.loads(line[len(PROGRESS_PREFIX):]);p=STATE['progress']
        size=max(0,float(data.get('downloaded') or 0));total=float(data.get('total') or data.get('estimate') or 0)
        p['current_bytes']=size;p['speed']=max(0,float(data.get('speed') or 0))
        p['current_fraction']=min(1,size/total) if total>0 else 0
    except (ValueError,TypeError):pass
    return True

def run(args, timeout=300):
    log('$ '+shlex.join([str(x) for x in args]))
    process=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf-8',errors='replace',bufsize=1)
    output=[];errors=[]
    def read(pipe,target,is_json=False):
        for line in pipe:
            if update_transfer(line.rstrip()):continue
            target.append(line)
            if not is_json:log(line.rstrip())
        pipe.close()
    readers=[threading.Thread(target=read,args=(process.stdout,output,'--dump-single-json' in args)),
             threading.Thread(target=read,args=(process.stderr,errors))]
    for reader in readers:reader.start()
    try:process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        process.kill();process.wait()
        for reader in readers:reader.join()
        log('ERROR: Command timed out.')
        raise
    for reader in readers:reader.join()
    if process.returncode:
        log('ERROR: Command exited with code '+str(process.returncode))
        raise RuntimeError((''.join(errors) or ''.join(output))[-1800:])
    log('Command completed successfully.')
    return ''.join(output)

def yt(args, timeout=300):
    command = ([sys.executable, '--yt-dlp'] if getattr(sys, 'frozen', False) else [sys.executable, '-m', 'yt_dlp'])
    return run([*command,'--ignore-config','--no-playlist','--no-warnings','--socket-timeout','20','--retries','2','--js-runtimes','deno:'+config.DENO,*args],timeout)

def clean(s):
    return re.sub(r'[\x00-\x1f/\\:*?"<>|]', '_',s).strip(' .')[:180]

def parse(text,order):
    rows=[]
    for line in text.splitlines():
        line=re.sub(r'^\s*\d+[.)]\s*','',line).strip()
        if not line:continue
        parts=[x.strip() for x in (line.split('\t',1) if '\t' in line else re.split(r'\s+[—–-]\s+',line,maxsplit=1))]
        if len(parts)!=2 or not all(parts):raise ValueError('Use one Title - Artist per line. Could not read: '+line)
        title,artist=parts if order=='title' else parts[::-1]
        rows.append({'title':title,'artist':artist,'album':'','genre':'','year':'','status':'Waiting','candidates':[],'choice':None,'error':''})
    if not rows:raise ValueError('Paste at least one song.')
    if len(rows)>300:raise ValueError('Please use 300 songs or fewer per batch.')
    return rows

def search(rows):
    STATE['search_progress']={'total':len(rows),'done':0}
    try:
        for row in rows:
            STATE['message']='Finding '+row['title'];row.update(status='Searching',error='',candidates=[],choice=None)
            try:
                data=json.loads(yt(['--flat-playlist','--dump-single-json','ytsearch3:'+row['title']+' '+row['artist']+' official audio']))
                row['candidates']=[{'id':e['id'],'title':e.get('title',''),'channel':e.get('channel') or e.get('uploader',''),'duration':e.get('duration'),'verified':bool(e.get('channel_is_verified')),'url':'https://www.youtube.com/watch?v='+e['id']} for e in data.get('entries',[]) if e and re.fullmatch(r'[\w-]{11}',e.get('id',''))]
                row['choice']=None
                row['status']='Choose a recording' if row['candidates'] else 'No matches'
                log(f"Found {len(row['candidates'])} recordings for {row['title']} — {row['artist']}")
            except Exception as e:row['status']='Search failed';row['error']=str(e)
            if row['candidates']:
                from artwork import fetch_cover
                STATE['message']='Looking up album artwork for '+row['title']
                try:
                    fetch_cover(row)
                except (OSError, ValueError) as error:
                    log('Album artwork lookup unavailable: '+str(error))
            STATE['search_progress']['done']+=1
        STATE['message']='Choose the recordings you want. All songs start on Don’t Download.'
    finally:STATE['busy']=False

FORMATS = {'webm':'WebM (default)', 'mp3':'MP3', 'm4a':'M4A (AAC)', 'opus':'Opus', 'ogg':'OGG (Vorbis)', 'flac':'FLAC', 'wav':'WAV'}
FORMAT_CODECS = {
 'webm':['-c:a','copy'], 'mp3':['-c:a','libmp3lame','-q:a','0'],
 'm4a':['-c:a','aac','-b:a','256k'], 'opus':['-c:a','libopus','-b:a','160k'],
 'ogg':['-c:a','libvorbis','-q:a','6'], 'flac':['-c:a','flac'], 'wav':['-c:a','pcm_s16le']}

_audio_checks={}
def valid_audio(path):
    path=Path(path)
    try:
        stat=path.stat()
    except FileNotFoundError:return False
    try:
        if stat.st_size==0:return False
        key=(str(path.resolve()),stat.st_size,stat.st_mtime_ns)
        if key not in _audio_checks:
            result=subprocess.run([FFMPEG,'-nostdin','-v','error','-xerror','-i',str(path),'-map','0:a:0','-f','null','-'],capture_output=True,timeout=120)
            if len(_audio_checks)>128:_audio_checks.clear()
            _audio_checks[key]=result.returncode==0
        return _audio_checks[key]
    except (OSError,subprocess.TimeoutExpired) as error:
        raise RuntimeError('Could not verify audio; check FFmpeg installation or try again: '+str(error)) from error

_encoder_checks={}
def output_codec(format):
    if format!='ogg':return FORMAT_CODECS[format]
    if FFMPEG not in _encoder_checks:
        _encoder_checks[FFMPEG]=subprocess.check_output([FFMPEG,'-hide_banner','-encoders'],text=True,timeout=20)
    if 'libvorbis' in _encoder_checks[FFMPEG]:return FORMAT_CODECS[format]
    if ' vorbis ' in _encoder_checks[FFMPEG]:
        log('Using FFmpeg native Vorbis encoder (stereo)')
        return ['-c:a','vorbis','-strict','experimental','-ac','2','-q:a','6']
    raise ValueError('This FFmpeg installation has no Vorbis encoder. Install a full FFmpeg build or choose another format.')

def existing(title,artist,format='webm'):
    if format not in FORMATS:raise ValueError('Choose a supported file type.')
    target=clean(title+' - '+artist)+'.'+format
    for path in MUSIC.glob('*.'+format):
        if path.name.casefold()!=target.casefold():continue
        if valid_audio(path):return path
        import uuid
        backup=path.with_name(path.name+'.incomplete-'+uuid.uuid4().hex[:8])
        path.rename(backup);log('Preserved unreadable file as '+backup.name)
    return None

def tag(source,dest,title,artist,album='',genre='',year=''):
    format=Path(dest).suffix.lower().lstrip('.')
    if format not in FORMATS:raise ValueError('Choose a supported file type.')
    codec=output_codec(format)
    args=[FFMPEG,'-nostdin','-v','error','-i',str(source),'-map','0:a:0','-vn',*codec,'-map_metadata','-1']
    for scope in ('',' :a:0'):
        flag='-metadata' if not scope else '-metadata:s:a:0'
        for key,value in [('title',title),('artist',artist),('album_artist',artist),('album',album),('genre',genre),('date',year)]:
            if value:args += [flag,key+'='+value]
    run(args+[str(dest)])
    run([FFMPEG,'-nostdin','-v','error','-xerror','-i',str(dest),'-map','0:a:0','-f','null','-'])

def download(rows):
    progress={'total':sum(r['choice'] is not None for r in rows),'done':0,'processed':0,'skipped':0,'failed':0,'bytes':0,'received_bytes':0,'current_bytes':0,'current_fraction':0,'speed':0}
    STATE['progress']=progress
    try:
        MUSIC.mkdir(parents=True,exist_ok=True)
        for row in rows:
            if row['choice'] is None:continue
            progress.update(current_bytes=0,current_fraction=0,speed=0)
            row['error']=''
            try:
                format=row.get('format','webm')
                if format not in FORMATS:raise ValueError('Choose a supported file type.')
                if existing(row['title'],row['artist'],format):row['status']='Already in library';log('Skipped existing file: '+row['title']);continue
                row['status']='Downloading';STATE['message']='Downloading '+row['title']
                with tempfile.TemporaryDirectory(prefix='music-download-',dir=MUSIC) as tmp:
                    tmp=Path(tmp)
                    from audio_cache import cached_path
                    preview=cached_path(row['candidates'][row['choice']]['url'])
                    if valid_audio(preview):
                        shutil.copyfile(preview,tmp/'source.webm');log('Reused saved preview audio')
                    else:
                        yt(['-f','bestaudio[ext=webm]','--newline','--progress','--progress-delta','0.25','--progress-template',PROGRESS_TEMPLATE,'-o',str(tmp/'source.%(ext)s'),row['candidates'][row['choice']]['url']],900)
                    progress['speed']=0
                    source=tmp/'source.webm'
                    progress['current_bytes']=source.stat().st_size
                    row['status']='Tagging and checking audio'
                    tagged=tmp/('tagged.'+format)
                    if row.get('start') or row.get('end'):
                        trimmed=tmp/'trimmed.webm';trim(source,trimmed,row.get('start',''),row.get('end',''));source=trimmed
                    tag(source,tagged,row['title'],row['artist'],row.get('album',''),row.get('genre',''),row.get('year',''))
                    cover=None
                    if row.get('artwork',True):
                        try:
                            from artwork import fetch_cover
                            cover=fetch_cover(row)
                            if cover and format in ('mp3','m4a','flac'):
                                with_cover=tmp/('with-cover.'+format)
                                run([FFMPEG,'-nostdin','-v','error','-i',str(tagged),'-i',str(cover),'-map','0:a:0','-map','1:v:0','-c:a','copy','-c:v','mjpeg','-disposition:v:0','attached_pic',str(with_cover)])
                                run([FFMPEG,'-nostdin','-v','error','-xerror','-i',str(with_cover),'-map','0:a:0','-f','null','-'])
                                tagged=with_cover
                        except Exception as error:log('Artwork unavailable for '+row['title']+': '+str(error))
                    dest=MUSIC/(clean(row['title']+' - '+row['artist'])+'.'+format)
                    # Atomic publish without overwriting an existing song.
                    try:publish(tagged,dest)
                    except FileExistsError:row['status']='Already in library';log('Skipped existing file: '+row['title']);continue
                    if cover:
                        sidecar=dest.with_suffix('.jpg')
                        try:
                            if not sidecar.exists():shutil.copyfile(cover,sidecar)
                        except OSError as error:log('Artwork could not be saved: '+str(error))
                    row['status']='Complete';row['file']=str(dest);log('Saved and verified: '+str(dest))
            except Exception as e:row['status']='Failed';row['error']=str(e)
            finally:
                progress['received_bytes']+=progress.get('current_bytes',0)
                progress.update(current_bytes=0,current_fraction=0,speed=0)
                progress['processed']+=1
                if row['status']=='Complete':
                    progress['done']+=1;progress['bytes']+=Path(row['file']).stat().st_size
                elif row['status']=='Already in library':progress['skipped']+=1
                elif row['status']=='Failed':progress['failed']+=1
        report=config.DATA/'reports';report.mkdir(parents=True,exist_ok=True)
        (report/(time.strftime('%Y-%m-%d_%H-%M-%S')+'.json')).write_text(json.dumps(rows,indent=2))
        STATE['message']='Finished. Completed files are in '+str(MUSIC)
    except Exception as e:
        STATE['message']='Download failed: '+str(e);log(STATE['message'])
    finally:STATE['busy']=False

def timestamp(value):
    if not str(value).strip():return None
    parts=str(value).strip().split(':')
    if len(parts)>3 or any(not re.fullmatch(r'\d+(?:\.\d+)?',p) for p in parts):raise ValueError('Use seconds or minutes:seconds, such as 1:30.')
    if len(parts)>1 and any(float(p)>=60 for p in parts[1:]):raise ValueError('Seconds and minutes after a colon must be below 60.')
    total=0
    for part in parts:total=total*60+float(part)
    return total

def trim(source,dest,start='',end=''):
    start=timestamp(start) or 0;end=timestamp(end)
    info=subprocess.run([FFMPEG,'-i',str(source)],capture_output=True,text=True).stderr
    match=re.search(r'Duration: (\d+:\d+:\d+\.\d+)',info)
    if not match:raise ValueError('Could not read the song duration.')
    duration=timestamp(match.group(1))
    if start>=duration or (end is not None and (end<=start or end>duration+.1)):
        raise ValueError(f'Choose a start/end within the song ({duration:.1f} seconds), with end after start.')
    args=[FFMPEG,'-nostdin','-v','error','-i',str(source),'-ss',str(start)]
    if end is not None:args+=['-t',str(end-start)]
    run(args+['-map','0:a:0','-vn','-map_metadata','0','-c:a','libopus','-b:a','160k',str(dest)])
    run([FFMPEG,'-nostdin','-v','error','-xerror','-i',str(dest),'-f','null','-'])

def edit_existing(source,start,end):
    STATE.update(busy=True,message='Trimming '+source.name)
    try:
        with tempfile.TemporaryDirectory(prefix='music-trim-',dir=source.parent) as temp:
            output=Path(temp)/'edited.webm';trim(source,output,start,end)
            dest=source.with_name(source.stem+' (edited).webm');i=2
            while True:
                try:publish(output,dest);break
                except FileExistsError:dest=source.with_name(source.stem+f' (edited {i}).webm');i+=1
        STATE['message']='Saved '+dest.name+' — original kept.';log(STATE['message'])
    except Exception as e:STATE['message']='Trim failed: '+str(e);log(STATE['message'])
    finally:STATE['busy']=False


def publish(source, dest):
    """Never overwrite an existing song, including on filesystems without hard links."""
    try:
        os.link(source, dest)
    except OSError as error:
        if error.errno not in (errno.EXDEV, errno.EPERM, errno.EACCES, errno.ENOTSUP, errno.ENOSYS):
            raise
        created = False
        try:
            with open(dest, 'xb') as output, open(source, 'rb') as original:
                created = True
                shutil.copyfileobj(original, output)
        except BaseException:
            if created: Path(dest).unlink(missing_ok=True)
            raise


def blank_row():
    return dict(title='',artist='',album='',genre='',year='',status='Enter a song title and artist',candidates=[],choice=None,error='')

def manual_rows(rows):
    result=[]
    for row in rows:
        title=row.get('title','').strip();artist=row.get('artist','').strip()
        if not title and not artist:continue
        if not title or not artist:raise ValueError('Enter both a song title and artist, or leave the card empty.')
        row.update(title=title,artist=artist);result.append(row)
    if not result:raise ValueError('Enter at least one song title and artist.')
    return result
