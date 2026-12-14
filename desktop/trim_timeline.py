"""A waveform with draggable keep-range handles and a playback cursor."""
import gi,math
gi.require_version('Gtk','3.0')
from gi.repository import Gtk,Gdk
class TrimTimeline(Gtk.DrawingArea):
 def __init__(self,on_range,on_seek):
  super().__init__();self.duration=0;self.start=0;self.end=0;self.position=0;self.peaks=[];self.drag=None;self.on_range=on_range;self.on_seek=on_seek
  self.set_size_request(560,145);self.set_hexpand(True);self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK|Gdk.EventMask.BUTTON_RELEASE_MASK|Gdk.EventMask.POINTER_MOTION_MASK)
  self.connect('draw',self.draw);self.connect('button-press-event',self.press);self.connect('button-release-event',self.release);self.connect('motion-notify-event',self.motion)
 def x(self,t):return 20+(self.get_allocated_width()-40)*t/max(self.duration,.001)
 def seconds(self,x):return max(0,min(self.duration,(x-20)/max(1,self.get_allocated_width()-40)*self.duration))
 def press(self,w,event):
  if event.button!=1 or not self.duration:return False
  left,right=self.x(self.start),self.x(self.end)
  if min(abs(event.x-left),abs(event.x-right))<=16:self.drag='start' if abs(event.x-left)<=abs(event.x-right) else 'end';self.update_handle(event.x)
  else:self.drag='seek';self.on_seek(self.seconds(event.x))
  self.grab_add();return True
 def motion(self,w,event):
  if self.drag:
   if self.drag=='seek':self.on_seek(self.seconds(event.x))
   else:self.update_handle(event.x)
   return True
  window=self.get_window()
  if window:window.set_cursor(Gdk.Cursor.new_from_name(self.get_display(),'ew-resize' if min(abs(event.x-self.x(self.start)),abs(event.x-self.x(self.end)))<=16 else 'crosshair'))
  return False
 def update_handle(self,x):
  value=self.seconds(x);minimum=min(.1,self.duration)
  if self.drag=='start':self.start=max(0,min(value,self.end-minimum))
  else:self.end=min(self.duration,max(value,self.start+minimum))
  self.on_range(self.start,self.end);self.queue_draw()
 def release(self,w,event):
  if self.drag:self.drag=None;self.grab_remove();return True
  return False
 def draw(self,w,cr):
  width,height=self.get_allocated_width(),self.get_allocated_height();top,bottom=25,height-30;mid=(top+bottom)/2
  light=self.get_style_context().get_color(Gtk.StateFlags.NORMAL).red<.5
  ink=(.06,.48,.35) if light else (.50,.93,.77)
  cr.set_source_rgb(*((.92,.95,.96) if light else (.10,.13,.17)));cr.paint()
  if not self.duration:
   cr.set_source_rgb(.7,.75,.8);cr.move_to(20,75);cr.show_text('Loading waveform…');return False
  left,right=self.x(self.start),self.x(self.end)
  cr.set_source_rgba(.5,.93,.77,.13);cr.rectangle(left,top,right-left,bottom-top);cr.fill()
  cr.set_line_width(2);cr.set_source_rgb(*ink)
  for n,p in enumerate(self.peaks):
   x=20+n*(width-40)/max(1,len(self.peaks)-1);amplitude=max(1,p*(bottom-top)*.43);cr.move_to(x,mid-amplitude);cr.line_to(x,mid+amplitude)
  cr.stroke()
  cr.set_source_rgba(*((1,1,1,.65) if light else (0,0,0,.65)))
  for x,ww in [(20,left-20),(right,width-20-right)]:cr.rectangle(x,top,ww,bottom-top)
  cr.fill();cr.set_source_rgb(*ink);cr.set_line_width(2);cr.rectangle(left,top,right-left,bottom-top);cr.stroke()
  for x in (left,right):
   cr.rectangle(x-5,top,10,bottom-top);cr.fill();cr.set_source_rgb(.1,.2,.18);cr.set_line_width(2);cr.move_to(x,mid-9);cr.line_to(x,mid+9);cr.stroke();cr.set_source_rgb(*ink)
  cr.set_source_rgb(*((.1,.15,.2) if light else (1,1,1))); cr.set_line_width(2);cr.move_to(self.x(self.position),top-8);cr.line_to(self.x(self.position),bottom+6);cr.stroke()
  cr.set_font_size(11);cr.set_source_rgb(*((.25,.3,.35) if light else (.75,.8,.85)))
  for n in range(5):
   t=self.duration*n/4;cr.move_to(min(width-52,self.x(t)),height-9);cr.show_text(f'{int(t)//60}:{int(t)%60:02}')
  return False
