import sys, pathlib, errno, json, urllib.request, urllib.error
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'desktop'))
import app
import pytest

def test_parse():
    row=app.parse('1. Song — Artist','title')[0]
    assert (row['title'],row['artist'],row['choice'])==('Song','Artist',None)
    with pytest.raises(ValueError):app.parse('invalid','title')
def test_timestamps():
    assert app.timestamp('2:10')==130
    for invalid in ['1:99','-1','nan']:
        with pytest.raises(ValueError):app.timestamp(invalid)
def test_publish(tmp_path,monkeypatch):
    src=tmp_path/'source';dest=tmp_path/'dest';src.write_bytes(b'audio')
    def unsupported(*args):raise OSError(errno.ENOTSUP,'unsupported')
    monkeypatch.setattr(app.os,'link',unsupported)
    app.publish(src,dest);assert dest.read_bytes()==b'audio'
    with pytest.raises(FileExistsError):app.publish(src,dest)
def test_bad_folder_unlocks(tmp_path,monkeypatch):
    path=tmp_path/'file';path.write_text('x');monkeypatch.setattr(app,'MUSIC',path)
    app.STATE['busy']=True;app.download([]);assert not app.STATE['busy']
def test_desktop_smoke(monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM','offscreen')
    from PySide6.QtWidgets import QApplication
    from qt_app import Window
    application=QApplication.instance() or QApplication([])
    window=Window();window.render(app.parse('Song - Artist','title'))
    assert window.cards[0].choice.currentIndex()==0
    window.close()

def test_audio_trim_tag_and_duplicate(tmp_path,monkeypatch):
    import shutil, subprocess
    ffmpeg=shutil.which('ffmpeg');probe=shutil.which('ffprobe')
    if not ffmpeg or not probe:pytest.skip('FFmpeg is required for audio integration checks')
    monkeypatch.setattr(app,'FFMPEG',ffmpeg)
    source=tmp_path/'source.webm';trimmed=tmp_path/'trim.webm';tagged=tmp_path/'tagged.webm'
    subprocess.run([ffmpeg,'-v','error','-f','lavfi','-i','sine=frequency=440:duration=3','-c:a','libopus',str(source)],check=True)
    app.trim(source,trimmed,'0.5','2.0')
    app.tag(trimmed,tagged,'Test Song','Test Artist','Test Album','Rock','2026')
    data=json.loads(subprocess.check_output([probe,'-v','error','-show_format','-of','json',str(tagged)]))
    assert abs(float(data['format']['duration'])-1.5)<.1
    tags={k.lower():v for k,v in data['format']['tags'].items()}
    assert tags['title']=='Test Song' and tags['artist']=='Test Artist'
    assert tags['album']=='Test Album' and tags['genre']=='Rock'
    monkeypatch.setattr(app,'MUSIC',tmp_path)
    target=tmp_path/'Test Song - Test Artist.webm';app.publish(tagged,target)
    assert app.existing('test song','test artist')==target
    with pytest.raises(FileExistsError):app.publish(tagged,target)
    assert source.exists()

def test_manual_rows():
    rows=[app.blank_row() for _ in range(3)]
    rows[1].update(title='  Song  ',artist='Artist')
    assert app.manual_rows(rows)==[rows[1]]
    assert rows[1]['title']=='Song'
    rows[0]['title']='Incomplete'
    with pytest.raises(ValueError):app.manual_rows(rows)

def test_manual_startup_and_add(monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM','offscreen')
    from PySide6.QtWidgets import QApplication
    from qt_app import Window
    application=QApplication.instance() or QApplication([])
    window=Window();assert len(window.cards)==3
    window.cards[0].fields['title'].setText('Song')
    window.cards[0].fields['artist'].setText('Artist')
    assert len(window.cards)==4
    assert sum(not c.fields['title'].text() and not c.fields['artist'].text() for c in window.cards)==3
    assert window.cards[0].fields['title'].text()=='Song'
    captured=[]
    monkeypatch.setattr(app,'search',lambda rows:captured.extend(rows))
    window.task=lambda fn,done:done(fn())
    window.search();assert len(captured)==1 and captured[0]['title']=='Song'
    window.close()

def test_mp3_output_and_format_duplicates(tmp_path,monkeypatch):
    import shutil,subprocess
    ffmpeg=shutil.which('ffmpeg');probe=shutil.which('ffprobe')
    if not ffmpeg or not probe:pytest.skip('FFmpeg required')
    monkeypatch.setattr(app,'FFMPEG',ffmpeg);monkeypatch.setattr(app,'MUSIC',tmp_path)
    source=tmp_path/'Song - Artist.webm';output=tmp_path/'Song - Artist.mp3'
    subprocess.run([ffmpeg,'-v','error','-f','lavfi','-i','sine=duration=1','-c:a','libopus',str(source)],check=True)
    assert app.existing('Song','Artist','mp3') is None
    app.tag(source,output,'Song','Artist')
    data=json.loads(subprocess.check_output([probe,'-v','error','-show_streams','-show_format','-of','json',str(output)]))
    assert data['streams'][0]['codec_name']=='mp3'
    assert data['format']['tags']['artist']=='Artist'
    assert app.existing('Song','Artist')==source
    assert app.existing('Song','Artist','mp3')==output
    with pytest.raises(ValueError):app.existing('Song','Artist','exe')

@pytest.mark.parametrize('extension,codec',[('webm','opus'),('mp3','mp3'),('m4a','aac'),('opus','opus'),('ogg','vorbis'),('flac','flac'),('wav','pcm_s16le')])
def test_all_formats(tmp_path,monkeypatch,extension,codec):
    import shutil,subprocess
    ffmpeg=shutil.which('ffmpeg');probe=shutil.which('ffprobe')
    if not ffmpeg or not probe:pytest.skip('FFmpeg required')
    monkeypatch.setattr(app,'FFMPEG',ffmpeg)
    source=tmp_path/'source.webm';out=tmp_path/('out.'+extension)
    subprocess.run([ffmpeg,'-v','error','-f','lavfi','-i','sine=duration=0.5','-c:a','libopus',str(source)],check=True)
    app.tag(source,out,'Song','Artist','Album','Rock','2026')
    data=json.loads(subprocess.check_output([probe,'-v','error','-show_streams','-show_format','-of','json',str(out)]))
    assert data['streams'][0]['codec_name']==codec
    tags={k.lower():v for section in [data['format'],*data['streams']] for k,v in section.get('tags',{}).items()}
    assert tags['title']=='Song' and tags['artist']=='Artist'







def test_research_preserves_optional_choices(monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM','offscreen')
    from PySide6.QtWidgets import QApplication
    from qt_app import Window
    application=QApplication.instance() or QApplication([]);window=Window()
    window.text.setPlainText('Song - Artist');window.render(app.parse('Song - Artist','title'))
    window.cards[0].format.setCurrentIndex(list(app.FORMATS).index('mp3'))
    captured=[]
    monkeypatch.setattr(app,'search',lambda rows:captured.extend(rows))
    window.task=lambda fn,done:done(fn());window.search()
    assert captured[0]['format']=='mp3'
    window.close()

def test_paste_plus_manual_and_trim_survive(monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM','offscreen')
    from PySide6.QtWidgets import QApplication
    from qt_app import Window
    application=QApplication.instance() or QApplication([]);window=Window()
    window.text.setPlainText('First - Artist');row=app.parse('First - Artist','title')[0];row.update(start='30',end='90')
    window.render([row]);window.cards[1].fields['title'].setText('Second');window.cards[1].fields['artist'].setText('Artist')
    captured=[];monkeypatch.setattr(app,'search',lambda rows:captured.extend(rows));window.task=lambda fn,done:done(fn());window.search()
    assert [r['title'] for r in captured]==['First','Second']
    assert captured[0]['start']=='30' and captured[0]['end']=='90'
    empty=next(c for c in window.cards if not c.fields['title'].text())
    empty.fields['title'].setText('Temporary');empty.fields['title'].clear()
    assert sum(not c.fields['title'].text() and not c.fields['artist'].text() for c in window.cards)==3
    window.close()

def test_zero_byte_is_preserved_not_skipped(tmp_path,monkeypatch):
    monkeypatch.setattr(app,'MUSIC',tmp_path);bad=tmp_path/'Song - Artist.webm';bad.write_bytes(b'')
    assert app.existing('Song','Artist') is None
    assert not bad.exists() and len(list(tmp_path.glob('*.incomplete-*')))==1

def test_corrupt_preview_is_refetched(tmp_path,monkeypatch):
    import audio_cache
    monkeypatch.setattr(audio_cache,'CACHE',tmp_path)
    dest=audio_cache.cached_path('test');dest.write_bytes(b'bad')
    monkeypatch.setattr(app,'valid_audio',lambda p: pathlib.Path(p).exists() and pathlib.Path(p).read_bytes()==b'valid')
    calls=[]
    def fetch(args,timeout):
        calls.append(args);pathlib.Path(args[args.index('-o')+1]).write_bytes(b'valid')
    monkeypatch.setattr(app,'yt',fetch)
    assert audio_cache.fetch_preview('test').read_bytes()==b'valid' and len(calls)==1
    audio_cache.fetch_preview('test');assert len(calls)==1

def test_native_vorbis_fallback(tmp_path,monkeypatch):
    import shutil,subprocess
    ffmpeg=shutil.which('ffmpeg');probe=shutil.which('ffprobe')
    if not ffmpeg or not probe:pytest.skip('FFmpeg required')
    monkeypatch.setattr(app,'FFMPEG',ffmpeg);monkeypatch.setattr(app,'_encoder_checks',{ffmpeg:' A..X.. vorbis native'})
    source=tmp_path/'source.wav';dest=tmp_path/'result.ogg'
    subprocess.run([ffmpeg,'-v','error','-f','lavfi','-i','sine=duration=1',str(source)],check=True)
    app.tag(source,dest,'Song','Artist')
    assert app.valid_audio(dest)

def test_missing_ffmpeg_does_not_quarantine_audio(tmp_path,monkeypatch):
    monkeypatch.setattr(app,'MUSIC',tmp_path);monkeypatch.setattr(app,'FFMPEG',str(tmp_path/'missing-ffmpeg'))
    song=tmp_path/'Song - Artist.webm';song.write_bytes(b'nonempty audio')
    with pytest.raises(RuntimeError,match='Could not verify audio'):app.existing('Song','Artist')
    assert song.exists() and not list(tmp_path.glob('*.incomplete-*'))

def test_command_output_handles_invalid_utf8():
    import sys
    assert '\ufffd' in app.run([sys.executable,'-c',"import sys;sys.stdout.buffer.write(b'\\xff')"])

def test_clearing_last_card_keeps_that_card(monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM','offscreen')
    from PySide6.QtWidgets import QApplication
    from qt_app import Window
    application=QApplication.instance() or QApplication([]);window=Window()
    card=window.cards[-1];card.fields['title'].setText('Temporary');card.fields['title'].clear()
    assert card in window.cards and len(window.cards)==3
    window.close()

def test_failed_search_discards_stale_candidates(monkeypatch):
    row=app.blank_row();row.update(title='Song',artist='Artist',candidates=[{'url':'old'}],choice=0)
    def fail(*args):raise RuntimeError('Offline')
    monkeypatch.setattr(app,'yt',fail);app.search([row])
    assert row['candidates']==[] and row['choice'] is None and row['error']=='Offline'
    monkeypatch.setattr(app,'yt',lambda *args:'{"entries": []}');app.search([row])
    assert row['error']=='' and row['status']=='No matches'

def test_repeated_search_uses_edited_card_title(monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM','offscreen')
    from PySide6.QtWidgets import QApplication
    from qt_app import Window
    application=QApplication.instance() or QApplication([]);window=Window()
    captured=[];monkeypatch.setattr(app,'search',lambda rows:captured.extend(rows));window.task=lambda fn,done:done(fn())
    window.text.setPlainText('Original - Artist');window.search();captured.clear()
    window.cards[0].fields['title'].setText('Corrected');window.search()
    assert [r['title'] for r in captured]==['Corrected']
    window.close()

def test_artwork_cache_rejects_invalid_file(tmp_path,monkeypatch):
    import artwork
    monkeypatch.setattr(artwork,'CACHE',tmp_path)
    candidate={'id':'A_b-0123456'}
    path=artwork.cover_path(candidate);path.write_bytes(b'not a jpeg'*300)
    assert artwork.chosen_cover({'choice':0,'candidates':[candidate]}) is None
    assert not artwork.valid_jpeg(path)
    with pytest.raises(ValueError):artwork.cover_path({'id':'../../unsafe'})

def test_artwork_embedded_in_mp3(tmp_path,monkeypatch):
    import artwork,shutil,subprocess
    ffmpeg=shutil.which('ffmpeg');probe=shutil.which('ffprobe')
    if not ffmpeg or not probe:pytest.skip('FFmpeg required')
    monkeypatch.setattr(app,'FFMPEG',ffmpeg);monkeypatch.setattr(app,'MUSIC',tmp_path);monkeypatch.setattr(app.config,'DATA',tmp_path)
    cover=tmp_path/'cover.jpg'
    subprocess.run([ffmpeg,'-v','error','-f','lavfi','-i','color=c=blue:s=120x120:d=1','-frames:v','1',str(cover)],check=True)
    monkeypatch.setattr(artwork,'fetch_cover',lambda candidate:cover)
    monkeypatch.setattr(artwork,'chosen_cover',lambda row:cover)
    def yt(args,timeout):
        output=pathlib.Path(args[args.index('-o')+1].replace('%(ext)s','webm'))
        subprocess.run([ffmpeg,'-v','error','-f','lavfi','-i','sine=duration=1','-c:a','libopus',str(output)],check=True)
    monkeypatch.setattr(app,'yt',yt)
    row=dict(app.blank_row(),title='Test',artist='Artist',format='mp3',candidates=[{'id':'A_b-0123456','url':'https://www.youtube.com/watch?v=A_b-0123456'}],choice=0)
    app.download([row]);assert row['status']=='Complete',row.get('error')
    output=tmp_path/'Test - Artist.mp3'
    data=json.loads(subprocess.check_output([probe,'-v','error','-show_streams','-of','json',str(output)]))
    assert any(stream.get('disposition',{}).get('attached_pic') for stream in data['streams'])
    assert (tmp_path/'Test - Artist.jpg').exists()

def test_artwork_scans_each_song_without_selecting_downloads(tmp_path, monkeypatch):
    import artwork
    import qt_app
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QApplication

    monkeypatch.setenv('QT_QPA_PLATFORM', 'offscreen')
    monkeypatch.setattr(artwork, 'CACHE', tmp_path)
    application = QApplication.instance() or QApplication([])
    window = qt_app.Window()
    candidates = [
        {'id': str(index).zfill(11), 'title': f'Song {index}', 'channel': 'Artist'}
        for index in range(2)
    ]
    rows = [
        dict(app.blank_row(), title=candidate['title'], artist='Artist', candidates=[candidate])
        for candidate in candidates
    ]
    window.render(rows)
    monkeypatch.setattr(window, 'task', lambda work, done: done(work()))

    def fetch(candidate):
        image = QImage(100, 100, QImage.Format_RGB32)
        image.fill(0xFFFF0000 if candidate == candidates[0] else 0xFF00FF00)
        target = artwork.cover_path(candidate)
        assert image.save(str(target))
        return target

    monkeypatch.setattr(qt_app, 'fetch_cover', fetch)
    window.scan_artwork()
    cards = window.cards[:2]
    assert all(card.choice.currentIndex() == 0 for card in cards)
    previews = [card.cover.pixmap().toImage() for card in cards]
    assert all(not image.isNull() for image in previews)
    assert previews[0].pixel(10, 10) != previews[1].pixel(10, 10)
    window.close()

def test_missing_high_quality_thumbnail_falls_back_for_same_recording(tmp_path, monkeypatch):
    from io import BytesIO
    from urllib.error import HTTPError
    import artwork

    monkeypatch.setattr(artwork, 'CACHE', tmp_path)
    calls = []
    thumbnail = b'\xff\xd8\xff' + b'x' * 128 + b'\xff\xd9'

    def request(url, timeout):
        calls.append(url.full_url)
        if url.full_url.endswith('/hqdefault.jpg'):
            raise HTTPError(url.full_url, 404, 'Missing', {}, None)
        return BytesIO(thumbnail)

    monkeypatch.setattr(artwork.urllib.request, 'urlopen', request)
    assert artwork.fetch_cover({'id': 'AAAAAAAAAAA'}).read_bytes() == thumbnail
    assert [url.rsplit('/', 2)[-2:] for url in calls] == [
        ['AAAAAAAAAAA', 'hqdefault.jpg'], ['AAAAAAAAAAA', 'mqdefault.jpg'],
    ]
