"""Desktop globe preview and portable mission catalog; no game launch API."""
import math, json, tkinter as tk
from tkinter import ttk, simpledialog, messagebox, filedialog
from pathlib import Path
DEFAULT = [dict(id='nacht',name='Nacht der Untoten',lat=49,lon=12,world='Earth'),dict(id='kino',name='Kino der Toten',lat=52.5,lon=13.4,world='Earth'),dict(id='origins',name='Origins',lat=49,lon=3,world='Earth'),dict(id='mob',name='Mob of the Dead',lat=37.8,lon=-122.4,world='Earth'),dict(id='mustafar',name='Mustafar',lat=15,lon=70,world='Galaxy'),dict(id='blackwing',name='Blackwing Station',lat=-25,lon=-40,world='Galaxy')]
def project(lat,lon,rotation):
    a,b=map(math.radians,(lat,lon-rotation)); return math.cos(a)*math.sin(b),-math.sin(a),math.cos(a)*math.cos(b)
def catalog(rows):
    ids=set(); result=[]
    for r in rows:
        r=dict(r); ident=r['id']; lat=float(r['lat']); lon=float(r['lon'])
        if not isinstance(ident,str) or not ident.strip() or ident in ids or not str(r['name']).strip() or not -90<=lat<=90 or not -180<=lon<=180 or r['world'] not in ('Earth','Galaxy'): raise ValueError('Invalid or duplicate map entry')
        ids.add(ident); r.update(lat=lat,lon=lon); result.append(r)
    return {'schema':1,'runtime_launch_supported':False,'maps':result}
def filter_maps(rows,mode,query=''):
    q=query.strip().casefold(); world='Galaxy' if mode=='Blackwing Galaxy' else 'Earth'
    return [r for r in rows if (mode=='BO7 Native' or r['world']==world) and q in (r['name']+' '+r.get('description','')).casefold()]

def merge_custom_maps(base_rows, custom_rows):
    """Merge imported catalog rows without replacing stock/default entries."""
    result=[dict(r) for r in base_rows]; by_id={str(r.get('id')):i for i,r in enumerate(result)}
    for source in custom_rows or ():
        row=dict(source); ident=str(row.get('id') or '').strip()
        if not ident or not str(row.get('name') or '').strip(): continue
        if row.get('world') not in ('Earth','Galaxy'):
            row['world']='Galaxy' if row.get('selector')=='galaxy' else 'Earth'
        row.setdefault('lat',0.0); row.setdefault('lon',0.0)
        row.setdefault('description','Imported custom map')
        row.setdefault('imported',True); row.setdefault('selectable',True)
        # Imported menu registrations are metadata. No row becomes playable without a verified backend.
        row.setdefault('playable',False); row.setdefault('native_loading_verified',False)
        if row.get('registration_kind') == 'hybrid_bo7_carrier_map':
            row['playable'] = False
            row['native_loading_verified'] = False
            row.setdefault('launch_modes', {})
            if ident in by_id:
                index = by_id[ident]
                merged = dict(result[index])
                # Keep the existing map card's title, globe position and artwork unless
                # the new registration provides a replacement. Package metadata is additive.
                for key in ('package_path','hybrid_host_map','registration_kind','launch_modes',
                            'session_options','loading_status','status','selector_style','menu_styles',
                            'selectable','playable','native_loading_verified'):
                    if key in row:
                        merged[key] = row[key]
                if row.get('description'):
                    merged['description'] = row['description']
                if row.get('artwork_path'):
                    merged['artwork_path'] = row['artwork_path']
                merged['id'] = ident
                merged['playable'] = False
                merged['native_loading_verified'] = False
                merged['hybrid_host_map'] = row.get('hybrid_host_map')
                result[index] = merged
                continue
            row['playable'] = False
            row['native_loading_verified'] = False
        if ident in by_id and not result[by_id[ident]].get('imported'):
            ident='custom_'+ident; row['id']=ident
            suffix=2
            while ident in by_id:
                ident=f'custom_{row.get("source_id", row.get("id", "map"))}_{suffix}'; row['id']=ident; suffix+=1
        if ident in by_id: result[by_id[ident]]=row
        else: by_id[ident]=len(result); result.append(row)
    return result


def load_hybrid_registry(path=None):
    """Read staged hybrid selector metadata from the project data catalog."""
    if path is None:
        path = Path(__file__).resolve().parents[1] / 'data' / 'world_selector_hybrid_maps.json'
    try:
        document = json.loads(Path(path).read_text(encoding='utf-8-sig'))
    except FileNotFoundError:
        return []
    if document.get('schema') != 'blackwing.world-selector-hybrid-registry/1':
        raise ValueError('Unsupported hybrid map selector registry schema')
    rows = document.get('maps')
    if not isinstance(rows, list):
        raise ValueError('Hybrid selector registry must contain a maps list')
    return [dict(row) for row in rows if isinstance(row, dict)]

# Places for installed maps that are not in DEFAULT: (word in the map's key or title, latitude, longitude).
PLACES = [('naboo',35,20),('tantive',5,-90),('giant',51,17),('harvest',42,-70.7)]
def place_for(rows, key, label):
    """Coordinates for an installed map: exact catalog ID, else a catalog ID / PLACES word in its key or title."""
    import re
    for r in rows:
        if str(r.get('id','')).casefold()==key.casefold(): return r['lat'],r['lon']
    words=set(re.findall(r'[a-z0-9]+',(key+' '+label).casefold()))
    for r in rows:
        if str(r.get('id','')).casefold() in words: return r['lat'],r['lon']
    for word,lat,lon in PLACES:
        if word in words: return lat,lon
    return 0.0,0.0
def merge_installed(rows, installed):
    """Prefer live imported-map bundle entries; take coordinates from the catalog (by ID or by name)."""
    result=[]; used=set()
    for item in installed:
        key=str(item.get('key') or item.get('id') or '').strip()
        if not key: continue
        label=str(item.get('title') or item.get('name') or key)
        text=(key+' '+label).casefold()
        lat,lon=place_for(rows,key,label)
        while (lat,lon) in used: lon=(lon+12+180)%360-180   # two versions of one map: side by side, both clickable
        used.add((lat,lon))
        galaxy=any(w in text for w in ('blackwing','mustafar','naboo','tantive','exegol','star wars','galaxy'))
        result.append({'id':key,'name':label,'lat':lat,'lon':lon,
                       'world':'Galaxy' if galaxy else 'Earth','description':item.get('bo7_title','Installed custom map'),
                       'installed':True,'host_map':item.get('bo7map','')})
    return result

def installed_maps(kronos=None):
    """Read the live Kronos imported-map bundle only; staging catalogs are not called installed."""
    try:
        import sys
        from pathlib import Path
        tools_dir=str(Path(__file__).resolve().parent)
        if tools_dir not in sys.path: sys.path.insert(0,tools_dir)
        import map_pick
        _bundle,live=map_pick.find_bundle(kronos)
        if not live: return []
        return merge_installed(DEFAULT,map_pick.list_maps(kronos))
    except (ImportError,OSError,ValueError,KeyError,TypeError):
        return []
def stars():
    import random
    rng=random.Random(42)
    return [(rng.random(),rng.random(),rng.choice((1,1,2))) for _ in range(100)]
# Original simplified geographic silhouettes (not survey-grade cartography).
LAND = [
 [(72,-165),(70,-105),(80,-70),(58,-55),(48,-65),(44,-82),(25,-80),(18,-90),(30,-115),(50,-130),(60,-165)],
 [(12,-81),(10,-60),(-5,-35),(-23,-43),(-55,-68),(-40,-75),(-10,-80)],
 [(60,-52),(82,-60),(83,-20),(70,-20)],
 [(36,-10),(44,-10),(58,5),(71,30),(65,70),(75,105),(65,170),(48,145),(35,130),(20,105),(8,105),(22,75),(8,77),(25,55),(40,35),(36,15)],
 [(35,-7),(37,32),(12,50),(-35,20),(-28,12),(5,-15),(15,-17)],
 [(-12,130),(-15,145),(-39,150),(-35,115),(-22,114)],
 [(-72,-180),(-65,-90),(-70,0),(-65,90),(-72,180),(-90,180),(-90,-180)]
]
def angle_delta(current,target):
    return (target-current+180)%360-180

def land_at(lat,lon):
    for poly in LAND:
        inside=False
        for (a,b),(c,d) in zip(poly,poly[1:]+poly[:1]):
            if (a>lat)!=(c>lat) and lon < (d-b)*(lat-a)/(c-a)+b:inside=not inside
        if inside:return True
    return False

def surface_color(x,y,rotation):
    z=math.sqrt(max(0,1-x*x-y*y)); lat=math.degrees(math.asin(-y)); lon=(math.degrees(math.atan2(x,z))+rotation+180)%360-180
    base=(65,91,65) if land_at(lat,lon) else (15,52,85)
    if abs(lat)>72:base=(156,177,185)
    light=.38+.62*max(0,(-.35*x-.35*y+.87*z))
    cloud=math.sin(math.radians(lon*3+lat*5))+math.cos(math.radians(lon*7-lat*3))
    if cloud>1.55:base=tuple(int(v*.65+180*.35) for v in base)
    return '#'+''.join(f'{int(v*light):02x}' for v in base)

class Selector:
    def __init__(self, parent, imported_maps=None, launch_callback=None):
        self.win=tk.Toplevel(parent); self.win.title('Blackwing World Selector'); self.win.geometry('980x690'); self.rotation=0; self.rows=merge_custom_maps(DEFAULT, installed_maps()+load_hybrid_registry()+list(imported_maps or [])); self.mode=tk.StringVar(value='BO2 World'); self.selected=None; self.zoom=1.0; self.search=tk.StringVar(); self.session_type=tk.StringVar(value='solo'); self.launch_callback=launch_callback; self.cover_image=None; self.spin=False; self.timer=None; self.flight=None; self.win.protocol("WM_DELETE_WINDOW",self.close)
        bar=ttk.Frame(self.win); bar.pack(fill='x'); modes=ttk.Combobox(bar,textvariable=self.mode,values=('BO2 World','Blackwing Galaxy','BO1 Classic','BO7 Native'),state='readonly'); modes.pack(side='left'); modes.bind('<<ComboboxSelected>>',lambda e:self.refresh())
        for label,fn in [('Add map',self.add),('Edit map',self.edit),('Auto rotate',self.toggle_spin),('Reset view',self.reset),('Remove map',self.remove),('Import catalog',self.load),('Export catalog',self.save)]: ttk.Button(bar,text=label,command=fn).pack(side='left')
        self.cv=tk.Canvas(self.win,bg='#080d17',highlightthickness=0); self.cv.pack(side='left',fill='both',expand=True); self.cv.bind('<Configure>',lambda e:self.draw()); self.cv.bind('<ButtonPress-1>',self.press); self.cv.bind('<B1-Motion>',self.drag)
        self.launch_mode=tk.StringVar(value='host_map')
        side=ttk.Frame(self.win,padding=8); side.pack(side='right',fill='y'); ttk.Entry(side,textvariable=self.search).pack(fill='x'); self.search.trace_add('write',lambda *_:self.refresh()); self.list=tk.Listbox(side,width=28,height=14); self.list.pack(fill='both',expand=True); self.list.bind('<<ListboxSelect>>',self.pick); self.cover=ttk.Label(side,text='No map artwork available',anchor='center'); self.cover.pack(fill='x',pady=5); self.info=ttk.Label(side,text='Official game menus remain untouched. Custom map launch requires a verified backend.',wraplength=240,justify='left'); self.info.pack(fill='x'); ttk.Label(side,text='Session type').pack(anchor='w',pady=(8,0)); choices=ttk.Frame(side); choices.pack(fill='x'); ttk.Radiobutton(choices,text='Solo',value='solo',variable=self.session_type).pack(side='left'); ttk.Radiobutton(choices,text='Private co-op',value='private_coop',variable=self.session_type).pack(side='left'); ttk.Label(side,text='Map launch mode').pack(anchor='w',pady=(7,0)); launch=ttk.Frame(side); launch.pack(fill='x'); ttk.Radiobutton(launch,text='Host Map Mode',value='host_map',variable=self.launch_mode,command=self.update_launch_status).pack(side='left'); ttk.Radiobutton(launch,text='Original Map Mode',value='original_map',variable=self.launch_mode,command=self.update_launch_status).pack(side='left'); self.launch_note=ttk.Label(side,text='Host Map Mode requires an existing BO7 map; Original Map Mode is blocked until a native loader is verified.',wraplength=240,justify='left'); self.launch_note.pack(fill='x'); self.play_button=ttk.Button(side,text='Play — backend unavailable',state='disabled',command=self.play_selected); self.play_button.pack(fill='x',pady=8); self.win.bind('<Left>',lambda e:self.turn(-10)); self.win.bind('<Right>',lambda e:self.turn(10)); self.cv.bind('<MouseWheel>',lambda e:self.change_zoom(0.1 if e.delta>0 else -0.1)); self.win.bind('<plus>',lambda e:self.change_zoom(.1)); self.win.bind('<minus>',lambda e:self.change_zoom(-.1)); self.refresh()
    def change_zoom(self,d):
        self.zoom=max(.65,min(1.2,self.zoom+d)); self.draw()
    def reset(self):
        self.rotation=0; self.zoom=1; self.draw()
    def toggle_spin(self):
        self.spin=not self.spin
        if self.spin:self.tick()
        elif self.timer is not None:self.win.after_cancel(self.timer);self.timer=None
    def tick(self):
        if self.spin and self.win.winfo_exists():
            self.turn(1); self.timer=self.win.after(120,self.tick)
    def close(self):
        for timer in (self.timer,self.flight):
            if timer is not None:self.win.after_cancel(timer)
        self.win.destroy()
    def remove(self):
        if self.selected and messagebox.askyesno('Remove map','Remove this catalog entry? No game files are deleted.',parent=self.win):
            self.rows.remove(self.selected);self.refresh()
    def fly(self,target):
        self.flight=None
        delta=angle_delta(self.rotation,target)
        if abs(delta)<1:self.rotation=target;self.draw();return
        self.turn(delta*.28);self.flight=self.win.after(35,lambda:self.fly(target))
    def edit(self):
        if not self.selected:return
        r=self.selected
        name=simpledialog.askstring('Map','Map name',initialvalue=r['name'],parent=self.win)
        if not name or not name.strip():return
        lat=simpledialog.askfloat('Map','Latitude',initialvalue=r['lat'],minvalue=-90,maxvalue=90,parent=self.win)
        if lat is None:return
        lon=simpledialog.askfloat('Map','Longitude',initialvalue=r['lon'],minvalue=-180,maxvalue=180,parent=self.win)
        if lon is None:return
        desc=simpledialog.askstring('Map','Description',initialvalue=r.get('description',''),parent=self.win)
        if desc is None:return
        r.update(name=name.strip(),lat=lat,lon=lon,description=desc); self.refresh()
    def refresh(self):
        self.visible=filter_maps(self.rows,self.mode.get(),self.search.get()); self.list.delete(0,'end'); self.selected=None
        for r in self.visible:self.list.insert('end',r['name'])
        self.draw()
    def turn(self,d):self.rotation=(self.rotation+d)%360; self.draw()
    def press(self,e):self.last=e.x
    def drag(self,e):self.turn((self.last-e.x)*.5); self.last=e.x
    def pick(self,e=None):
        if self.list.curselection():self.choose(self.list.curselection()[0])
    def choose(self,i):
        r=self.visible[i]; self.selected=r;
        if self.spin:self.toggle_spin()
        if self.flight is not None:self.win.after_cancel(self.flight)
        self.fly(r['lon']); self.info.configure(text=r['name']+'\n'+r.get('description','')+'\n\n'+r.get('loading_status','Imported metadata; native loading unverified.')+'\n\nSolo and private co-op choices are menu metadata only.'); self._show_artwork(r); self.list.selection_clear(0,'end'); self.list.selection_set(i); self.draw()
        self.update_launch_status()
    def update_launch_status(self):
        row=self.selected or {}
        modes=row.get('launch_modes') or {}
        mode=modes.get(self.launch_mode.get(),{})
        if self.launch_mode.get()=='host_map':
            available=bool(mode.get('available'))
            text=(mode.get('status') or 'Host Map Mode is not registered for this map.') if available else 'Host Map Mode is not registered for this map.'
        else:
            text=mode.get('status') or 'Original Map Mode is blocked until a compatible native loader is verified.'
        self.launch_note.configure(text=text+' Play remains disabled until a compatible launch backend is verified.')
    def _show_artwork(self,row):
        self.cover_image=None
        path=row.get('artwork_path')
        if path:
            try:
                self.cover_image=tk.PhotoImage(file=path)
                self.cover.configure(image=self.cover_image,text='')
                return
            except (tk.TclError,OSError):
                pass
        self.cover.configure(image='',text='Original artwork not found')
    def play_selected(self):
        if not self.selected or not self.selected.get('playable') or not self.selected.get('native_loading_verified'):
            messagebox.showinfo('Launch unavailable','This map has no verified native loading backend. It remains selectable in the catalog, but Play is disabled.',parent=self.win)
            return
        if self.launch_callback:
            self.launch_callback(self.selected,self.session_type.get(),self.launch_mode.get())
    def draw(self):
        c=self.cv;c.delete('all'); w,h=c.winfo_width(),c.winfo_height(); x,y=w/2,h/2; R=max(10,min(w,h)*.40*self.zoom)
        if self.mode.get() in ('BO1 Classic','BO7 Native'):
            c.create_text(x,y,text=self.selected['name'] if self.selected else 'Select a mission',fill='white',font=('Segoe UI',20));return
        for sx,sy,sz in stars():
            c.create_oval(sx*w,sy*h,sx*w+sz,sy*h+sz,fill='#8799b4',outline='')
        for halo in (12,8,4):
            c.create_oval(x-R-halo,y-R-halo,x+R+halo,y+R+halo,outline='#24465e')
        c.create_oval(x-R,y-R,x+R,y+R,fill='#132e48',outline='#79c4ed',width=2)
        for f in range(9,0,-1):
            rr=R*f/10; c.create_oval(x-rr,y-rr,x+rr,y+rr,fill=f'#{18+f:02x}{45+f:02x}{70+f:02x}',outline='')
        if self.mode.get()=='BO2 World':
            step=max(4,int(R/45))
            for dy in range(-int(R),int(R),step):
                for dx in range(-int(R),int(R),step):
                    a,b=(dx+step/2)/R,(dy+step/2)/R
                    if a*a+b*b<=.97:
                        c.create_rectangle(x+dx,y+dy,x+dx+step,y+dy+step,fill=surface_color(a,b,self.rotation),outline='')
        for lat in range(-60,61,30):self.line([(lat,lon) for lon in range(-180,181,3)],x,y,R)
        for lon in range(-180,180,30):self.line([(lat,lon) for lat in range(-90,91,3)],x,y,R)
        for i,r in enumerate(self.visible):
            a,b,z=project(r['lat'],r['lon'],self.rotation)
            if z<0:continue
            px,py=x+R*a,y+R*b; tag='map'+str(i); c.create_oval(px-6,py-6,px+6,py+6,fill='#ffffff' if r is self.selected else '#ffb74d',outline='#ff9800',width=2,tags=tag); c.create_text(px+9,py-9,text=r['name'],anchor='w',fill='white',tags=tag);c.tag_bind(tag,'<Button-1>',lambda e,j=i:self.choose(j))
    def line(self,points,x,y,R):
        prev=None
        for lat,lon in points:
            a,b,z=project(lat,lon,self.rotation); p=(x+R*a,y+R*b) if z>=0 else None
            if p and prev:self.cv.create_line(*prev,*p,fill='#345b72')
            prev=p
    def add(self):
        name=simpledialog.askstring('Map','Map name',parent=self.win)
        if not name:return
        lat=simpledialog.askfloat('Map','Latitude',minvalue=-90,maxvalue=90,parent=self.win);lon=simpledialog.askfloat('Map','Longitude',minvalue=-180,maxvalue=180,parent=self.win)
        if lat is None or lon is None:return
        import uuid
        self.rows.append(dict(id=uuid.uuid4().hex,name=name,lat=lat,lon=lon,world='Galaxy' if self.mode.get()=='Blackwing Galaxy' else 'Earth'));self.refresh()
    def save(self):
        p=filedialog.asksaveasfilename(parent=self.win,defaultextension='.json',filetypes=[('JSON','*.json')]);
        if p:Path(p).write_text(json.dumps(catalog(self.rows),indent=2),encoding='utf-8')
    def load(self):
        p=filedialog.askopenfilename(parent=self.win,filetypes=[('JSON','*.json')]);
        if p:
            try:self.rows=catalog(json.loads(Path(p).read_text(encoding='utf-8'))['maps'])['maps'];self.refresh()
            except (ValueError,KeyError,TypeError,OSError) as e:messagebox.showerror('Catalog',str(e),parent=self.win)
def open_selector(parent):return Selector(parent)
