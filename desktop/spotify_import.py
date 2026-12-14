"""Read track names from Spotify's public playlist embed; never fetch audio."""
import json,re
from html.parser import HTMLParser
from urllib.request import Request,urlopen
from urllib.parse import urlparse

class StateParser(HTMLParser):
    def __init__(self):super().__init__();self.inside=False;self.parts=[]
    def handle_starttag(self,tag,attrs):
        if tag=='script' and dict(attrs).get('id')=='__NEXT_DATA__':self.inside=True
    def handle_data(self,data):
        if self.inside:self.parts.append(data)
    def handle_endtag(self,tag):
        if tag=='script':self.inside=False

def playlist_id(value):
    value=value.strip()
    match=re.fullmatch(r'spotify:playlist:([A-Za-z0-9]{22})',value)
    if match:return match[1]
    url=urlparse(value)
    if url.scheme!='https' or url.hostname!='open.spotify.com':raise ValueError('Paste a full Spotify playlist link: https://open.spotify.com/playlist/…')
    match=re.fullmatch(r'/(?:intl-[a-z]+/)?(?:embed/)?playlist/([A-Za-z0-9]{22})/?',url.path)
    if not match:raise ValueError('This must be a Spotify playlist link, not an album or track.')
    return match[1]

def parse_page(html):
    parser=StateParser();parser.feed(html)
    if not parser.parts:raise ValueError('Spotify did not provide a readable playlist. Try a public playlist link.')
    page=json.loads(''.join(parser.parts)).get('props',{}).get('pageProps',{})
    entity=page.get('state',{}).get('data',{}).get('entity',{})
    if not entity:raise ValueError('This playlist is private, unavailable, or not found. Make it public or paste its song list instead.')
    rows=[];skipped=0
    for track in entity.get('trackList',[]):
        title=track.get('title');artist=track.get('subtitle')
        if not title or not artist or not track.get('uri','').startswith('spotify:track:'):skipped+=1;continue
        rows.append({'title':title,'artist':artist,'album':'','status':'Waiting','candidates':[],'choice':None,'error':''})
    if not rows:raise ValueError('No readable songs were found. The playlist may be empty or private.')
    note=f"Imported {len(rows)} songs from {entity.get('name') or entity.get('title') or 'Spotify'}."
    if skipped:note+=f' {skipped} unavailable/non-song entries skipped.'
    if len(entity.get('trackList',[]))>=100:note+=' Spotify may limit this list to the first 100 songs; compare with your playlist before downloading.'
    else:note+=' This is the publicly visible track list; check its count against Spotify.'
    return rows,note

def import_playlist(link):
    url='https://open.spotify.com/embed/playlist/'+playlist_id(link)
    request=Request(url,headers={'User-Agent':'Mozilla/5.0','Accept':'text/html'})
    try:
        with urlopen(request,timeout=30) as response:
            html=response.read(8_000_001)
            if len(html)>8_000_000:raise ValueError('Spotify response was too large.')
        return parse_page(html.decode('utf-8'))
    except ValueError:raise
    except Exception as error:raise ValueError('Could not import from Spotify: '+str(error)) from error
