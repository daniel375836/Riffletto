"""Find front covers for official releases in MusicBrainz and Cover Art Archive."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
import threading
import time
import unicodedata
import uuid
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import runtime_config as config

CACHE = config.CACHE / 'album-covers'
LIMIT = 25 * 1024 * 1024
_LOCK = threading.Lock()
_LAST_SEARCH = 0.0
_USER_AGENT = 'Riffletto/1.0 (https://github.com/daniel375836/Riffletto)'


def normalize(value):
    return re.sub(r'[^\w]', '', unicodedata.normalize('NFKC', value).casefold())


def cover_path(row):
    identity = [normalize(row.get(field, '')) for field in ('title', 'artist', 'album')]
    digest = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
    return CACHE / (digest + '.jpg')


def chosen_cover(row):
    path = cover_path(row)
    try:
        with path.open('rb') as image:
            if image.read(3) == b'\xff\xd8\xff':
                image.seek(-2, 2)
                if image.read() == b'\xff\xd9':
                    return path
    except OSError:
        pass
    return None


def request(url, limit):
    with urlopen(Request(url, headers={'User-Agent': _USER_AGENT}), timeout=6) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError('Artwork response exceeds size limit.')
    return data


def matching_releases(data, row):
    title, artist, album = (normalize(row.get(field,'')) for field in ('title','artist','album'))
    matches = {}
    for recording in data.get('recordings', []):
        if normalize(recording.get('title', '')) != title:
            continue
        credits = [credit for credit in recording.get('artist-credit', []) if isinstance(credit, dict)]
        names = {normalize(credit.get('name', '')) for credit in credits}
        names.update(normalize(credit.get('artist', {}).get('name', '')) for credit in credits)
        names.add(normalize(''.join(credit.get('name', '') + credit.get('joinphrase', '') for credit in credits)))
        if artist not in names:
            continue
        for release in recording.get('releases', []):
            group = release.get('release-group', {})
            if release.get('status') != 'Official':
                continue
            if album and album not in {normalize(release.get('title', '')), normalize(group.get('title', ''))}:
                continue
            if not album and 'Compilation' in group.get('secondary-types', []):
                continue
            try:
                release_id = str(uuid.UUID(release['id']))
                group_id = str(uuid.UUID(group['id'])) if group.get('id') else None
            except (ValueError, KeyError):
                continue
            rank = (group.get('primary-type') != 'Album', bool(group.get('secondary-types')), release.get('date') or '9999')
            matches[release_id] = (rank, group_id)
    return sorted(matches.items(), key=lambda item: item[1][0])


def fetch_cover(row):
    global _LAST_SEARCH
    with _LOCK:
        cached = chosen_cover(row)
        if cached:
            cached.touch()
            return cached
        keys = ('title', 'artist')
        if not all(normalize(row.get(key, '')) for key in keys):
            return None
        target = cover_path(row)
        CACHE.mkdir(parents=True, exist_ok=True)
        def quote(value):
            return '"' + value.replace('\\', '\\\\').replace('"', '\\"') + '"'
        query = f"recording:{quote(row['title'])} AND artist:{quote(row['artist'])}"
        if row.get('album'):
            query += ' AND release:' + quote(row['album'])
        time.sleep(max(0, 1.1 - (time.monotonic() - _LAST_SEARCH)))
        _LAST_SEARCH = time.monotonic()
        payload = json.loads(request('https://musicbrainz.org/ws/2/recording/?' + urlencode({'query': query, 'fmt': 'json', 'limit': 25}), 2_000_000))
        attempted = set()
        for release, (_, group) in matching_releases(payload, row)[:5]:
            paths = [f'release/{release}']
            if group:
                paths.append(f'release-group/{group}')
            for path in paths:
                if path in attempted:
                    continue
                attempted.add(path)
                try:
                    image = request(f'https://coverartarchive.org/{path}/front-250', 2_000_000)
                    with tempfile.TemporaryDirectory(dir=CACHE) as folder:
                        raw = Path(folder) / 'cover'
                        jpg = raw.with_suffix('.jpg')
                        raw.write_bytes(image)
                        subprocess.run([config.FFMPEG, '-nostdin', '-v', 'error', '-i', str(raw),
                                        '-frames:v', '1', '-vf', 'scale=250:250:force_original_aspect_ratio=decrease',
                                        str(jpg)], check=True, capture_output=True, timeout=10)
                        jpg.replace(target)
                except (OSError, subprocess.SubprocessError, ValueError):
                    continue
                total = target.stat().st_size
                for old in sorted((file for file in CACHE.glob('*.jpg') if file != target),
                                  key=lambda file: file.stat().st_mtime, reverse=True):
                    size = old.stat().st_size
                    if total + size > LIMIT:
                        old.unlink(missing_ok=True)
                    else:
                        total += size
                return target
        return None
