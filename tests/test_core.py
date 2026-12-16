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

def test_cover_matching_and_off(monkeypatch):
    import artwork
    release={'id':'76df3287-6cda-33eb-8e9a-044b5e15ffdd','title':'Album','status':'Official','release-group':{'primary-type':'Album'}}
    record={'title':'Song','artist-credit':[{'artist':{'name':'Artist'}}],'releases':[release]}
    row={'title':'Song','artist':'Artist','album':''}
    assert artwork.releases({'recordings':[record]},row)==[release]
    assert not artwork.releases({'recordings':[record]},dict(row,artist='Wrong Artist'))
    assert not artwork.releases({'recordings':[record]},dict(row,album='Wrong Album'))
    monkeypatch.setattr(artwork,'request',lambda *args:pytest.fail('Off must not access network'))
    assert artwork.match(dict(row,cover_enabled=False)) is None

def test_remove_art_all(monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM','offscreen')
    from PySide6.QtWidgets import QApplication
    from qt_app import Window
    application=QApplication.instance() or QApplication([])
    window=Window();assert all(c.cover.isChecked() for c in window.cards)
    window.remove_all_art();assert all(not c.cover.isChecked() and c.row['cover_enabled'] is False for c in window.cards)
    assert window.art_toggle.text()=='Turn all cover art on'
    window.remove_all_art();assert all(c.cover.isChecked() for c in window.cards)
    assert window.art_toggle.text()=='Turn all cover art off'
    window.close()

@pytest.mark.parametrize('extension',['mp3','m4a','flac'])
def test_embedded_cover(tmp_path,monkeypatch,extension):
    import shutil,subprocess
    ffmpeg=shutil.which('ffmpeg');probe=shutil.which('ffprobe')
    if not ffmpeg or not probe:pytest.skip('FFmpeg required')
    monkeypatch.setattr(app,'FFMPEG',ffmpeg)
    image=tmp_path/'cover.jpg';source=tmp_path/'source.webm';out=tmp_path/('out.'+extension)
    subprocess.run([ffmpeg,'-v','error','-f','lavfi','-i','color=c=blue:s=64x64','-frames:v','1',str(image)],check=True)
    subprocess.run([ffmpeg,'-v','error','-f','lavfi','-i','sine=duration=0.5','-c:a','libopus',str(source)],check=True)
    app.tag(source,out,'Song','Artist',cover=image)
    info=json.loads(subprocess.check_output([probe,'-v','error','-show_streams','-of','json',str(out)]))
    assert any(s.get('disposition',{}).get('attached_pic') for s in info['streams'])

def test_cover_cache_cannot_block_audio(tmp_path,monkeypatch):
    import artwork
    bad=tmp_path/'file';bad.write_text('x');monkeypatch.setattr(artwork.config,'CACHE',bad)
    row={'title':'Song','artist':'Artist'}
    assert artwork.match(row) is None
    assert 'unavailable' in row['cover_status']

def test_corrupt_cover_recovered(tmp_path,monkeypatch):
    import artwork
    monkeypatch.setattr(artwork.config,'CACHE',tmp_path)
    row={'title':'Song','artist':'Artist'};folder=tmp_path/'covers';folder.mkdir()
    target=folder/(artwork.key(row)+'.jpg');target.write_bytes(b'corrupted')
    target.with_suffix('.json').write_text('{bad json')
    calls=[]
    monkeypatch.setattr(artwork,'request',lambda url,*args:(calls.append(url) or b'{"recordings":[]}'))
    assert artwork.match(row) is None
    assert calls and not target.exists()

def test_cover_invalidated_after_edit(tmp_path):
    import artwork
    image=tmp_path/'a.jpg';image.write_bytes(b'\xff\xd8\xfftest\xff\xd9')
    row={'title':'Song','artist':'Artist','cover_path':str(image)};row['cover_key']=artwork.key(row)
    assert artwork.current(row)==image
    row['artist']='Different';assert artwork.current(row) is None

def test_research_preserves_optional_choices(monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM','offscreen')
    from PySide6.QtWidgets import QApplication
    from qt_app import Window
    application=QApplication.instance() or QApplication([]);window=Window()
    window.text.setPlainText('Song - Artist');window.render(app.parse('Song - Artist','title'))
    window.cards[0].format.setCurrentIndex(list(app.FORMATS).index('mp3'))
    window.remove_all_art();captured=[]
    monkeypatch.setattr(app,'search',lambda rows:captured.extend(rows))
    window.task=lambda fn,done:done(fn());window.search()
    assert captured[0]['format']=='mp3' and captured[0]['cover_enabled'] is False
    window.close()
