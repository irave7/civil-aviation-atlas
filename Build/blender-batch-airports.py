#!/usr/bin/env python3
"""Build compact terminal pairs and editable airport studies from the offline catalogue.

Use Python 3.13 with bpy==5.2.5 and Shapely>=2.1,<3. The default job prioritizes large
hubs and then processes every documented terminal. It resumes from per-airport reports.
No Apple credentials, network, or project bundle edits are needed.
"""
import os
os.environ.setdefault('OMP_NUM_THREADS','2')
os.environ.setdefault('OPENBLAS_NUM_THREADS','2')

import argparse
import csv
import hashlib
import importlib.util
import json
import re
import sys
import time
import traceback
from pathlib import Path

import bpy
import shapely as geo
from mathutils import Vector

HERE = Path(__file__).resolve().parent
OUT = HERE.parents[2] / 'outputs' / '民航图鉴-1.9-Blender' / '机场'
SUPPLEMENT = HERE/'Catalogs/airport-terminal-supplements.json'
COVERAGE = HERE/'Catalogs/airport-coverage.csv'
PRIORITY = 'PEK PVG CAN SZX CTU TFU FOC HKG HND LHR JFK LAX DXB CDG FRA AMS SHA PKX SIN'.split()
spec = importlib.util.spec_from_file_location('airport_geometry',HERE/'blender-airport.py')
geo_model = importlib.util.module_from_spec(spec)
spec.loader.exec_module(geo_model)


def load(path,default):
    return json.loads(path.read_text()) if path.exists() else default


def save(path,data):
    tmp = path.with_suffix(f'.{os.getpid()}.tmp')
    tmp.write_text(json.dumps(data,ensure_ascii=False,sort_keys=True,indent=2)+'\n')
    tmp.replace(path)


def data(supplement):
    db = {f:geo_model.read(f) for f in ('airport-data','airport-site-layouts','airport-building-layouts','airport-runway-supplements')}
    locations = {a['id']:a for a in db['airport-data']['airports']}
    for item in load(HERE/'Catalogs/airport-directory-additions.json',{}).get('airports',[]):
        locations.setdefault(item['id'],item)
    runway_layer = load(HERE/'Catalogs/airport-runway-additions.json',{}).get('airports',{})
    for code,strips in runway_layer.items():
        if code in locations and strips:
            locations[code]['runways']=strips
    excluded=set()
    if COVERAGE.exists():
        with COVERAGE.open(encoding='utf-8-sig') as f:
            for row in csv.DictReader(f):
                if row.get('exclude')=='1':
                    excluded.add(row['id'])
                    continue
                if row['id'] not in locations:
                    locations[row['id']] = {**row,'lat':float(row['lat']),'lon':float(row['lon'])}
    db['airport-data']['airports'] = list(locations.values())
    layer = load(supplement,{})
    extra = layer.get('airports',{})
    sites = db['airport-site-layouts']['airports']
    buildings = db['airport-building-layouts']['airports']
    pavement = load(HERE/'Catalogs/airport-pavement-additions.json',{}).get('airports',{})
    for code,items in pavement.items():
        prior = {f['id'] for f in sites.get(code,[])+buildings.get(code,[])}
        for f in items:
            if f['kind'] not in ('apron','taxiway'):
                raise ValueError('Unexpected pavement feature: '+f['id'])
            if f['id'] not in prior:
                sites.setdefault(code,[]).append(f)
                prior.add(f['id'])
    for code,keys in layer.get('replaceIDs',{}).items():
        for source in (sites,buildings):
            if code in source:
                source[code] = [f for f in source[code] if f['id'] not in keys]
    for code,items in extra.items():
        prior = {f['id'] for f in sites.get(code,[])+buildings.get(code,[])}
        buildings.setdefault(code,[]).extend(f for f in items if f['id'] not in prior)
    # These generic studies are explicitly separate from recorded footprints.
    # A subsequently verified outline always takes precedence.
    studies=load(HERE/'Catalogs/airport-terminal-illustrations.json',{}).get('airports',{})
    general=load(HERE/'Catalogs/airport-ga-illustrations.json',{}).get('airports',{})
    if set(general).intersection(studies):
        raise ValueError('Overlapping teaching layers')
    for code,items in {**studies,**general}.items():
        existing = sites.get(code,[])+buildings.get(code,[])
        if not any(f.get('area') and f['kind']=='terminal' for f in existing):
            if code in general:
                # Mirror AirportSiteCatalog.runways' diagram coordinates only in the
                # editable study. Never export such placements as measured runways.
                airport=locations[code]
                if airport.get('civilUse')!='通用机场' or airport['type']!='small_airport':
                    raise ValueError('Not a civil fixed-wing field: '+code)
                for index,r in enumerate(airport['runways']):
                    if not all(r.get(k) is not None for k in ('lat','lon','heading')):
                        r.setdefault('lat',airport['lat']-230*index/110750)
                        r.setdefault('lon',airport['lon'])
                        r.setdefault('heading',int(re.match(r'\d+',r['id'])[0])*10)
                        r['status']='Illustration; position and heading schematic.'
            for item in items:
                if item.get('provenance')!='illustrative':
                    raise ValueError('Unlabelled illustration for '+code)
                buildings.setdefault(code,[]).append(item)
    rows = {}
    for code in locations:
        if code in excluded:
            continue
        features = sites.get(code,[])+buildings.get(code,[])
        if any(f.get('area') and f['kind']=='terminal' for f in features):
            rows[code] = features
    return db,locations,rows


def pair(out,key,objects,shell):
    inside = [o for o in objects if o.get('feature_id')==shell[0]['feature_id']
              and o.name.endswith(geo_model.INTERIOR_SUFFIXES)]
    pivot = shell[0].location.copy()
    sizes = dict(nodes=[o.name.rsplit('_',1)[-1] for o in shell+inside])
    try:
        for obj in shell+inside:
            obj.location=(0,0,0)
        for category,items in (('Shells',shell),('Interiors',inside)):
            if not items:
                raise ValueError('Missing part: '+key+' '+category)
            dest = out/category/(key+'.usdz')
            geo_model.select(items)
            geo_model.usd(dest)
            sizes[category] = dest.stat().st_size
    finally:
        for obj in shell+inside:
            obj.location=pivot
    if 'bay_xz' in shell[0]:
        sizes['bay'] = list(shell[0]['bay_xz'])
    return sizes


def build(out,code,db,digest):
    group,shells,info,_ = geo_model.assemble(code,db,compact=True)
    features = db['airport-site-layouts']['airports'].get(code,[])+db['airport-building-layouts']['airports'].get(code,[])
    source = {f['id']:f.get('provenance','osm') for f in features if f['kind']=='terminal'}
    info['terminal_provenance'] = source
    if any(key.startswith('ga-study-') for key in source):
        info['credits'] += ' | CAAC civil field catalog. Service room, strip position and heading illustrative.'
    elif 'illustrative' in source.values():
        info['credits'] += ' | Terminal layout is illustrative, not measured.'
    elif 'inferred' in source.values():
        info['credits'] += ' | Building footprint recorded, passenger-terminal use inferred.'
    bpy.context.scene['attribution'] = info['credits']
    bpy.context.scene['terminal_provenance'] = json.dumps(source,ensure_ascii=False)
    geo_model.setup(group)
    geo_model.overview(group,code)
    geo_model.select([])
    bpy.ops.wm.save_as_mainfile(filepath=str(out/'Projects'/(code+'.blend')),compress=True)
    objects = list(group.all_objects)
    parts = {}
    for fid,shell in shells.items():
        if not re.fullmatch(r'[A-Za-z0-9_.-]+',fid):
            raise ValueError('Invalid filename '+fid)
        parts[fid] = pair(out,code+'-'+fid,objects,shell)
    info['parts'] = parts
    info['signature'] = digest
    save(out/'Reports'/(code+'.json'),info)
    return info


def index(out):
    airports,bays,dupes = {},{},{}
    for path in sorted((out/'Reports').glob('*.json')):
        row = load(path,{})
        code = row['id']
        if row['filtered_terminal_ids']:
            dupes[code] = row['filtered_terminal_ids']
        ids = []
        for fid,item in row['parts'].items():
            ids.append(fid)
            if 'bay' in item:
                bays[code+'-'+fid] = item['bay']
        airports[code] = ids
    save(out/'BlenderSite-Duplicates.json',dupes)
    save(out/'BlenderSite-Bays.json',bays)
    save(out/'manifest.json',dict(airports=airports,airport_count=len(airports),
        terminal_count=sum(map(len,airports.values())),bay_count=len(bays)))


def templates(base):
    """Free-standing teaching models. Their local coordinates are never reported as observations."""
    from math import sin,cos,pi
    from shapely.affinity import scale
    out=base/'Templates'
    for directory in ('Shells','Interiors','Projects'):
        (out/directory).mkdir(parents=True,exist_ok=True)

    def wing(start,end,width):
        return geo.LineString([start,end]).buffer(width/2,cap_style='flat')

    def fingers(length,pier,positions):
        lobby = geo.box(-length/2,-27,length/2,27)
        return geo.union_all([lobby]+[wing((x,17),(x,pier),27) for x in positions])

    split = geo.union_all([geo.box(-74,-103,74,-45),wing((0,-52),(0,19),42),
                           wing((0,11),(-154,125),34),wing((0,11),(154,125),34)])
    rays = [geo.Point(0,0).buffer(68,quad_segs=14)]
    for i in range(5):
        angle = pi/2 + 2*pi*i/5
        rays.append(wing((0,0),(204*cos(angle),204*sin(angle)),39))
    shapes = [
        ('小型单层',8,geo.box(-45,-16,45,16)),
        ('直线长廊',13,geo.box(-105,-23,105,23)),
        ('T 形指廊',16,fingers(228,127,[0])),
        ('双指廊',18,fingers(280,152,[-104,104])),
        ('多指廊',20,fingers(412,182,[-165,-55,55,165])),
        ('Y 形分叉',22,split),
        ('放射式主楼',25,geo.union_all(rays)),
        ('椭圆卫星厅',15,scale(geo.Point(0,0).buffer(1,quad_segs=18),xfact=125,yfact=54))
    ]
    entries={}
    for i,(name,height,shape) in enumerate(shapes,1):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.context.preferences.filepaths.save_version=0
        geo_model.MATERIALS.clear()
        scene=bpy.context.scene
        scene.unit_settings.system='METRIC'
        scene.unit_settings.scale_length=1
        scene['attribution']='Atlas original illustrative layout. No real site reference.'
        group=geo_model.collection(scene.collection,'AtlasTerminal')
        key=f'template-{i:02d}'
        feature={'id':key,'heightM':height,'name':name+'示意'}
        shape=geo.orient_polygons(shape.simplify(.02))
        assert shape.geom_type=='Polygon' and not shape.interiors
        x0,y0,x1,y1=shape.bounds
        pivot=Vector(((x0+x1)/2,(y0+y1)/2,0))
        parts=geo_model.terminal(group,key,feature,shape,pivot,geo.Polygon(),compact=True)
        geo_model.setup(group)
        geo_model.overview(group,key)
        geo_model.select([])
        bpy.ops.wm.save_as_mainfile(filepath=str(out/'Projects'/(key+'.blend')),compress=True)
        record=pair(out,key,list(group.all_objects),parts)
        bounds=[v[2] for item in parts for v in item.bound_box]
        entries[key]=dict(name=name,height=round(max(bounds)-min(bounds),3),bay=record['bay'],
            outline=[[round(x-pivot.x,3),round(pivot.y-y,3)] for x,y in list(shape.exterior.coords)[:-1]])
    save(out/'BlenderSite-Templates.json',entries)


def previews(out,code,features,location):
    """Render the saved models without touching their materials, bays or model files."""
    from math import cos,radians
    directory = out/'Previews'
    directory.mkdir(exist_ok=True)
    info = load(out/'Reports'/(code+'.json'),{})
    bpy.ops.wm.open_mainfile(filepath=str(out/'Projects'/(code+'.blend')),load_ui=False)
    group = bpy.data.collections['AtlasAirport']
    scene = bpy.context.scene
    scene.render.threads_mode = 'FIXED'
    scene.render.threads = 2
    scene.render.resolution_x = 1440
    scene.render.resolution_y = 960
    scene.cycles.samples = 6
    east = 111319.49*cos(radians(location['lat']))
    shapes = {f['id']:geo.Polygon([((lon-location['lon'])*east,(lat-location['lat'])*110750)
                                   for lat,lon in f['points']]).buffer(0)
              for f in features if f['id'] in info['parts']}
    fid = 'r334919' if code=='LHR' and 'r334919' in shapes else max(shapes,key=lambda f:shapes[f].area)
    pivot = Vector(info['terminal_pivots'][fid])
    shape = shapes[fid]
    u,v = geo_model.layout_axes(code,shape)
    up = geo_model.UP
    direction = {'PEK':Vector((-.36,-1,.55)),'LHR':Vector((-.95,-.66,.58))}.get(code,-v-.32*u+.75*up)
    if shape.area<3000:
        canopy = next((o for o in group.all_objects if o.get('feature_id')==fid and o.name.endswith('_Portal')),None)
        if canopy:
            front = geo_model.xy((Vector(canopy.bound_box[0])+Vector(canopy.bound_box[6]))/2)
            direction = front.normalized()-.43*u+.49*up
    rot = (-direction).to_track_quat('-Z','Y')
    coords = [rot.inverted() @ (obj.matrix_world @ point.co - pivot) for obj in group.all_objects
              if obj.get('feature_id')==fid and obj.name.endswith(('_Roof','_Facade')) for point in obj.data.vertices]
    lo,hi = (Vector([op(p[i] for p in coords) for i in range(3)]) for op in (min,max))
    width = max(hi.x-lo.x,(hi.y-lo.y)*1.5)*1.17
    geo_model.frame(pivot+rot @ ((hi+lo)*.5),direction,width)
    geo_model.render(directory/(code+'-Terminal.png'))
    bay = info['parts'][fid].get('bay')
    if bay:
        for obj in list(group.all_objects):
            if obj.name.endswith('_Roof'):
                obj.hide_render = True
        target = pivot+Vector((bay[0],-bay[1],1.2))+3.2*u-1.6*v
        # A full-size hall's telephoto shot would end up outside the walls of
        # a service room. Shorten the focal length and keep the framing intact.
        sight = (-.50*u-v+.40*up).normalized()
        geo_model.frame(target,sight,18.2,True)
        for lens in (49,40,35,28,24,20,17,14,12,10):
            camera = target+sight*(18.2*lens/36)
            if shape.contains(geo.LineString([(target.x,target.y),(camera.x,camera.y)])):
                scene.camera.data.lens = lens
                scene.camera.location = camera
                break
        else:
            for obj in group.all_objects:
                if obj.name.endswith(('_Portal','_Facade')):
                    obj.hide_render=True
        geo_model.render(directory/(code+'-Inside.png'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('codes',nargs='*')
    parser.add_argument('--output',type=Path,default=OUT)
    parser.add_argument('--supplement',type=Path,default=SUPPLEMENT)
    parser.add_argument('--force',action='store_true')
    parser.add_argument('--worker',type=int,default=0,help='Zero-based shard number')
    parser.add_argument('--workers',type=int,default=1,help='Number of concurrent, independent shards')
    parser.add_argument('--index-only',action='store_true')
    parser.add_argument('--templates-only',action='store_true')
    parser.add_argument('--previews-only',action='store_true',help='Render saved Blender projects for selected airports')
    args = parser.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else None)
    if not 0<=args.worker<args.workers:
        parser.error('Worker number must be less than --workers')
    out=args.output.resolve()
    for directory in ('Shells','Interiors','Projects','Reports'):
        (out/directory).mkdir(parents=True,exist_ok=True)
    if args.templates_only:
        templates(out)
        return
    if args.index_only:
        index(out)
        return
    db,locations,rows = data(args.supplement)
    if args.previews_only:
        for code in args.codes or ('FOC','PEK','LHR'):
            previews(out,code,rows[code],locations[code])
        return
    priority = PRIORITY + sorted(rows,key=lambda code:(locations[code].get('civilUse')!='运输机场',code))
    order = list(dict.fromkeys(args.codes or [k for k in priority if k in rows]))
    order = [key for key in order if int.from_bytes(hashlib.sha256(key.encode()).digest()[:4],'big')%args.workers==args.worker]
    errors = {}
    algorithm = hashlib.sha256(Path(__file__).read_bytes()+(HERE/'blender-airport.py').read_bytes()).hexdigest()
    start = time.monotonic()
    for i,code in enumerate(order,1):
        try:
            if code not in rows:
                raise ValueError('No documented terminal: '+code)
            digest = hashlib.sha256(json.dumps([algorithm,rows[code],locations[code]],sort_keys=True).encode()).hexdigest()
            report = load(out/'Reports'/(code+'.json'),{})
            if not args.force and report.get('signature')==digest and (out/'Projects'/(code+'.blend')).is_file() and all(
                    (out/cat/f'{code}-{fid}.usdz').is_file() for cat in ('Shells','Interiors') for fid in report['parts']):
                continue
            result = build(out,code,db,digest)
            print(f'ATLAS {i}/{len(order)} {code} parts={len(result["parts"])} elapsed={time.monotonic()-start:.1f}',flush=True)
            if args.worker==0 and (i<=20 or i%25==0):
                index(out)
        except Exception as err:
            errors[code] = str(err)
            traceback.print_exc()
    index(out)
    if errors:
        raise RuntimeError(errors)


if __name__=='__main__':
    main()
