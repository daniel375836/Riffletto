"""Opt-in, token-authenticated LAN bridge for the native iPhone companion."""
import copy, hashlib, hmac, json, mimetypes, secrets, shutil, socket, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
import app
from audio_cache import fetch_preview

class Bridge(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,address):
        super().__init__(address,Handler)
        self.token=secrets.token_urlsafe(24);self.rows=[];self.files={};self.error='';self.preview_id=None
    def register(self,path):
        path=Path(path).resolve();key=hashlib.sha256(str(path).encode()).hexdigest()[:24];self.files[key]=path;return key
    def launch(self,fn):
        with app.LOCK:
            if app.STATE['busy']:raise ValueError('Another operation is running. Wait for it to finish.')
            app.STATE['busy']=True;self.error=''
        def run():
            try:fn()
            except Exception as error:self.error=str(error)
            finally:app.STATE['busy']=False
        threading.Thread(target=run,daemon=True).start()
    def apple_audio(self,path):
        path=Path(path);stamp=f'{path.resolve()}:{path.stat().st_mtime_ns}:{path.stat().st_size}'
        key=hashlib.sha256(stamp.encode()).hexdigest();folder=app.config.CACHE/'iphone';folder.mkdir(parents=True,exist_ok=True)
        output=folder/(key+'.m4a')
        if not output.exists():
            temp=folder/(key+'.loading.m4a')
            try:
                app.run([app.FFMPEG,'-nostdin','-v','error','-y','-i',str(path),'-map','0:a:0','-vn','-map_metadata','0','-c:a','aac','-b:a','192k','-movflags','+faststart',str(temp)])
                temp.replace(output)
            finally:temp.unlink(missing_ok=True)
        # Keep at most 250 MB of previous transfers; never remove the current file.
        used=output.stat().st_size
        for old in sorted((p for p in folder.glob('*.m4a') if p!=output),key=lambda p:p.stat().st_mtime,reverse=True):
            used+=old.stat().st_size
            if used>250_000_000:old.unlink(missing_ok=True)
        return self.register(output)

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass  # Never log the pairing key or personal song lists.
    def reply(self,status,value):
        data=json.dumps(value).encode();self.send_response(status);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(data)
    def authorized(self):
        return hmac.compare_digest(self.headers.get('Authorization',''),'Bearer '+self.server.token)
    def do_GET(self):
        if not self.authorized():self.reply(401,{'error':'Incorrect pairing key.'});return
        path=urlsplit(self.path).path;s=self.server
        try:
            if path=='/api/state':
                self.reply(200,{'busy':app.STATE['busy'],'message':app.STATE['message'],'error':s.error,'rows':s.rows,'progress':app.STATE['progress'],'preview_id':s.preview_id});return
            if path=='/api/library':
                entries=[]
                for file in sorted(app.MUSIC.glob('*.webm')):
                    entries.append({'id':s.register(file),'name':file.stem})
                self.reply(200,entries);return
            if path.startswith('/api/audio/'):
                key=path.rsplit('/',1)[1];file=s.files.get(key)
                if not file or not file.is_file():self.reply(404,{'error':'Audio expired. Prepare it again.'});return
                self.send_response(200);self.send_header('Content-Type',mimetypes.guess_type(file.name)[0] or 'application/octet-stream');self.send_header('Content-Length',str(file.stat().st_size));self.send_header('Cache-Control','no-store');self.end_headers()
                with file.open('rb') as stream:shutil.copyfileobj(stream,self.wfile)
                return
            self.reply(404,{'error':'Not found'})
        except (BrokenPipeError,ConnectionResetError):pass
        except Exception as error:self.reply(400,{'error':str(error)})
    def do_POST(self):
        if not self.authorized():self.reply(401,{'error':'Incorrect pairing key.'});return
        try:
            length=int(self.headers.get('Content-Length','0'))
            if not 0<length<=1_000_000:raise ValueError('Invalid request size.')
            body=json.loads(self.rfile.read(length));path=urlsplit(self.path).path;s=self.server
            if not isinstance(body,dict):raise ValueError('Expected an object.')
            if path=='/api/search':
                rows=app.parse(body['text'],body.get('order','title'))
                def search():
                    s.rows=rows;s.preview_id=None
                    for i,row in enumerate(rows):row['id']=str(i)
                    app.search(rows)
                s.launch(search)
            elif path=='/api/spotify':
                from spotify_import import import_playlist
                def spotify():
                    rows,note=import_playlist(body['url']);s.rows=rows
                    for i,row in enumerate(rows):row['id']=str(i)
                    app.STATE['message']=note;app.search(rows)
                s.launch(spotify)
            elif path=='/api/download':
                updates=body['rows']
                if not isinstance(updates,list):raise ValueError('Expected a song list.')
                by_id={row['id']:row for row in s.rows};selected=[]
                for update in updates:
                    row=copy.deepcopy(by_id[update['id']]);choice=update.get('choice')
                    if choice is None:continue
                    if type(choice) is not int or not 0<=choice<len(row['candidates']):raise ValueError('Invalid recording choice.')
                    row['choice']=choice
                    for key in ['title','artist','album','genre','year','start','end']:
                        if key in update:row[key]=str(update[key]).strip()
                    if not row['title'] or not row['artist']:raise ValueError('Title and artist are required.')
                    year=row.get('year','')
                    if year and (len(year)!=4 or not year.isascii() or not year.isdigit()):raise ValueError('Year must be four digits.')
                    for key in ['start','end']:app.timestamp(row.get(key,''))
                    selected.append(row)
                if not selected:raise ValueError('Choose at least one recording.')
                def download():
                    app.download(selected)
                    for row in selected:
                        if row['status']=='Complete':row['audio_id']=s.apple_audio(row['file'])
                        elif row['status']=='Already in library':
                            existing=app.existing(row['title'],row['artist'])
                            if existing:row['audio_id']=s.apple_audio(existing)
                    for result in selected:by_id[result['id']].update(result)
                s.launch(download)
            elif path=='/api/preview':
                row=next(row for row in s.rows if row['id']==body['id']);choice=body['choice']
                if type(choice) is not int or not 0<=choice<len(row['candidates']):raise ValueError('Choose a recording.')
                url=row['candidates'][choice]['url'];s.preview_id=None
                def preview():s.preview_id=s.apple_audio(fetch_preview(url))
                s.launch(preview)
            elif path=='/api/prepare':
                file=s.files.get(body['id'])
                if not file or not file.is_file():raise ValueError('File is unavailable.')
                s.preview_id=None
                def prepare():s.preview_id=s.apple_audio(file)
                s.launch(prepare)
            else:self.reply(404,{'error':'Not found'});return
            self.reply(202,{'accepted':True})
        except Exception as error:self.reply(400,{'error':str(error)})

def start_server(host='127.0.0.1',port=0):
    server=Bridge((host,port));threading.Thread(target=server.serve_forever,daemon=True).start();return server

def connection_addresses(port):
    addresses=set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(),None,socket.AF_INET):addresses.add(info[4][0])
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as probe:
            probe.connect(('192.0.2.1',1));addresses.add(probe.getsockname()[0])
    except OSError:pass
    return [f'http://{ip}:{port}' for ip in sorted(addresses) if not ip.startswith('127.')] or [f'http://<laptop-ip>:{port}']

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument('--host',default='127.0.0.1');parser.add_argument('--port',type=int,default=8765);args=parser.parse_args()
    server=start_server(args.host,args.port)
    print('Addresses:',', '.join(connection_addresses(server.server_port)),flush=True)
    print('Pairing key:',server.token,flush=True)
    try:threading.Event().wait()
    except KeyboardInterrupt:server.shutdown();server.server_close()
