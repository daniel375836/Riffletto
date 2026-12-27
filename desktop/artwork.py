"""Artwork tied to a selected YouTube recording, never a guessed album."""
import os
import tempfile
import urllib.request
from pathlib import Path
import runtime_config as config

CACHE = config.CACHE / 'artwork'
LIMIT = 25 * 1024 * 1024

def cover_path(candidate):
    video_id = candidate.get('id', '')
    if len(video_id) != 11 or any(c not in 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-' for c in video_id):
        raise ValueError('Invalid recording ID for artwork.')
    return CACHE / (video_id + '.jpg')

def valid_jpeg(path):
    try:
        path = Path(path)
        if not 100 < path.stat().st_size < 2_000_000:return False
        with path.open('rb') as image:
            first = image.read(3)
            image.seek(-2, 2)
            return first == b'\xff\xd8\xff' and image.read(2) == b'\xff\xd9'
    except OSError:return False

def fetch_cover(candidate):
    target = cover_path(candidate)
    if valid_jpeg(target):
        os.utime(target, None)
        return target
    CACHE.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request('https://i.ytimg.com/vi/' + candidate['id'] + '/hqdefault.jpg', headers={'User-Agent': 'Riffletto/1.0'})
    with urllib.request.urlopen(request, timeout=12) as response:
        data = response.read(2_000_001)
    if not 100 < len(data) < 2_000_000 or not data.startswith(b'\xff\xd8\xff') or not data.endswith(b'\xff\xd9'):
        raise ValueError('Recording artwork was unavailable or invalid.')
    with tempfile.NamedTemporaryFile(dir=CACHE, suffix='.jpg', delete=False) as temporary:
        temporary.write(data)
        temporary_name = temporary.name
    try:
        os.replace(temporary_name, target)
        total=target.stat().st_size
        for old in sorted((item for item in CACHE.glob('*.jpg') if item != target),key=lambda item:item.stat().st_mtime,reverse=True):
            total+=old.stat().st_size
            if total>LIMIT:old.unlink(missing_ok=True)
    finally:
        Path(temporary_name).unlink(missing_ok=True)
    return target

def chosen_cover(row):
    choice = row.get('choice')
    if choice is None or choice < 0 or choice >= len(row.get('candidates', [])):
        return None
    path = cover_path(row['candidates'][choice])
    return path if valid_jpeg(path) else None
