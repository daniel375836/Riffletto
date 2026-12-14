"""Local-first audio preview and waveform trimming."""
import threading,subprocess,array,math
from pathlib import Path
import gi
gi.require_version('Gtk','3.0');gi.require_version('Gst','1.0')
from gi.repository import Gtk,GLib,Gst
from trim_timeline import TrimTimeline
from audio_cache import fetch_preview
import app
Gst.init(None)
def clock(seconds):
 seconds=max(0,int(seconds));return f'{seconds//60}:{seconds%60:02}'
def precise(seconds):
 tenths=round(max(0,seconds)*10);return f'{tenths//600}:{(tenths%600)/10:04.1f}'
class Player(Gtk.Box):
 def __init__(self,start,end):
  super().__init__(orientation=Gtk.Orientation.VERTICAL,spacing=12)
  self.alive=True;self.updating=False;self.ready=False;self.fields=(start,end);self.duration=0;self.wave_process=None
  self.engine=Gst.ElementFactory.make('playbin','preview');self.engine.set_property('video-sink',Gst.ElementFactory.make('fakesink'))
  self.bus=self.engine.get_bus();self.bus.add_signal_watch();self.bus_handler=self.bus.connect('message',self.message)
  self.status=Gtk.Label(label='Loading audio…',xalign=0);self.status.set_line_wrap(True);self.pack_start(self.status,False,False,0)
  self.timeline=TrimTimeline(self.range_changed,self.seek_seconds);self.pack_start(self.timeline,True,True,0)
  hint=Gtk.Label(label='Drag the mint handles to keep a section. Click the waveform to seek.',xalign=0);self.pack_start(hint,False,False,0)
  buttons=Gtk.Box(spacing=10);self.pack_start(buttons,False,False,0)
  self.play=Gtk.Button(label='▶ Play selection');self.play.set_sensitive(False);self.play.connect('clicked',self.toggle);buttons.pack_start(self.play,False,False,0)
  self.position=Gtk.Label(label='0:00 / 0:00');buttons.pack_start(self.position,True,True,0)
  reset=Gtk.Button(label='Reset trim');reset.connect('clicked',lambda *_:self.range_changed(0,self.duration));buttons.pack_start(reset,False,False,0)
  self.selection=Gtk.Label(xalign=0);self.pack_start(self.selection,False,False,0)
  self.field_handlers=[field.connect('changed',self.fields_changed) for field in self.fields]
  self.timer=GLib.timeout_add(100,self.tick);self.connect('destroy',self.close)
 def load(self,path):
  if not self.alive:return False
  path=Path(path);self.engine.set_state(Gst.State.NULL);self.engine.set_property('uri',path.resolve().as_uri());self.engine.set_state(Gst.State.PAUSED)
  self.status.set_text('Using local audio: '+path.name);self.ready=True;self.play.set_sensitive(True)
  threading.Thread(target=self.waveform,args=(path,),daemon=True).start();return False
 def waveform(self,path):
  try:
   probe=app.FFPROBE;duration=float(subprocess.check_output([str(probe),'-v','error','-show_entries','format=duration','-of','default=nw=1:nk=1',str(path)],timeout=20))
   if not self.alive:return
   GLib.idle_add(self.set_duration,duration)
   step=max(1,math.ceil(duration*2000/700));peaks=[]
   process=subprocess.Popen([app.FFMPEG,'-nostdin','-v','error','-i',str(path),'-map','0:a:0','-ac','1','-ar','2000','-f','f32le','pipe:1'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL);self.wave_process=process
   while self.alive:
    block=process.stdout.read(step*4)
    if not block:break
    values=array.array('f');values.frombytes(block[:len(block)//4*4]);peaks.append(max((abs(v) for v in values),default=0))
   if not self.alive:process.terminate()
   process.stdout.close();process.wait(timeout=10)
   scale=max(peaks,default=1) or 1;GLib.idle_add(self.set_peaks,[v/scale for v in peaks])
  except Exception as error:
   if self.alive:GLib.idle_add(self.status.set_text,'Audio loaded; waveform unavailable: '+str(error)[:140])
 def set_peaks(self,peaks):
  if self.alive:self.timeline.peaks=peaks;self.timeline.queue_draw()
  return False
 def set_duration(self,duration):
  if not self.alive:return False
  self.duration=duration;self.timeline.duration=duration;self.fields_changed();return False
 def fields_changed(self,*_):
  if self.updating or not self.duration:return
  try:
   start=app.timestamp(self.fields[0].get_text()) or 0;end=app.timestamp(self.fields[1].get_text());end=self.duration if end is None else end
   if not 0<=start<end<=self.duration+.1:raise ValueError('Choose an end after the start, within the song.')
   self.timeline.start=start;self.timeline.end=min(end,self.duration);self.timeline.queue_draw();self.selection.set_text(f'Keeping {precise(start)} → {precise(end)} · {precise(end-start)} selected');self.play.set_sensitive(self.ready)
  except ValueError as error:self.selection.set_text(str(error));self.play.set_sensitive(False)
 def range_changed(self,start,end):
  if not self.duration:return
  self.updating=True;self.fields[0].set_text(precise(start));self.fields[1].set_text('' if end>=self.duration-.05 else precise(end));self.updating=False;self.fields_changed()
 def load_youtube(self,url):
  self.status.set_text('Checking saved preview…')
  def worker():
   try:GLib.idle_add(self.load,fetch_preview(url))
   except Exception as error:GLib.idle_add(self.failed,str(error))
  threading.Thread(target=worker,daemon=True).start()
 def failed(self,error):
  if self.alive:self.status.set_text('Preview failed: '+error)
  return False
 def message(self,bus,message):
  if message.type==Gst.MessageType.ERROR:
   error,_=message.parse_error();self.failed(error.message);self.engine.set_state(Gst.State.NULL);self.ready=False;self.play.set_sensitive(False)
  elif message.type==Gst.MessageType.EOS:self.engine.set_state(Gst.State.PAUSED);self.play.set_label('▶ Play selection')
 def seek_seconds(self,seconds):
  if self.ready:self.engine.seek_simple(Gst.Format.TIME,Gst.SeekFlags.FLUSH|Gst.SeekFlags.ACCURATE,int(seconds*Gst.SECOND))
 def toggle(self,*_):
  if not self.ready:return
  playing=self.engine.get_state(0)[1]==Gst.State.PLAYING
  if not playing:
   ok,pos=self.engine.query_position(Gst.Format.TIME)
   position=pos/Gst.SECOND if ok else self.timeline.start
   if position<self.timeline.start or position>=self.timeline.end-.05:position=self.timeline.start
   self.engine.seek(1.0,Gst.Format.TIME,Gst.SeekFlags.FLUSH|Gst.SeekFlags.ACCURATE,Gst.SeekType.SET,int(position*Gst.SECOND),Gst.SeekType.SET,int(self.timeline.end*Gst.SECOND))
  self.engine.set_state(Gst.State.PAUSED if playing else Gst.State.PLAYING);self.play.set_label('▶ Play selection' if playing else 'Ⅱ Pause')
 def tick(self):
  if not self.alive:return False
  ok,pos=self.engine.query_position(Gst.Format.TIME)
  if ok:
   seconds=pos/Gst.SECOND;self.timeline.position=seconds;self.timeline.queue_draw();self.position.set_text(clock(seconds)+' / '+clock(self.duration))
   if self.duration and seconds>=self.timeline.end and self.engine.get_state(0)[1]==Gst.State.PLAYING:self.engine.set_state(Gst.State.PAUSED);self.play.set_label('▶ Play selection')
  return True
 def close(self,*_):
  if not self.alive:return
  self.alive=False;GLib.source_remove(self.timer);self.engine.set_state(Gst.State.NULL);self.bus.disconnect(self.bus_handler);self.bus.remove_signal_watch()
  for field,handler in zip(self.fields,self.field_handlers):
   if field.handler_is_connected(handler):field.disconnect(handler)
  if self.wave_process and self.wave_process.poll() is None:self.wave_process.terminate()
