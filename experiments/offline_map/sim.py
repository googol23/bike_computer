#!/usr/bin/env python3
"""Independent offline GPX / OSM RGB565 map experiment."""
import argparse, math, json, struct, xml.etree.ElementTree as ET
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
T=256
BG=(231,235,224)
def project(lat,lon,z):
    n=T*2**z; lat=max(-85.05112878,min(85.05112878,lat))
    return ((lon+180)/360*n,(1-math.asinh(math.tan(math.radians(lat)))/math.pi)/2*n)
def route(path):
    root=ET.parse(path).getroot(); segments=[]
    for seg in root.findall('.//{*}trkseg'):
        pts=[(float(p.attrib['lat']),float(p.attrib['lon'])) for p in seg.findall('{*}trkpt')]
        if pts: segments.append(pts)
    if not segments: raise ValueError('No GPX track points')
    return segments
def rgb565(im):
    return b''.join(struct.pack('<H',((r>>3)<<11)|((g>>2)<<5)|(b>>3)) for r,g,b in im.convert('RGB').getdata())
def decode(data):
    if len(data)!=T*T*2: raise ValueError('Invalid tile size')
    return Image.frombytes('RGB',(T,T),bytes(c for (v,) in struct.iter_unpack('<H',data) for c in (((v>>11)&31)*255//31,((v>>5)&63)*255//63,(v&31)*255//31)))
def tilepath(root,z,x,y): return root/str(z)/str(x)/(str(y)+'.rgb565')
def needed(segs,z):
    keys=set()
    for seg in segs:
        pp=[project(*p,z) for p in seg]
        for a,b in zip(pp,pp[1:]+pp[-1:]):
            steps=max(1,math.ceil(max(abs(a[0]-b[0]),abs(a[1]-b[1]))/128))
            for i in range(steps+1):
                x=int((a[0]+(b[0]-a[0])*i/steps)//T); y=int((a[1]+(b[1]-a[1])*i/steps)//T)
                keys.update((x+dx,y+dy) for dx in (-1,0,1) for dy in (-1,0,1))
    return keys
def prepare(args):
    import osmium
    segs=[s for p in args.routes for s in route(p)]; root=Path(args.tiles); zooms=args.zoom
    keys={z:needed(segs,z) for z in zooms}; features={z:{} for z in zooms}
    class Handler(osmium.SimpleHandler):
        def way(self,w):
            t=w.tags; highway=t.get('highway'); water=t.get('waterway'); land=t.get('landuse'); natural=t.get('natural'); building=t.get('building')
            if highway: kind='road'; style=highway
            elif water: kind='waterline'; style=water
            elif w.is_closed() and (land or natural or building or t.get('leisure')=='park'):
                kind='area'; style='building' if building else ('water' if natural=='water' else 'green' if land in ('forest','grass','meadow','recreation_ground') or natural in ('wood','scrub','grassland') or t.get('leisure')=='park' else 'other')
                if style=='other': return
            else: return
            if any(not n.location.valid() for n in w.nodes): return
            coords=[(n.lat,n.lon) for n in w.nodes]
            if len(coords)<2:return
            for z in zooms:
                pp=[project(*p,z) for p in coords]; xs,ys=zip(*pp); x0,x1=int(min(xs)//T),int(max(xs)//T); y0,y1=int(min(ys)//T),int(max(ys)//T)
                for x,y in keys[z]:
                    if x0-1<=x<=x1+1 and y0-1<=y<=y1+1: features[z].setdefault((x,y),[]).append((kind,style,pp))
    Handler().apply_file(args.osm,locations=True,idx='flex_mem')
    for z in zooms:
        for x,y in sorted(keys[z]):
            im=Image.new('RGB',(T,T),BG); d=ImageDraw.Draw(im); fs=features[z].get((x,y),[])
            for kind,style,pp in sorted(fs,key=lambda f: {'area':0,'waterline':1,'road':2}[f[0]]):
                p=[(a-x*T,b-y*T) for a,b in pp]
                if kind=='area': d.polygon(p,fill={'building':'#c9c4bb','water':'#a8cfe1','green':'#b8d5ac'}[style])
                elif kind=='waterline': d.line(p,fill='#8abbd4',width=2)
                else:
                    width=5 if style in ('primary','secondary','trunk','motorway') else 3 if style in ('residential','tertiary','unclassified') else 2
                    d.line(p,fill='#aaa99e',width=width+2); d.line(p,fill='#fffdf7' if width>2 else '#d3b88f',width=width)
            path=tilepath(root,z,x,y);path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(rgb565(im))
        print(z,len(keys[z]),'tiles')
    root.mkdir(exist_ok=True,parents=True);(root/'manifest.json').write_text(json.dumps({'zooms':zooms,'source':str(args.osm),'format':'RGB565 little endian','attribution':'© OpenStreetMap contributors'},indent=2))
def simulate(args):
    try:
        import tkinter as tk
        from PIL import ImageTk
    except ModuleNotFoundError as exc:
        if exc.name != 'tkinter':
            raise
        raise SystemExit('The simulator GUI requires Tkinter. On Debian/Ubuntu install python3-tk (matching your Python version). Map preparation does not require Tkinter.') from exc
    from functools import lru_cache
    segs=route(args.route); pts=[p for s in segs for p in s]; root=Path(args.tiles); z=args.zoom; playing=False; full=False
    @lru_cache(maxsize=8)
    def load(z,x,y):
        p=tilepath(root,z,x,y)
        if p.exists():return decode(p.read_bytes())
        im=Image.new('RGB',(T,T),'#565656');ImageDraw.Draw(im).text((8,8),'NO MAP TILE',fill='white');return im
    win=tk.Tk();win.title('Offline bike computer simulator'); canvas=tk.Label(win);canvas.pack(); controls=tk.Frame(win);controls.pack(); pos=tk.Scale(win,from_=0,to=len(pts)-1,orient='horizontal',length=320,label='GPX point');pos.pack()
    def toggle():
        nonlocal playing;playing=not playing
    def zoom(delta):
        nonlocal z;z=max(0,min(22,z+delta));draw()
    def layout():
        nonlocal full;full=not full;draw()
    for label,cmd in [('Play / pause',toggle),('−',lambda:zoom(-1)),('+',lambda:zoom(1)),('Map width',layout)]:tk.Button(controls,text=label,command=cmd).pack(side='left')
    def draw():
        i=int(pos.get()); lat,lon=pts[i]; cx,cy=project(lat,lon,z); w,h=(310 if full else 155),208; left=int(cx-w/2);top=int(cy-h/2); view=Image.new('RGB',(w,h),BG)
        for x in range(left//T,(left+w-1)//T+1):
            for y in range(top//T,(top+h-1)//T+1):view.paste(load(z,x,y),(x*T-left,y*T-top))
        d=ImageDraw.Draw(view)
        for s in segs:
            pp=[(a-left,b-top) for a,b in (project(*p,z) for p in s)]
            if len(pp)>1:d.line(pp,fill='white',width=6);d.line(pp,fill='#1475df',width=3)
        mx,my=cx-left,cy-top;d.ellipse((mx-5,my-5,mx+5,my+5),fill='#e53935',outline='white',width=2)
        mpp=math.cos(math.radians(lat))*2*math.pi*6378137/(T*2**z); meters=50 if mpp*50>=50 else 20; length=min(w-12,round(meters/mpp)); meters=length*mpp;d.line((6,h-15,6+length,h-15),fill='black',width=3);d.text((6,h-29),f'{meters:.0f} m',fill='black')
        im=Image.new('RGB',(320,480),'#14191f');im.paste(view,(5,174));d=ImageDraw.Draw(im)
        def text(x,y,s,size=16):
            try:f=ImageFont.truetype('DejaVuSans.ttf',size)
            except OSError:f=ImageFont.load_default()
            d.text((x,y),s,font=f,fill='white')
        text(105,10,'--',48);text(135,63,'km/h',13);text(10,89,'TIMER');text(170,89,'DISTANCE');text(10,112,'--:--',24);text(170,112,'-- km',24);text(10,148,'GPS sim');text(170,148,'Rec: Ready')
        if not full:text(170,185,'NORTH UP');text(170,220,f'Point {i+1}/{len(pts)}',14);text(170,245,f'Zoom {z}',14);text(170,275,'GPX replay',14)
        for x,s in [(5,'Routes'),(110,'HR'),(215,'Ride')]:d.rounded_rectangle((x,387,x+100,443),radius=7,fill='#343c46');text(x+12,404,s)
        text(5,455,'© OpenStreetMap contributors',12);canvas.image=ImageTk.PhotoImage(im);canvas.configure(image=canvas.image)
    def tick():
        nonlocal playing
        if playing:
            i=int(pos.get());pos.set(min(i+1,len(pts)-1));playing=i<len(pts)-1
        draw();win.after(300,tick)
    tick();win.mainloop()
def main():
    p=argparse.ArgumentParser();sub=p.add_subparsers(dest='cmd',required=True);a=sub.add_parser('prepare');a.add_argument('--osm',required=True);a.add_argument('--routes',nargs='+',required=True);a.add_argument('--tiles',default='tiles');a.add_argument('--zoom',nargs='+',type=int,default=[15,16,17]);a.set_defaults(fn=prepare);a=sub.add_parser('simulate');a.add_argument('--route',required=True);a.add_argument('--tiles',default='tiles');a.add_argument('--zoom',type=int,default=16);a.set_defaults(fn=simulate);args=p.parse_args();args.fn(args)
if __name__=='__main__':main()
