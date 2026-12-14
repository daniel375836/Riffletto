import sys, pathlib, errno, json, urllib.request, urllib.error
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'desktop'))
import app, companion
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
def test_bridge_requires_key():
    server=companion.start_server()
    try:
        url=f'http://127.0.0.1:{server.server_port}/api/state'
        with pytest.raises(urllib.error.HTTPError) as error:urllib.request.urlopen(url)
        assert error.value.code==401
        request=urllib.request.Request(url,headers={'Authorization':'Bearer '+server.token})
        assert 'rows' in json.load(urllib.request.urlopen(request))
    finally:server.shutdown();server.server_close()
def test_desktop_smoke(monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM','offscreen')
    from PySide6.QtWidgets import QApplication
    from qt_app import Window
    application=QApplication.instance() or QApplication([])
    window=Window();window.render(app.parse('Song - Artist','title'))
    assert window.cards[0].choice.currentIndex()==0
    window.close()
