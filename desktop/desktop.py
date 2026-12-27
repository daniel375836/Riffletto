#!/usr/bin/env python3
import threading
from pathlib import Path
import gi
gi.require_version('Gtk','3.0')
from gi.repository import Gtk, GLib, Gio, Gdk, Pango, GdkPixbuf
import app
from player import Player
from artwork import fetch_cover, chosen_cover
from audio_cache import find_local
from spotify_import import import_playlist

class SongCombo(Gtk.ComboBoxText):
    # Closed dropdowns must not consume the wheel or change the recording.
    def do_scroll_event(self,event):
        if self.get_property('popup-shown'):
            return Gtk.ComboBoxText.do_scroll_event(self,event)
        parent=self.get_parent()
        while parent and not isinstance(parent,Gtk.ScrolledWindow):parent=parent.get_parent()
        if parent:
            adjustment=parent.get_vadjustment()
            if event.direction==Gdk.ScrollDirection.SMOOTH:
                ok,dx,dy=event.get_scroll_deltas()
                amount=dy*45 if ok else 0
            else:
                amount=45 if event.direction==Gdk.ScrollDirection.DOWN else -45 if event.direction==Gdk.ScrollDirection.UP else 0
            adjustment.set_value(max(adjustment.get_lower(),min(adjustment.get_upper()-adjustment.get_page_size(),adjustment.get_value()+amount)))
        return True

class MusicShelf(Gtk.Application):
    def __init__(self):
        super().__init__(application_id='local.daniel.MusicShelf',flags=Gio.ApplicationFlags.FLAGS_NONE)
        self.window=None
        self.editors=[]
        self.art_images={}
        self.artwork_scanning=False
        self.searching=False
        self.format_timer=None
        self.last_log=0
    def do_activate(self):
        if self.window:self.window.present();return
        self.window=Gtk.ApplicationWindow(application=self,title='Riffletto')
        self.window.get_style_context().add_class('riffletto')
        self.window.set_icon_from_file(str(app.ROOT/'assets'/'riffletto.svg'))
        self.window.set_default_size(1100,760)
        self.window.connect('key-press-event',self.window_key)
        self.window.connect('delete-event',self.closing)
        self.theme_css=Gtk.CssProvider();self.dark_css='''
.riffletto, window.riffletto, dialog.riffletto, .riffletto > box, .riffletto headerbar {background-color:#000000;color:#eef3eb;}
.riffletto label {color:#eef3eb;}
.riffletto textview text, .riffletto entry {background:#202632;color:#ffffff;}
.riffletto button {padding:9px 15px;background-image:none;background-color:#30394b;color:#ffffff;border:1px solid #71888d;}
.riffletto button label, .riffletto combobox label {color:#ffffff;}
.riffletto button:hover {background-image:none;background-color:#49616a;}
.riffletto button:disabled {background-image:none;background-color:#263236;color:#91a0a4;}
.riffletto button:disabled label {color:#91a0a4;}
.riffletto combobox button, .riffletto combobox box {background-color:#30394b;color:#ffffff;}
.riffletto menu, .riffletto menuitem, .riffletto popover, .riffletto popover contents {background-color:#253236;color:#ffffff;}
.riffletto menuitem label, .riffletto menu label {color:#ffffff;}
.riffletto menuitem:hover {background-color:#47616a;}
.riffletto combobox { -GtkComboBox-appears-as-list: true; }
.riffletto combobox arrow {color:#ffffff;min-width:16px;min-height:16px;}
.riffletto .theme-switch {background-color:#202632;border:1px solid #384253;border-radius:22px;padding:4px;}
.riffletto .theme-option {background:transparent;border:0;box-shadow:none;border-radius:17px;padding:7px 12px;}
.riffletto .theme-option:checked {background-color:#80edc5;}
.riffletto .theme-option:checked label {color:#17232d;font-weight:bold;}
.riffletto .theme-option:hover {background-color:#49616a;}
.riffletto .theme-option:checked:hover {background-color:#80edc5;}
.riffletto .heading {font-size:28px;font-weight:bold;}
.riffletto progressbar text {color:#ffffff;font-size:14px;font-weight:bold;}
.riffletto progressbar trough {min-height:30px;background-color:#36454f;border:1px solid #91a6ae;border-radius:10px;}
.riffletto progressbar progress {min-height:30px;background-image:none;background-color:#78cf8b;border-radius:10px;}
.riffletto .transfer-stats {color:#ffffff;font-weight:bold;font-size:14px;}
.riffletto .status {color:#bce695;}
.riffletto .song {padding:18px;background-color:#202632;border:0;border-radius:18px;margin-bottom:12px;}
.riffletto button {border:0;border-radius:12px;padding:10px 14px;box-shadow:none;}
.riffletto entry {border:1px solid #384253;border-radius:10px;padding:8px;box-shadow:none;}
.riffletto .panel {background-color:#202632;border:1px solid #384253;border-radius:20px;padding:18px;}
.riffletto .section-title {font-size:22px;font-weight:bold;}
.riffletto .caption {color:#91a0a4;font-size:12px;}
.riffletto .primary {background-color:#80edc5;}
.riffletto .primary label {color:#17232d;font-weight:bold;}
.riffletto .primary:hover {background-color:#78cf8b;}
.riffletto .input-frame {border:1px solid #384253;border-radius:12px;padding:8px;background-color:#000000;}
.riffletto .input-frame > border {border:0;}
.riffletto combobox box {background:transparent;}
.riffletto .input-frame textview, .riffletto .input-frame textview text {background-color:#000000;}
.riffletto .appearance-button {padding:8px;border-radius:18px;min-width:20px;min-height:20px;}
.riffletto .quiet {background-color:#30394b;color:#ffffff;padding:10px 14px;border:1px solid #71888d;border-radius:12px;}
.riffletto .quiet label {color:#ffffff;}
.riffletto .quiet:hover {background:#49616a;}
.riffletto progressbar trough, .riffletto progressbar progress {min-height:9px;border:0;border-radius:5px;}
.riffletto .activity textview text {color:#91a0a4;font-size:12px;}

'''
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(),self.theme_css,Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.apply_theme(app.config.settings().get('theme','dark'))
        root=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=20,margin=16);self.window.add(root)
        header=Gtk.Box(spacing=16);root.pack_start(header,False,False,0)
        self.appearance=Gtk.Button();self.appearance.set_valign(Gtk.Align.CENTER);self.appearance.get_style_context().add_class('appearance-button');self.appearance.connect('clicked',self.toggle_theme);header.pack_end(self.appearance,False,False,0);self.apply_theme(self.theme)
        brand_icon=Gtk.Image.new_from_file(str(app.ROOT/'assets'/'riffletto-48.png'));header.pack_start(brand_icon,False,False,0)
        heading=Gtk.Label(label='Riffletto',xalign=0);heading.get_style_context().add_class('heading');header.pack_start(heading,False,False,0)
        tagline=Gtk.Label(label='Your music. Your collection.',xalign=1);tagline.get_style_context().add_class('caption');header.pack_end(tagline,False,False,4)
        columns=Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL,spacing=20,homogeneous=False);root.pack_start(columns,True,True,0)
        left=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=12)
        self.left_scroll=Gtk.ScrolledWindow();self.left_scroll.set_policy(Gtk.PolicyType.AUTOMATIC,Gtk.PolicyType.AUTOMATIC);self.left_scroll.add(left);columns.pack_start(self.left_scroll,True,True,0)
        terminal_box=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=12);terminal_box.get_style_context().add_class('panel');terminal_box.get_style_context().add_class('activity')
        activity_title=Gtk.Label(label='Activity',xalign=0);activity_title.get_style_context().add_class('section-title');terminal_box.pack_start(activity_title,False,False,0)
        activity_note=Gtk.Label(label='Live commands & download progress',xalign=0);activity_note.get_style_context().add_class('caption');terminal_box.pack_start(activity_note,False,False,0)
        self.terminal=Gtk.TextView();self.terminal.set_editable(False);self.terminal.set_cursor_visible(False);self.terminal.set_monospace(True);self.terminal.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.terminal.get_buffer().set_text("Ready. Commands will appear here when you search or download.\n")
        self.terminal_scroll=Gtk.ScrolledWindow();self.terminal_scroll.set_min_content_height(120);self.terminal_scroll.add(self.terminal)
        terminal_box.pack_start(self.terminal_scroll,True,True,0);columns.pack_start(terminal_box,False,True,0)
        terminal_box.pack_start(Gtk.Label(label='Finding recordings',xalign=0),False,False,0)
        self.search_progress=Gtk.ProgressBar();self.search_progress.set_show_text(True);self.search_progress.set_text('Ready');terminal_box.pack_start(self.search_progress,False,False,0)
        self.progress=Gtk.ProgressBar();self.progress.set_show_text(True);self.progress.set_text('0/0 songs downloaded · 0%');self.progress.set_size_request(-1,64)
        terminal_box.pack_start(self.progress,False,False,0)
        terminal_box.pack_start(Gtk.Label(label='Artwork scanning',xalign=0),False,False,0)
        self.artwork_progress=Gtk.ProgressBar();self.artwork_progress.set_show_text(True);self.artwork_progress.set_text('Ready');terminal_box.pack_start(self.artwork_progress,False,False,0)
        self.artwork_done=0;self.artwork_total=0
        self.transfer_stats=Gtk.Label(label='0.0 MB downloaded · 0.00 MB/s',xalign=0);self.transfer_stats.get_style_context().add_class('transfer-stats');terminal_box.pack_start(self.transfer_stats,False,False,0)
        self.progress_detail=Gtk.Label(label='',xalign=0);self.progress_detail.set_no_show_all(True);terminal_box.pack_start(self.progress_detail,False,False,0)
        columns.connect("size-allocate",lambda widget,allocation:terminal_box.set_size_request(max(240,(allocation.width-20)//3),-1))
        composer=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=14);composer.get_style_context().add_class('panel');left.pack_start(composer,False,False,0)
        composer_title=Gtk.Label(label='Add music',xalign=0);composer_title.get_style_context().add_class('section-title');composer.pack_start(composer_title,False,False,0)
        bar=Gtk.Box(spacing=12);composer.pack_start(bar,False,False,0)
        bar.pack_start(Gtk.Label(label='Format'),False,False,0)
        self.order=SongCombo();self.order.append_text('Song - Artist');self.order.append_text('Artist - Song');self.order.set_active(0);bar.pack_start(self.order,False,False,0)
        self.import_button=Gtk.Button(label='Import Spotify playlist');self.import_button.connect('clicked',self.spotify_dialog);bar.pack_end(self.import_button,False,False,0)
        self.input=Gtk.TextView();self.input.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.input.get_buffer().set_text('')
        self.input.set_size_request(-1,140);input_frame=Gtk.Frame();input_frame.get_style_context().add_class('input-frame');input_frame.add(self.input);composer.pack_start(input_frame,False,False,0)
        hint=Gtk.Label(label='One song per line, for example: 505 - Arctic Monkeys',xalign=0);hint.set_line_wrap(True);hint.get_style_context().add_class('caption');composer.pack_start(hint,False,False,0)
        buttons=Gtk.Box(spacing=10);composer.pack_start(buttons,False,False,0)
        self.find=Gtk.Button(label='Find Recordings All');self.find.get_style_context().add_class('primary');self.find.connect('clicked',self.search);buttons.pack_start(self.find,False,False,0)
        folder=Gtk.Button(label='Music folder');folder.connect('clicked',self.open_music_folder);folder.get_style_context().add_class('quiet')
        self.download_button=Gtk.Button(label='Download all');self.download_button.connect('clicked',self.download);self.download_button.set_sensitive(False);buttons.pack_start(self.download_button,False,False,0)
        self.choose_first=Gtk.Button(label='Select First Matches All');self.choose_first.set_tooltip_text('Select the first search result for every song. This does not verify the recording or start a download.');self.choose_first.set_sensitive(False);self.choose_first.connect('clicked',self.select_first_results);buttons.pack_start(self.choose_first,False,False,0)
        self.scan_button=Gtk.Button(label='Scan artwork')
        self.scan_button.connect('clicked',self.scan_artwork)
        self.scan_button.set_sensitive(False)
        composer.pack_start(self.scan_button,False,False,0)
        edit=Gtk.Button(label='Trim a saved song');edit.connect('clicked',self.edit_saved);tools_row=Gtk.Box(spacing=8);left.pack_start(tools_row,False,False,0);edit.get_style_context().add_class('quiet');tools_row.pack_start(edit,False,False,0);tools_row.pack_start(folder,False,False,0)
        self.status=Gtk.Label(label='Ready',xalign=0);self.status.set_line_wrap(True);self.status.get_style_context().add_class('status');left.pack_start(self.status,False,False,0)
        self.list=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=4)
        left.pack_start(self.list,False,False,0)
        self.folder_button=Gtk.Button(label='Save location…');self.folder_button.set_tooltip_text(str(app.MUSIC));self.folder_button.connect('clicked',self.choose_folder);self.folder_button.get_style_context().add_class('quiet');tools_row.pack_end(self.folder_button,False,False,0)
        self.input_handler=self.input.get_buffer().connect('changed',self.schedule_format)
        self.order.connect('changed',self.schedule_format)
        app.STATE['rows']=[app.blank_row() for _ in range(3)];self.render()
        self.window.show_all();self.window.maximize();GLib.timeout_add(400,self.poll)
        missing=app.config.missing_dependencies()
        if missing:app.STATE['message']='Setup needed: '+', '.join(missing)+'. See README installation steps.'
    def window_key(self, window, event):
        fullscreen = bool(window.get_window().get_state() & Gdk.WindowState.FULLSCREEN)
        if event.keyval == Gdk.KEY_F11:
            if fullscreen:
                window.unfullscreen()
            else:
                window.fullscreen()
            return True
        if event.keyval == Gdk.KEY_Escape and fullscreen:
            window.unfullscreen()
            return True
        return False

    def apply_theme(self,theme):
        import re
        self.theme='light' if theme=='light' else 'dark'
        colors={'#000000':'#edf1f6','#eef3eb':'#18212b','#202632':'#ffffff','#ffffff':'#17232d','#30394b':'#dce5ef','#71888d':'#899bad','#49616a':'#d0e3df','#263236':'#e9edf0','#91a0a4':'#465565','#253236':'#ffffff','#47616a':'#d4e9e2','#36454f':'#dbe4e8','#91a6ae':'#84949b','#78cf8b':'#3aa77a','#bce695':'#286a44','#384253':'#a9b8c8'}
        css=re.sub(r'#[0-9a-fA-F]{6}',lambda m:colors.get(m.group(),m.group()),self.dark_css) if self.theme=='light' else self.dark_css
        if self.theme=='light':
            css += """
.riffletto {background-color:#edf1f6;color:#172638;}
.riffletto label {color:#172638;}
.riffletto .panel, .riffletto .song {background-color:#ffffff;border:1px solid #718198;}
.riffletto entry, .riffletto textview text {background-color:#ffffff;color:#172638;}
.riffletto entry, .riffletto .input-frame {border:1px solid #64758b;}
.riffletto button, .riffletto button.quiet, .riffletto combobox button {background-color:#dce6f2;background-image:none;color:#172638;border:1px solid #64758b;}
.riffletto button label, .riffletto combobox label {color:#172638;}
.riffletto button:hover {background-color:#c4d7ed;border-color:#304e73;}
.riffletto button:active {background-color:#adc8e7;}
.riffletto button:disabled {background-color:#e5e9ef;border-color:#9aa6b5;}
.riffletto button:disabled label {color:#576577;}
.riffletto .primary {background-color:#147a61;border-color:#0b604b;}
.riffletto .primary label {color:#ffffff;}
.riffletto .caption {color:#46576c;}
.riffletto entry:focus {border:2px solid #16785f;}
.riffletto progressbar trough {background-color:#e1e7ef;border:1px solid #64758b;}
.riffletto progressbar text {color:#172638;}
"""
        self.theme_css.load_from_data(css.encode())
        if hasattr(self,'appearance'):
            self.appearance.set_image(Gtk.Image.new_from_icon_name('weather-clear-night-symbolic' if self.theme=='dark' else 'weather-clear-symbolic',Gtk.IconSize.BUTTON))
            action='Switch to light mode' if self.theme=='dark' else 'Switch to dark mode';self.appearance.set_tooltip_text(action);self.appearance.get_accessible().set_name(action)
    def toggle_theme(self,button):
        self.apply_theme('light' if self.theme=='dark' else 'dark')
        app.config.save_setting('theme',self.theme)
    def spotify_dialog(self,*_):
        if app.STATE['busy']:return
        dialog=Gtk.Dialog(title='Import Spotify playlist',transient_for=self.window,modal=True)
        dialog.get_style_context().add_class('riffletto')
        dialog.add_buttons('Cancel',Gtk.ResponseType.CANCEL,'Import',Gtk.ResponseType.OK);dialog.set_default_size(560,180)
        box=dialog.get_content_area();box.set_border_width(16);box.set_spacing(12)
        label=Gtk.Label(label='Paste a public Spotify playlist link. This replaces the current song list.\nOnly song names and artists are imported; audio comes from your chosen YouTube recordings.',xalign=0);label.set_line_wrap(True);label.set_max_width_chars(65);box.add(label)
        entry=Gtk.Entry();entry.set_placeholder_text('https://open.spotify.com/playlist/…');box.add(entry)
        dialog.show_all();response=dialog.run();link=entry.get_text().strip();dialog.destroy()
        if response!=Gtk.ResponseType.OK:return
        if self.format_timer:GLib.source_remove(self.format_timer);self.format_timer=None
        app.STATE.update(busy=True,message='Importing Spotify playlist…')
        def worker():
            try:
                rows,note=import_playlist(link);GLib.idle_add(self.spotify_finished,rows,note,None)
            except Exception as error:GLib.idle_add(self.spotify_finished,None,None,str(error))
        threading.Thread(target=worker,daemon=True).start()
    def spotify_finished(self,rows,note,error):
        app.STATE['busy']=False
        if error:
            app.STATE['message']='Spotify import failed. Your current list was kept.';self.error(error);return False
        self.order.set_active(0)
        if self.format_timer:GLib.source_remove(self.format_timer);self.format_timer=None
        buf=self.input.get_buffer();buf.handler_block(self.input_handler)
        buf.set_text('\n'.join(r['title']+'\t'+r['artist'] for r in rows));buf.handler_unblock(self.input_handler)
        app.STATE.update(rows=rows,message=note);app.log(note);self.render();return False
    def error(self,message):
        dialog=Gtk.MessageDialog(transient_for=self.window,modal=True,message_type=Gtk.MessageType.ERROR,buttons=Gtk.ButtonsType.OK,text=str(message));dialog.get_style_context().add_class('riffletto');dialog.run();dialog.destroy()
    def schedule_format(self,*_):
        if self.format_timer:GLib.source_remove(self.format_timer)
        self.format_timer=GLib.timeout_add(450,self.format_list)
    def format_list(self):
        self.format_timer=None
        if app.STATE['busy']:return False
        buf=self.input.get_buffer();text=buf.get_text(buf.get_start_iter(),buf.get_end_iter(),True)
        if not text.strip():
            app.STATE.update(rows=[app.blank_row() for _ in range(3)],message='Type into the song cards, or paste a list above.');self.render();return False
        try:rows=app.parse(text,'title' if self.order.get_active()==0 else 'artist')
        except Exception as e:
            app.STATE.update(rows=[],message=str(e));self.render();return False
        app.STATE.update(rows=rows,message=f'{len(rows)} songs formatted. Check the Song title and Artist columns, then find recordings.')
        self.render();return False
    def search(self,*_):
        if app.STATE['busy']:return
        if self.format_timer:
            GLib.source_remove(self.format_timer);self.format_timer=None;self.format_list()
        rows=app.STATE['rows']
        for row,(entries,combo,status) in zip(rows,self.editors):
            for key,entry in entries.items():row[key]=entry.get_text().strip()
        try:rows=app.manual_rows(rows)
        except ValueError as error:self.error(str(error));return
        app.STATE['rows']=list(rows);self.render()
        app.STATE.update(busy=True,message='Searching for recordings…');self.searching=True
        self.find.set_sensitive(False);self.download_button.set_sensitive(False)
        threading.Thread(target=app.search,args=(rows,),daemon=True).start()
    def add_song(self,*_):
        if app.STATE['busy']:return
        for row,(entries,combo,_) in zip(app.STATE['rows'],self.editors):
            row.update({key:entry.get_text().strip() for key,entry in entries.items()})
            row['choice']=combo.get_active()-1 if combo.get_active()>0 else None
        app.STATE['rows'].append(app.blank_row());self.render()
    def ensure_blank_cards(self,*args):
        if app.STATE['busy']:return
        for row,(entries,combo,_) in zip(app.STATE['rows'],self.editors):
            row.update({key:entry.get_text().strip() for key,entry in entries.items()})
        empty=[i for i,r in enumerate(app.STATE['rows']) if not r['title'] and not r['artist']]
        active=args[0] if args else None
        removable=[i for i in reversed(empty) if active not in self.editors[i][0].values()]
        for i in sorted(removable[:max(0,len(empty)-3)],reverse=True):
            self.list.remove(self.list.get_children()[i]);self.editors.pop(i);self.song_actions.pop(i);self.art_images.pop(id(app.STATE['rows'][i]),None);app.STATE['rows'].pop(i)
        missing=3-sum(not r['title'] and not r['artist'] for r in app.STATE['rows'])
        for index, box in enumerate(self.list.get_children(), 1):
            box.get_children()[0].set_text(f'SONG {index:02d} · Recording details')
        if missing>0:
            start=len(app.STATE['rows']);app.STATE['rows'].extend(app.blank_row() for _ in range(missing))
            self.render(start)
    def render(self,start=0):
        if start==0:
            for child in self.list.get_children():self.list.remove(child)
            self.editors=[];self.song_actions=[];self.art_images={}
        for row in app.STATE['rows'][start:]:
            box=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=8);box.get_style_context().add_class('song')
            box.pack_start(Gtk.Label(label=f'SONG {len(self.editors)+1:02d} · Recording details',xalign=0),False,False,0)
            fields=Gtk.Box(spacing=8);box.pack_start(fields,False,False,0)
            entries={}
            for key in ('title','artist'):
                field=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=4);field.pack_start(Gtk.Label(label={'title':'Song title','artist':'Artist','album':'Album (optional)'}[key],xalign=0),False,False,0)
                entry=Gtk.Entry();entry.set_width_chars(12);entry.set_text(row[key]);entry.set_hexpand(True);field.pack_start(entry,False,False,0);fields.pack_start(field,True,True,0);entries[key]=entry
            optional=Gtk.Expander(label='Optional details · Album, Genre, Year, File type, Artwork');optional.set_expanded(False);box.pack_start(optional,False,False,0)
            details=Gtk.Box(spacing=10,margin_top=10,margin_bottom=8);optional.add(details)
            for key,label,placeholder in [('album','Album','Album name'),('genre','Genre','e.g. Rock, Pop, Country'),('year','Year','e.g. 2024')]:
                field=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=5);field.pack_start(Gtk.Label(label=label,xalign=0),False,False,0)
                entry=Gtk.Entry();entry.set_width_chars(6 if key=='year' else 12);entry.set_placeholder_text(placeholder);entry.set_text(row.get(key,''));entry.set_hexpand(key!='year')
                if key=='year':entry.set_max_length(4);entry.set_input_purpose(Gtk.InputPurpose.DIGITS)
                field.pack_start(entry,False,False,0);details.pack_start(field,key!='year',key!='year',0);entries[key]=entry
            format_field=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=5)
            format_field.pack_start(Gtk.Label(label='File type',xalign=0),False,False,0)
            format_combo=SongCombo()
            for label in app.FORMATS.values():format_combo.append_text(label)
            format_combo.set_active(list(app.FORMATS).index(row.get('format','webm')) if row.get('format','webm') in app.FORMATS else 0)
            format_value=Gtk.Entry();format_value.set_text(row.get('format','webm'));entries['format']=format_value
            format_combo.connect('changed',lambda combo,value=format_value:value.set_text(list(app.FORMATS)[combo.get_active()]))
            format_field.pack_start(format_combo,False,False,0);details.pack_start(format_field,False,False,0)
            # Keep trim values as models for the waveform editor, without visible time fields.
            for key in ('start','end'):
                entry=Gtk.Entry();entry.set_text(row.get(key,''));entries[key]=entry
            combo=SongCombo();combo.append_text("Don't Download")
            for c in row['candidates']:
                d=c.get('duration');duration=f'{int(d)//60}:{int(d)%60:02}' if d else '?'
                combo.append_text(f"{c['title'][:85]} • {c['channel'][:40]} • {duration}")
            
            for cell in combo.get_cells():
                if isinstance(cell,Gtk.CellRendererText):cell.set_property('ellipsize',Pango.EllipsizeMode.END);cell.set_property('width-chars',32)
            combo.set_active(row['choice']+1 if row.get('choice') is not None else 0);combo.set_sensitive(bool(row['candidates']));box.pack_start(Gtk.Label(label='Recording to download',xalign=0),False,False,0);box.pack_start(combo,False,False,0)
            art_toggle=Gtk.CheckButton(label='Save recording artwork');art_toggle.set_active(row.get('artwork',True));art_toggle.connect('toggled',lambda button,r=row:r.update(artwork=button.get_active()));details.pack_start(art_toggle,False,False,0)
            art_image=Gtk.Image();art_image.set_size_request(110,100);box.pack_start(art_image,False,False,0);self.art_images[id(row)]=art_image
            box.pack_start(Gtk.Label(label='Artwork preview · selected recording or first match',xalign=0),False,False,0)
            combo.connect('changed',lambda c,r=row:self.refresh_artwork(r,c.get_active()-1))
            self.refresh_artwork(row,combo.get_active()-1)
            actions=Gtk.Box(spacing=8,homogeneous=True);box.pack_start(actions,False,False,0)
            preview=Gtk.Button(label='Listen / trim');preview.connect('clicked',lambda _,r=row,c=combo,e=entries:self.preview_song(r,c,e));actions.pack_start(preview,True,True,0)
            download_one=Gtk.Button(label='Download song');download_one.connect('clicked',lambda _,r=row,c=combo,e=entries:self.download_song(r,c,e));actions.pack_start(download_one,True,True,0)
            download_one.set_sensitive(combo.get_active()>0);combo.connect('changed',lambda c,b=download_one:b.set_sensitive(not app.STATE['busy'] and c.get_active()>0))
            self.song_actions.append((preview,download_one,combo))
            status=Gtk.Label(label=row['status'],xalign=0);status.set_line_wrap(True);status.set_selectable(True);box.pack_start(status,False,False,0)
            self.list.pack_start(box,False,False,0);self.editors.append((entries,combo,status))
            for key in ('title','artist'):entries[key].connect('changed',self.ensure_blank_cards)
        self.list.show_all()
        self.ensure_blank_cards()
    def refresh_artwork(self,row,choice):
        image=self.art_images.get(id(row))
        if image is None:return
        path=chosen_cover(dict(row,choice=max(choice,0)))
        try:
            pix=GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path),110,100,True) if path else None
            image.set_from_pixbuf(pix)
        except Exception:image.clear()
    def scan_artwork(self,*_):
        if app.STATE['busy'] or self.artwork_scanning:
            return
        selected = []
        for row, (_, combo, _) in zip(app.STATE['rows'], self.editors):
            choice = max(combo.get_active() - 1, 0)
            if row['candidates']:
                selected.append((row, combo, row['candidates'][choice]))
        if not selected:
            self.error('Find recordings before scanning artwork.')
            return
        self.artwork_scanning = True
        self.artwork_done = self.artwork_missing = 0
        self.artwork_total = len(selected)
        self.scan_button.set_sensitive(False)
        def worker():
            results = {}
            for row, combo, candidate in selected:
                key = candidate['id']
                if key not in results:
                    try:
                        fetch_cover(candidate)
                        results[key] = True
                    except Exception as error:
                        results[key] = False
                        app.log('Artwork unavailable: '+str(error))
                GLib.idle_add(self.finish_artwork_item, row, combo, results[key])
        threading.Thread(target=worker, daemon=True).start()

    def finish_artwork_item(self, row, combo, available):
        self.artwork_done += 1
        self.artwork_missing += not available
        if id(row) in self.art_images:
            self.refresh_artwork(row, combo.get_active()-1)
        if self.artwork_done == self.artwork_total:
            self.artwork_scanning = False
        return False

    def preview_song(self,row,combo,entries):
        if app.STATE['busy']:return
        local=find_local(entries['title'].get_text(),entries['artist'].get_text(),row.get('file'))
        choice=combo.get_active()-1
        if choice<0 and local is None:
            if not row['candidates']:
                self.error('Click Find Recordings All first. Then Listen will let you choose a version.');return
            picker=Gtk.Dialog(title='Choose a recording to listen to',transient_for=self.window,modal=True)
            picker.get_style_context().add_class('riffletto')
            picker.set_default_size(650,230);picker.add_button('Cancel',Gtk.ResponseType.CANCEL)
            area=picker.get_content_area();area.set_border_width(16);area.set_spacing(10)
            label=Gtk.Label(label='Choose the title, artist and version you want to hear.',xalign=0);area.add(label)
            for index,candidate in enumerate(row['candidates']):
                duration=candidate.get('duration');length=f"{int(duration)//60}:{int(duration)%60:02}" if duration else 'unknown length'
                button=Gtk.Button();text=Gtk.Label(label=f"▶ {candidate['title']}\n{candidate['channel']} · {length}",xalign=0);text.set_line_wrap(True);text.set_max_width_chars(65);button.add(text)
                button.connect('clicked',lambda _,i=index:picker.response(100+i));area.add(button)
            picker.show_all();response=picker.run();picker.destroy()
            if response<100:return
            choice=response-100;combo.set_active(choice+1)
        dialog=Gtk.Dialog(title='Listen: '+entries['title'].get_text(),transient_for=self.window,modal=True)
        dialog.get_style_context().add_class('riffletto')
        dialog.set_default_size(820,390);dialog.add_button('Done',Gtk.ResponseType.CLOSE)
        box=dialog.get_content_area();box.set_border_width(16)
        player=Player(entries['start'],entries['end']);box.add(player)
        box.add(Gtk.Label(label='Your selected range will be used when this song is downloaded.'))
        dialog.show_all()
        if local and choice<0:player.load(local)
        else:player.load_youtube(row['candidates'][choice]['url'])
        dialog.run();row.update(start=entries['start'].get_text(),end=entries['end'].get_text());dialog.destroy()
    def select_first_results(self,*_):
        if app.STATE['busy']:return
        count=0
        for row,(_,combo,_) in zip(app.STATE['rows'],self.editors):
            if row['candidates']:
                combo.set_active(1);row['choice']=0;count+=1
        app.STATE['message']=f'First result selected for {count} songs. Review if needed, then click Download.'

    def download(self,*_):
        pairs=[(row,entries,combo) for row,(entries,combo,_) in zip(app.STATE['rows'],self.editors) if combo.get_active()>0]
        self.download_rows(pairs)
    def download_song(self,row,combo,entries):
        self.download_rows([(row,entries,combo)])
    def download_rows(self,pairs):
        if app.STATE['busy']:return
        if not pairs:self.error('Choose a recording for at least one song.');return
        updates=[]
        for row,entries,combo in pairs:
            if combo.get_active()<=0:self.error('Choose a recording for this song first.');return
            values={k:e.get_text().strip() for k,e in entries.items()}
            if not values['title'] or not values['artist']:self.error('Title and artist are required.');return
            try:
                start=app.timestamp(values.get('start','')) or 0;end=app.timestamp(values.get('end',''))
                if end is not None and end<=start:raise ValueError('End must be after start.')
            except ValueError as error:self.error(error);return
            year=values.get('year','')
            if year and (len(year)!=4 or not year.isascii() or not year.isdigit()):self.error('Year is optional; enter four digits or leave it blank.');return
            values['choice']=combo.get_active()-1;updates.append((row,values))
        for row,values in updates:row.update(values);row['error']=''
        app.STATE.update(busy=True,message='Starting download…' if len(updates)==1 else 'Starting downloads…')
        threading.Thread(target=app.download,args=([row for row,_ in updates],),daemon=True).start()
    def open_music_folder(self,*_):
        app.MUSIC.mkdir(parents=True,exist_ok=True);Gio.AppInfo.launch_default_for_uri(app.MUSIC.as_uri(),None)
    def choose_folder(self,*_):
        if app.STATE['busy']:return
        chooser=Gtk.FileChooserNative.new('Download folder',self.window,Gtk.FileChooserAction.SELECT_FOLDER,'Use folder','Cancel');chooser.set_current_folder(str(app.MUSIC if app.MUSIC.exists() else app.config.music_home()))
        response=chooser.run();filename=chooser.get_filename();chooser.destroy()
        if response==Gtk.ResponseType.ACCEPT and filename:
            try:app.MUSIC=app.config.save_folder(filename);self.folder_button.set_tooltip_text(str(app.MUSIC))
            except OSError as error:self.error(str(error))
    def edit_saved(self,*_):
        if app.STATE['busy']:return
        chooser=Gtk.FileChooserNative.new('Choose a song to trim',self.window,Gtk.FileChooserAction.OPEN,'Choose song','Cancel')
        chooser.set_current_folder(str(app.MUSIC if app.MUSIC.exists() else app.config.music_home()))
        filt=Gtk.FileFilter();filt.set_name('Audio files');filt.add_mime_type('audio/*');filt.add_pattern('*.webm');filt.add_pattern('*.opus');chooser.add_filter(filt)
        all_files=Gtk.FileFilter();all_files.set_name('All files');all_files.add_pattern('*');chooser.add_filter(all_files)
        response=chooser.run();filename=chooser.get_filename();chooser.destroy()
        if response!=Gtk.ResponseType.ACCEPT or not filename:return
        dialog=Gtk.Dialog(title='Keep part of this song',transient_for=self.window,modal=True)
        dialog.get_style_context().add_class('riffletto')
        dialog.add_buttons('Cancel',Gtk.ResponseType.CANCEL,'Save edited copy',Gtk.ResponseType.OK)
        box=dialog.get_content_area();box.set_spacing(10);box.set_border_width(16)
        box.add(Gtk.Label(label=Path(filename).name+'\nYour original file will be kept.'))
        fields=[Gtk.Entry(),Gtk.Entry()]
        player=Player(fields[0],fields[1]);box.add(player);player.load(filename)
        dialog.set_default_size(820,390);dialog.show_all()
        while dialog.run()==Gtk.ResponseType.OK:
            start,end=[x.get_text().strip() for x in fields]
            try:
                a=app.timestamp(start) or 0;b=app.timestamp(end)
                if b is not None and b<=a:raise ValueError('End must be after start.')
            except ValueError as e:self.error(e);continue
            app.STATE['busy']=True
            threading.Thread(target=app.edit_existing,args=(Path(filename),start,end),daemon=True).start();break
        dialog.destroy()
    def poll(self):
        search=app.STATE.get('search_progress',{});found=search.get('done',0);count=search.get('total',0)
        self.search_progress.set_fraction(found/count if count else 0)
        self.search_progress.set_text(f'{found}/{count} checked' if count else 'Ready')
        if self.artwork_total:
            self.artwork_progress.set_fraction(self.artwork_done/self.artwork_total)
            self.artwork_progress.set_text(f'{self.artwork_done}/{self.artwork_total} scanned · {self.artwork_missing} unavailable')
        progress=app.STATE['progress'];total=progress['total']
        if progress['processed']!=getattr(self,'_last_artwork_download',None):
            self._last_artwork_download=progress['processed']
            for row,(_,combo,_) in zip(app.STATE['rows'],self.editors):
                if combo.get_active()>0:self.refresh_artwork(row,combo.get_active()-1)
        fraction=min(1,(progress['processed']+progress.get('current_fraction',0)*.9)/total) if total else 0
        self.progress.set_fraction(fraction)
        self.progress.set_text(f"{progress['done']}/{total} songs downloaded · {fraction*100:.0f}%")
        received=progress.get('received_bytes',0)+progress.get('current_bytes',0)
        self.transfer_stats.set_text(f"{received/1000000:.1f} MB downloaded · {progress.get('speed',0)/1000000:.2f} MB/s")
        detail=[]
        if progress['skipped']:detail.append(f"{progress['skipped']} already in library")
        if progress['failed']:detail.append(f"{progress['failed']} failed")
        self.progress_detail.set_text(' · '.join(detail));self.progress_detail.set_visible(bool(detail))
        with app.LOCK:lines=[(n,line) for n,line in app.LOG if n>self.last_log]
        if lines:
            adj=self.terminal_scroll.get_vadjustment()
            follow=adj.get_value()+adj.get_page_size()>=adj.get_upper()-20
            buf=self.terminal.get_buffer()
            buf.insert(buf.get_end_iter(),'\n'.join(line for _,line in lines)+'\n')
            if buf.get_line_count()>2000:buf.delete(buf.get_start_iter(),buf.get_iter_at_line(buf.get_line_count()-2000))
            self.last_log=lines[-1][0]
            if follow:
                mark=buf.create_mark(None,buf.get_end_iter(),False);self.terminal.scroll_mark_onscreen(mark);buf.delete_mark(mark)
        busy=app.STATE['busy'];self.folder_button.set_sensitive(not busy);self.find.set_sensitive(not busy);self.download_button.set_sensitive(not busy and any(r['candidates'] for r in app.STATE['rows']))
        for preview,download_one,combo in getattr(self,'song_actions',[]):
            preview.set_sensitive(not busy);download_one.set_sensitive(not busy and combo.get_active()>0)
        self.scan_button.set_sensitive(not busy and not self.artwork_scanning and any(row['candidates'] for row in app.STATE['rows']))
        self.status.set_text(app.STATE['message'])
        self.choose_first.set_sensitive(not busy and any(r['candidates'] for r in app.STATE['rows']))
        self.input.set_editable(not busy);self.order.set_sensitive(not busy);self.import_button.set_sensitive(not busy)
        if self.searching and not busy:self.render();self.searching=False
        if not self.searching:
            for row,(entries,combo,status) in zip(app.STATE['rows'],self.editors):
                status.set_text(row['status']+('\n'+row['error'] if row.get('error') else ''))
                combo.set_sensitive(not busy and bool(row['candidates']))
                for entry in entries.values():entry.set_sensitive(not busy)
        return True
    def closing(self,*_):
        if app.STATE['busy']:
            self.error('A batch is still running. Please wait until it finishes before closing Riffletto.');return True
        return False

if __name__=='__main__':MusicShelf().run(None)
