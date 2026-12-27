"""Native Qt desktop interface for macOS, Windows and Linux."""
import array, json, subprocess, sys, threading
from pathlib import Path
from PySide6.QtCore import Qt, QTimer, QUrl, Signal, QObject, QRunnable, QThreadPool
from PySide6.QtGui import QColor, QPainter, QPen, QDesktopServices, QIcon, QPixmap, QShortcut
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QPlainTextEdit, QComboBox, QLineEdit, QScrollArea, QSplitter,
    QProgressBar, QFileDialog, QMessageBox, QDialog, QDialogButtonBox, QFormLayout, QDoubleSpinBox,
    QGroupBox, QInputDialog)
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
import app
import runtime_config as config
from audio_cache import find_local, fetch_preview
from artwork import fetch_cover, chosen_cover

class Signals(QObject):
    finished=Signal(object);failed=Signal(str)
class Work(QRunnable):
    def __init__(self,fn,done,failed):
        super().__init__(); self.fn=fn;self.signals=Signals()
        self.signals.finished.connect(done);self.signals.failed.connect(failed)
    def run(self):
        try:self.signals.finished.emit(self.fn())
        except Exception as error:self.signals.failed.emit(str(error))

def button(text,callback):
    widget=QPushButton(text);widget.clicked.connect(callback);return widget

def clock(seconds):
    return f'{int(seconds)//60}:{int(seconds)%60:02d}'

class Waveform(QWidget):
    changed=Signal(float,float);seek=Signal(float)
    def __init__(self):
        super().__init__();self.setMinimumHeight(150)
        self.duration=1.;self.start=0.;self.end=1.;self.position=0.;self.peaks=[];self.dragging=None
    def paintEvent(self,event):
        painter=QPainter(self);w=self.width();h=self.height()
        painter.fillRect(self.rect(),QColor('#171d28'))
        left=self.start/self.duration*w;right=self.end/self.duration*w
        painter.fillRect(int(left),0,int(right-left),h,QColor('#244d49'))
        painter.setPen(QPen(QColor('#82eac9'),1))
        for i,value in enumerate(self.peaks):
            x=i*w/max(1,len(self.peaks)-1);painter.drawLine(int(x),int(h/2-value*h*.42),int(x),int(h/2+value*h*.42))
        painter.setPen(QPen(QColor('#82eac9'),7));painter.drawLine(int(left+3),0,int(left+3),h);painter.drawLine(int(right-3),0,int(right-3),h)
        painter.setPen(QPen(QColor('white'),2));x=self.position/self.duration*w;painter.drawLine(int(x),0,int(x),h)
    def mousePressEvent(self,event):
        x=event.position().x();left=self.start/self.duration*self.width();right=self.end/self.duration*self.width()
        self.dragging='start' if abs(x-left)<16 else ('end' if abs(x-right)<16 else None)
        if not self.dragging:self.seek.emit(max(0,min(self.duration,x/self.width()*self.duration)))
    def mouseMoveEvent(self,event):
        if not self.dragging:return
        value=max(0,min(self.duration,event.position().x()/self.width()*self.duration))
        if self.dragging=='start':self.start=min(value,self.end-.1)
        else:self.end=max(value,self.start+.1)
        self.changed.emit(self.start,self.end);self.update()
    def mouseReleaseEvent(self,event):self.dragging=None

def analyze(path):
    duration=float(subprocess.check_output([config.FFPROBE,'-v','error','-show_entries','format=duration','-of','default=nw=1:nk=1',str(path)],timeout=30))
    raw=subprocess.check_output([config.FFMPEG,'-nostdin','-v','error','-i',str(path),'-map','0:a:0','-ac','1','-ar','8000','-f','f32le','-'],timeout=120)
    samples=array.array('f');samples.frombytes(raw)
    if sys.byteorder!='little':samples.byteswap()
    step=max(1,len(samples)//800);peaks=[max(abs(v) for v in samples[i:i+step]) for i in range(0,len(samples),step)]
    scale=max(peaks,default=1) or 1
    return duration,[v/scale for v in peaks]

class TrimDialog(QDialog):
    def __init__(self,path,row=None,parent=None):
        super().__init__(parent);self.setWindowTitle('Listen / trim · '+Path(path).stem);self.resize(820,390)
        self.row=row;self.path=path;self.ready=False;self.alive=True
        layout=QVBoxLayout(self);self.wave=Waveform();layout.addWidget(self.wave)
        self.note=QLabel('Preparing waveform…');layout.addWidget(self.note)
        controls=QHBoxLayout();layout.addLayout(controls)
        self.play=button('▶ Play selection',self.toggle);controls.addWidget(self.play);self.play.setEnabled(False)
        self.start=QDoubleSpinBox();self.end=QDoubleSpinBox()
        for label,spin in [('Start (seconds)',self.start),('End (seconds)',self.end)]:
            spin.setDecimals(1);spin.setSingleStep(.1);controls.addWidget(QLabel(label));controls.addWidget(spin)
        controls.addWidget(button('Reset',lambda:self.set_range(0,self.wave.duration)))
        self.player=QMediaPlayer(self);self.audio=QAudioOutput(self);self.player.setAudioOutput(self.audio);self.audio.setVolume(.8)
        self.player.setSource(QUrl.fromLocalFile(str(path)))
        self.player.positionChanged.connect(self.position)
        self.player.errorOccurred.connect(lambda *args:self.note.setText(self.player.errorString()))
        self.wave.seek.connect(lambda seconds:self.player.setPosition(int(seconds*1000)))
        self.wave.changed.connect(self.set_range)
        self.start.valueChanged.connect(lambda v:self.set_range(min(v,self.end.value()-.1),self.end.value()))
        self.end.valueChanged.connect(lambda v:self.set_range(self.start.value(),max(v,self.start.value()+.1)))
        actions=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel);layout.addWidget(actions)
        self.ok=actions.button(QDialogButtonBox.Ok);self.ok.setText('Use trim' if row is not None else 'Save edited copy');self.ok.setEnabled(False)
        actions.accepted.connect(self.save);actions.rejected.connect(self.reject)
        QThreadPool.globalInstance().start(Work(lambda:analyze(path),self.loaded,lambda error:self.note.setText(error)))
    def loaded(self,result):
        if not self.alive:return
        duration,peaks=result;self.wave.duration=duration;self.wave.peaks=peaks
        self.start.setRange(0,max(0,duration-.1));self.end.setRange(.1,duration)
        start=app.timestamp((self.row or {}).get('start','')) or 0
        end=app.timestamp((self.row or {}).get('end','')) or duration
        self.ready=True;self.set_range(start,end);self.play.setEnabled(True);self.ok.setEnabled(True)
    def set_range(self,start,end):
        if not self.ready:return
        start=max(0,min(start,self.wave.duration-.1));end=min(self.wave.duration,max(start+.1,end))
        self.wave.start=start;self.wave.end=end
        for spin,value in [(self.start,start),(self.end,end)]:spin.blockSignals(True);spin.setValue(value);spin.blockSignals(False)
        self.wave.update();self.note.setText(f'Keep {clock(start)} – {clock(end)} · {end-start:.1f} seconds. Drag the mint handles.')
    def position(self,ms):
        self.wave.position=ms/1000;self.wave.update()
        if self.ready and ms/1000>=self.wave.end and self.player.playbackState()==QMediaPlayer.PlayingState:
            self.player.pause();self.play.setText('▶ Play selection')
    def toggle(self):
        if self.player.playbackState()==QMediaPlayer.PlayingState:self.player.pause();self.play.setText('▶ Play selection')
        else:
            if not self.wave.start<=self.player.position()/1000<self.wave.end:self.player.setPosition(int(self.wave.start*1000))
            self.player.play();self.play.setText('Ⅱ Pause')
    def save(self):
        if self.row is not None:self.row.update(start=str(self.wave.start),end=str(self.wave.end))
        self.accept()
    def done(self,result):
        self.alive=False;self.player.stop();super().done(result)

class SongCard(QGroupBox):
    def __init__(self,row,window):
        super().__init__();self.row=row;self.window=window;layout=QVBoxLayout(self)
        self.setTitle('SONG');form=QFormLayout();layout.addLayout(form);self.fields={}
        for key,label in [('title','Song title'),('artist','Artist')]:
            entry=QLineEdit(row.get(key,''));form.addRow(label,entry);self.fields[key]=entry
        self.optional=QGroupBox('Optional details · Album, Genre, Year, File type, Artwork');self.optional.setCheckable(True);self.optional.setChecked(False)
        details=QWidget();details_form=QFormLayout(details)
        for key in ['album','genre','year']:
            entry=QLineEdit(row.get(key,''));details_form.addRow(key.title(),entry);self.fields[key]=entry
        self.format=QComboBox();self.format.addItems(list(app.FORMATS.values()));self.format.setCurrentIndex(list(app.FORMATS).index(row.get('format','webm')) if row.get('format','webm') in app.FORMATS else 0);details_form.addRow('File type',self.format)
        self.format.currentIndexChanged.connect(lambda index:row.update(format=list(app.FORMATS)[index]))
        from PySide6.QtWidgets import QCheckBox
        self.artwork_toggle=QCheckBox('Save recording artwork');self.artwork_toggle.setChecked(row.get('artwork',True));details_form.addRow('Artwork',self.artwork_toggle)
        self.artwork_toggle.toggled.connect(lambda enabled:row.update(artwork=enabled))
        box=QVBoxLayout(self.optional);box.addWidget(details);details.hide();self.optional.toggled.connect(details.setVisible);layout.addWidget(self.optional)
        self.choice=QComboBox();self.choice.addItem('Don’t Download')
        for candidate in row['candidates']:
            self.choice.addItem(f"{candidate['title']} · {candidate['channel']} · {clock(candidate.get('duration') or 0)}")
        self.choice.setCurrentIndex((row['choice']+1) if row['choice'] is not None else 0)
        form.addRow('Recording to download',self.choice)
        self.cover=QLabel('Artwork preview appears here after a scan');self.cover.setObjectName('coverPreview');self.cover.setMinimumHeight(100);self.cover.setAlignment(Qt.AlignCenter);self.cover.setToolTip('Shows the chosen recording or the first match');layout.addWidget(self.cover)
        self.choice.currentIndexChanged.connect(lambda _:self.refresh_cover())
        self.refresh_cover()
        actions=QHBoxLayout();actions.addWidget(button('Listen / trim',lambda:window.preview(self)));actions.addWidget(button('Download song',lambda:window.download([self])));layout.addLayout(actions)
        self.status=QLabel(row.get('status',''));self.status.setWordWrap(True);layout.addWidget(self.status)
        for key in ('title','artist'):self.fields[key].textChanged.connect(window.ensure_blank_cards)
    def refresh_cover(self):
        choice=self.choice.currentIndex()-1
        path=chosen_cover(dict(self.row,choice=max(choice,0)))
        marker=(choice,str(path) if path else '')
        if getattr(self,'_cover_marker',None)==marker:return
        self._cover_marker=marker
        pixmap=QPixmap(str(path)) if path else QPixmap()
        if pixmap.isNull():self.cover.setPixmap(QPixmap());self.cover.setText('Artwork preview appears here after a scan')
        else:self.cover.setText('');self.cover.setPixmap(pixmap.scaled(104,104,Qt.KeepAspectRatio,Qt.SmoothTransformation))
    def sync(self):
        for key,entry in self.fields.items():self.row[key]=entry.text().strip()
        if not self.row['title'] or not self.row['artist']:raise ValueError('Song title and artist are required.')
        year=self.row['year']
        if year and (len(year)!=4 or not year.isascii() or not year.isdigit()):raise ValueError('Year must be four digits or blank.')
        self.row['choice']=self.choice.currentIndex()-1 if self.choice.currentIndex() else None

class Window(QMainWindow):
    def __init__(self):
        super().__init__();self.setWindowTitle('Riffletto');self.resize(1200,800);self.cards=[];self.log_cursor=0;self.pending=False
        QShortcut('F11',self,activated=self.toggle_fullscreen)
        QShortcut('Escape',self,activated=self.exit_fullscreen)
        self.setWindowIcon(QIcon(str(config.ROOT/'assets/riffletto.svg')))
        root=QWidget();self.setCentralWidget(root);outer=QVBoxLayout(root)
        header=QHBoxLayout();self.heading=QLabel('♫  Riffletto');header.addWidget(self.heading);header.addStretch()
        self.theme_button=button('☀',self.toggle_theme);header.addWidget(self.theme_button);outer.addLayout(header)
        split=QSplitter();outer.addWidget(split)
        scroll=QScrollArea();scroll.setWidgetResizable(True);split.addWidget(scroll)
        self.left=QWidget();scroll.setWidget(self.left);left=QVBoxLayout(self.left)
        line=QHBoxLayout();self.order=QComboBox();self.order.addItems(['Song - Artist','Artist - Song']);line.addWidget(self.order)
        line.addWidget(button('Import Spotify playlist',self.spotify));left.addLayout(line)
        left.addWidget(QLabel('Paste song list · optional'))
        self.text=QPlainTextEdit();self.text.setPlaceholderText('One song per line, for example:\n505 - Arctic Monkeys');self.text.setMaximumHeight(190);left.addWidget(self.text)
        actions=QHBoxLayout()
        for label,action in [('Find Recordings All',self.search),('Download all',lambda:self.download(self.cards)),('Select First Matches All',self.first)]:
            control=button(label,action)
            if label=='Find Recordings All':control.setObjectName('primaryAction')
            actions.addWidget(control)
        left.addLayout(actions)
        left.addWidget(button('Scan artwork',self.scan_artwork))
        tools=QHBoxLayout()
        for label,action in [('Trim a saved song',self.trim_saved),('Music folder',self.open_folder),('Save location…',self.folder)]:tools.addWidget(button(label,action))
        left.addLayout(tools)
        self.songs=QVBoxLayout();left.addLayout(self.songs);left.addStretch()
        right=QWidget();activity=QVBoxLayout(right);activity.addWidget(QLabel('Activity'))
        self.log=QPlainTextEdit();self.log.setReadOnly(True);self.log.setMaximumBlockCount(2000);activity.addWidget(self.log)
        self.status=QLabel('Ready');self.status.setWordWrap(True);activity.addWidget(self.status)
        activity.addWidget(QLabel('Finding recordings'));self.search_progress=QProgressBar();activity.addWidget(self.search_progress);self.search_stats=QLabel('Ready');activity.addWidget(self.search_stats)
        self.progress=QProgressBar();activity.addWidget(QLabel('Audio downloads'));activity.addWidget(self.progress);self.stats=QLabel();activity.addWidget(self.stats)
        activity.addWidget(QLabel('Artwork scanning'));self.artwork_progress=QProgressBar();activity.addWidget(self.artwork_progress);self.artwork_status=QLabel('Ready');activity.addWidget(self.artwork_status);split.addWidget(right);split.setSizes([800,400])
        self.theme=config.settings().get('theme','dark');self.apply_theme()
        self.timer=QTimer(self);self.timer.timeout.connect(self.poll);self.timer.start(250)
        self.render([app.blank_row() for _ in range(3)])
        missing=config.missing_dependencies()
        if missing:app.log('Setup needed: '+', '.join(missing)+'. See README installation instructions.')
    def error(self,message):QMessageBox.warning(self,'Riffletto',message)
    def task(self,fn,done=lambda value:None):
        if self.pending or app.STATE['busy']:self.error('Wait for the current operation to finish.');return
        self.pending=True;app.STATE['busy']=True;self.left.setEnabled(False)
        def finished(value):
            self.pending=False;app.STATE['busy']=False;self.left.setEnabled(True);done(value)
        def failed(message):
            self.pending=False;app.STATE['busy']=False;self.left.setEnabled(True);self.error(message)
        QThreadPool.globalInstance().start(Work(fn,finished,failed))
    def render(self,rows):
        while self.songs.count():self.songs.takeAt(0).widget().deleteLater()
        self.cards=[SongCard(row,self) for row in rows]
        for index,card in enumerate(self.cards,1):card.setTitle(f'SONG {index:02d}');self.songs.addWidget(card)
        self.ensure_blank_cards()
    def search(self):
        try:
            search_input=(self.text.toPlainText().strip(),self.order.currentIndex())
            if search_input[0] and search_input!=getattr(self,'last_search_input',None):
                rows=app.parse(self.text.toPlainText(),'title' if self.order.currentIndex()==0 else 'artist')
                # Preserve user choices when searching the same pasted list again.
                from collections import defaultdict,deque
                saved=defaultdict(deque)
                for card in self.cards:
                    values={k:e.text().strip() for k,e in card.fields.items()}
                    saved[(values['title'],values['artist'])].append(dict(card.row,**values))
                for row in rows:
                    matches=saved[(row['title'],row['artist'])]
                    if matches:
                        old=matches.popleft()
                        for key in ('album','genre','year','format','start','end','artwork'):
                            if key in old:row[key]=old[key]
                for remaining in saved.values():
                    rows.extend(app.manual_rows(list(remaining)) if any(r['title'] or r['artist'] for r in remaining) else [])
            else:
                rows=[]
                for card in self.cards:
                    card.row.update({key:entry.text().strip() for key,entry in card.fields.items()})
                    rows.append(card.row)
                rows=app.manual_rows(rows)
        except ValueError as e:self.error(str(e));return
        self.last_search_input=search_input
        self.task(lambda:(app.search(rows),rows)[1],lambda rows:self.render(rows) if rows is not None else None)
    def ensure_blank_cards(self,*_):
        empty=[c for c in self.cards if not c.fields['title'].text().strip() and not c.fields['artist'].text().strip()]
        # Remove trailing unused cards so the edited card keeps its focus.
        active=self.sender()
        removable=[c for c in reversed(empty) if active not in c.fields.values()]
        for card in removable[:max(0,len(empty)-3)]:
            self.cards.remove(card);self.songs.removeWidget(card);card.deleteLater()
        missing=3-sum(not c.fields['title'].text().strip() and not c.fields['artist'].text().strip() for c in self.cards)
        for _ in range(max(0,missing)):self.add_song()
        for index,card in enumerate(self.cards,1):card.setTitle(f'SONG {index:02d}')
    def add_song(self):
        card=SongCard(app.blank_row(),self);self.cards.append(card);card.setTitle(f'SONG {len(self.cards):02d}');self.songs.addWidget(card)
    def scan_artwork(self):
        if self.pending or app.STATE['busy']:
            return
        selected = [card.row['candidates'][max(card.choice.currentIndex()-1,0)]
                    for card in self.cards if card.row['candidates']]
        if not selected:
            self.error('Find recordings before scanning artwork.')
            return
        self.artwork_progress.setRange(0, len(selected))
        self.artwork_progress.setValue(0)
        self.artwork_done = self.artwork_missing = 0
        self.artwork_total = len(selected)
        self.artwork_status.setText('Scanning artwork…')

        def work():
            results = {}
            for candidate in selected:
                key = candidate['id']
                if key not in results:
                    try:
                        fetch_cover(candidate)
                        results[key] = True
                    except Exception as error:
                        results[key] = False
                        app.log('Artwork unavailable: '+str(error))
                self.artwork_missing += not results[key]
                self.artwork_done += 1

        def done(_):
            for card in self.cards:
                card.refresh_cover()

        self.task(work, done)

    def first(self):
        for card in self.cards:
            if card.choice.count()>1:card.choice.setCurrentIndex(1)
    def download(self,cards):
        try:
            for card in cards:
                if card.choice.currentIndex()>0:card.sync()
        except ValueError as e:self.error(str(e));return
        rows=[card.row for card in cards if card.choice.currentIndex()>0]
        if not rows:self.error('Choose at least one recording.');return
        self.task(lambda:app.download(rows))
    def spotify(self):
        text,ok=QInputDialog.getText(self,'Import Spotify','Public playlist URL')
        if not ok:return
        from spotify_import import import_playlist
        def done(result):
            if result:
                rows,note=result;self.order.setCurrentIndex(0);self.text.setPlainText('\n'.join(r['title']+' - '+r['artist'] for r in rows));app.log(note)
        self.task(lambda:import_playlist(text),done)
    def preview(self,card):
        try:card.sync()
        except ValueError as e:self.error(str(e));return
        row=card.row
        def resolve():
            if row['choice'] is not None:
                return fetch_preview(row['candidates'][row['choice']]['url'])
            path=find_local(row['title'],row['artist'],row.get('file'))
            if not path:raise ValueError('Choose a recording first, or open a saved song.')
            return path
        self.task(resolve,lambda path:TrimDialog(path,row,self).exec() if path else None)
    def trim_saved(self):
        name,_=QFileDialog.getOpenFileName(self,'Choose a song',str(app.MUSIC),'Audio (*.webm *.opus *.ogg *.mp3 *.m4a *.flac *.wav *.aac *.mp4)')
        if not name:return
        dialog=TrimDialog(Path(name),parent=self)
        if dialog.exec()==QDialog.Accepted:self.task(lambda:app.edit_existing(Path(name),str(dialog.wave.start),str(dialog.wave.end)))
    def folder(self):
        name=QFileDialog.getExistingDirectory(self,'Save music to',str(app.MUSIC))
        if name:
            try:app.MUSIC=config.save_folder(name)
            except OSError as e:self.error(str(e))
    def open_folder(self):
        try:app.MUSIC.mkdir(parents=True,exist_ok=True);QDesktopServices.openUrl(QUrl.fromLocalFile(str(app.MUSIC)))
        except OSError as e:self.error(str(e))
    def poll(self):
        for sequence,text in list(app.LOG):
            if sequence>self.log_cursor:self.log.appendPlainText(text);self.log_cursor=sequence
        if getattr(self,'artwork_total',0):
            self.artwork_progress.setValue(self.artwork_done);self.artwork_status.setText(f'{self.artwork_done}/{self.artwork_total} scanned · {self.artwork_missing} unavailable')
        cover_change=(getattr(self,'artwork_done',0),app.STATE['progress']['processed'])
        if cover_change!=getattr(self,'_last_cover_change',None):
            self._last_cover_change=cover_change
            for card in self.cards:
                if card.row['candidates']:card.refresh_cover()
        search=app.STATE.get('search_progress',{});found=search.get('done',0);count=search.get('total',0)
        self.search_progress.setValue(int(found*100/count) if count else 0);self.search_stats.setText(f'{found}/{count} checked' if count else 'Ready')
        self.status.setText(app.STATE['message']);p=app.STATE['progress'];total=p['total'];processed=p['processed']
        percent=min(100,int((processed+p['current_fraction'])*100/total)) if total else 0
        self.progress.setValue(percent);self.stats.setText(f"{p['done']}/{total} downloaded · {percent}%\n{(p['received_bytes']+p['current_bytes'])/1e6:.1f} MB · {p['speed']/1e6:.2f} MB/s\n{p['skipped']} existing · {p['failed']} failed")
        self.left.setEnabled(not self.pending and not app.STATE['busy'])
        for card in self.cards:card.status.setText(card.row.get('status','')+(' · '+card.row['error'] if card.row.get('error') else ''))
    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.exit_fullscreen()
        else:
            self.was_maximized = self.isMaximized()
            self.showFullScreen()

    def exit_fullscreen(self):
        if self.isFullScreen():
            if getattr(self,'was_maximized',False):
                self.showMaximized()
            else:
                self.showNormal()

    def toggle_theme(self):self.theme='light' if self.theme=='dark' else 'dark';config.save_setting('theme',self.theme);self.apply_theme()
    def apply_theme(self):
        dark=self.theme=='dark';self.heading.setStyleSheet('font-size:28px;font-weight:700')
        bg,card,fg,edge=('#000000','#252d3b','#f3f6fa','#4c5b70') if dark else ('#edf1f6','#ffffff','#172638','#64758b')
        self.theme_button.setText('☀' if dark else '☾');self.theme_button.setToolTip('Switch to light mode' if dark else 'Switch to dark mode')
        self.setStyleSheet(f'''QWidget {{background:{bg};color:{fg};font-size:13px;}} QGroupBox,QPlainTextEdit,QLineEdit,QComboBox,QDoubleSpinBox {{background:{card};border:1px solid {edge};border-radius:8px;padding:8px;}} QGroupBox {{margin-top:10px;}} QPushButton {{background:{card};border:1px solid {edge};border-radius:10px;padding:10px;}} QPushButton:hover {{border-color:#37aa8a;}} QPushButton#primaryAction {{background:#80edc5;color:#11151b;border:0;font-weight:700;}} QPushButton#primaryAction:hover {{background:#a2f4d8;}} QPushButton:disabled {{color:#8290a0;}} QProgressBar {{border:1px solid {edge};border-radius:8px;text-align:center;min-height:28px;}} QProgressBar::chunk {{background:#37aa8a;border-radius:8px;}} QScrollArea {{border:0;}} QLabel#coverPreview {{background:{card};border:1px solid {edge};border-radius:10px;color:#9ab4bd;}}''')
        if not dark:
            self.setStyleSheet(self.styleSheet()+"""
QPushButton,QComboBox {background:#dce6f2;color:#172638;border:1px solid #64758b;}
QPushButton:hover {background:#c4d7ed;border:1px solid #304e73;}
QPushButton:pressed {background:#adc8e7;}
QPushButton:disabled {background:#e5e9ef;color:#576577;border-color:#9aa6b5;}
QLineEdit:focus,QPlainTextEdit:focus {border:2px solid #16785f;}
QGroupBox::title {color:#172638;} QPushButton#primaryAction {background:#147a61;color:white;} QPushButton#primaryAction:hover {background:#0b604b;}
QComboBox QAbstractItemView {background:white;color:#172638;selection-background-color:#c4d7ed;selection-color:#172638;}
""")
    def closeEvent(self,event):
        if self.pending or app.STATE['busy']:
            self.error('Wait for the current operation to finish before closing.');event.ignore();return
        super().closeEvent(event)

def main():
    application=QApplication(sys.argv);application.setApplicationName('Riffletto');application.setOrganizationName('Riffletto')
    window=Window();window.showMaximized();sys.exit(application.exec())
