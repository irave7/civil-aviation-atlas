"""Assemble the current Blender snapshot. Pack individual USDZ records, never expand a whole airport on device."""
import csv
import json
import hashlib
import sys
import tempfile
import zlib
from collections import Counter
from pathlib import Path

base = Path(__file__).resolve().parent
catalog = base/'Catalogs'
app = base.parent/'App/Resources'
root = Path(sys.argv[1])
site, planes = root/'机场', root/'客机'

def read(path):
    return json.loads(path.read_text())

def write(path,data):
    path.write_text(json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(',',':'))+'\n')

def pack(target, files, prefix):
    entries = {}
    chunk = bytearray()
    number = 0
    for key, path in sorted(files.items()):
        data = path.read_bytes()
        assert data.startswith(b'PK') and 256 < len(data) < 16*1024**2, path
        packed = zlib.compress(data, 6)
        if len(chunk)+len(packed) > 24*1024**2:
            (target/f'{prefix}-{number}.bin').write_bytes(chunk)
            number += 1
            chunk.clear()
        entries[key] = dict(chunk=number, offset=len(chunk), packed=len(packed), size=len(data),
                            sha256=hashlib.sha256(data).hexdigest())
        chunk.extend(packed)
    assert chunk
    (target/f'{prefix}-{number}.bin').write_bytes(chunk)
    print(prefix, len(entries), 'USDZ in', number+1, 'chunks')
    return entries

def generate(target):
    profiles = read(planes/'aircraft-manifest.json')
    assert len(profiles) == len({p['id'] for p in profiles}) == 49
    for p in profiles:
        assert sum(p['seatsByDeck']) == p['seatCount']
        assert (p['deckCount']==2) == bool(p.get('upperInteriorCamera'))
        assert (planes/p['file']).with_suffix('.blend').exists()
    entries = pack(target, {p['id']:planes/p['file'] for p in profiles},'BlenderAircraft')
    write(target/'BlenderAircraft-Index.json',dict(profiles=profiles,entries=entries))
    supp = read(catalog/'airport-terminal-supplements.json')
    demo = read(catalog/'airport-terminal-illustrations.json')['airports']
    public = supp['airports']
    paving = read(catalog/'airport-pavement-additions.json')['airports']
    assert not set(demo).intersection(public)
    coverage = [r for r in csv.DictReader((catalog/'airport-coverage.csv').open(encoding='utf-8-sig'))
                if r['exclude'] != '1']
    by_id = {r['id']:r for r in coverage}
    assert len(by_id)==len(coverage)
    assert set(demo) == {a for a in by_id if by_id[a]['status']=='missing'}
    general = read(catalog/'airport-ga-illustrations.json')['airports']
    assert len(general) == 180 and not set(general).intersection(set(by_id) | set(public))
    demo.update(general)
    directory = read(catalog/'airport-directory-additions.json')['airports']
    all_airports = read(app/'airport-data.json')['airports'] + directory
    assert len(all_airports) == len({a['id'] for a in all_airports})
    assert set(by_id) <= {a['id'] for a in all_airports}
    features = [read(app/f'airport-{layer}-layouts.json')['airports'] for layer in ['site','building']]
    replace = supp.get('replaceIDs',{})
    duplicates = read(site/'BlenderSite-Duplicates.json')
    models = read(site/'manifest.json')['airports']
    bays = read(site/'BlenderSite-Bays.json')
    assert set(by_id) | set(general) <= set(models), sorted((set(by_id) | set(general))-set(models))
    files, extents, kinds = {}, {}, {}
    from math import radians,cos
    references = {a['id']:a for a in all_airports}
    strips = read(app/'airport-runway-supplements.json')['airports']
    updated = read(catalog/'airport-runway-additions.json')['airports']
    for code in by_id:
        runways = updated.get(code) or references[code].get('runways') or strips.get(code,[])
        assert any(all(r.get(k) is not None for k in ('lat','lon','heading')) for r in runways), code
    for a,ids in models.items():
        assert ids and (site/'Projects'/f'{a}.blend').is_file()
        retained = [f for layer in features for f in layer.get(a,[]) if f['id'] not in replace.get(a,[])]
        raw = retained+public.get(a,[])+demo.get(a,[])
        rows = {f['id']:f for f in raw if f['kind']=='terminal' and f['area'] and f['id'] not in duplicates.get(a,[])}
        assert set(ids)==set(rows), (a, set(ids)^set(rows))
        assert any(a+'-'+i in bays for i in ids), ('No viewing point', a)
        kinds[a] = 'generalIllustrative' if a in general else 'illustrative' if a in demo else 'inferred' if any(f.get('provenance')=='inferred' for f in rows.values()) else 'footprint'
        for i in ids:
            lat,lon = zip(*rows[i]['points'])
            key = a+'-'+i
            extents[key] = [round((max(lon)-min(lon))*111319.49*cos(radians(references[a]['lat'])),3),
                            round((max(lat)-min(lat))*110750,3)]
            assert min(extents[key])>0
            files[key] = site/'Shells'/f'{key}.usdz'
            files['Inside-'+key] = site/'Interiors'/f'{key}.usdz'
    assert set(bays) <= set(extents)
    entries = pack(target,files,'BlenderSite')
    write(target/'BlenderSite-Index.json',dict(entries=entries,bays=bays,extents=extents))
    layout = {**public, **demo}
    for code, features in paving.items():
        assert not any(t['kind'] not in ('taxiway','apron') for t in features)
        layout[code] = layout.get(code, []) + features
    write(target/'BlenderSite-Layout.json',dict(updatedAt=supp['updatedAt'],source=supp['source'],
        airports=layout,kinds=kinds,replaceIDs=replace,duplicates=duplicates))
    write(target/'BlenderSite-Runways.json',read(catalog/'airport-runway-additions.json'))
    write(target/'BlenderSite-Directory.json',dict(airports=directory))
    summary = root/'清单'
    summary.mkdir(exist_ok=True)
    with (summary/'App建模明细.csv').open('w',encoding='utf-8-sig') as file:
        dest=csv.writer(file)
        dest.writerow(['机场ID','名称','范围','外观依据','内外模型组数','候机区视点数','Blender 工程'])
        for a in sorted(models):
            r=references[a]
            dest.writerow([a,r.get('localizedName') or r['name'],by_id.get(a,{}).get('scope','通航' if r.get('civilUse')=='通用机场' else '其他'),
                           dict(generalIllustrative='通航服务室示意',illustrative='布局示意',inferred='建筑用途推定',footprint='公开轮廓')[kinds[a]],
                           len(models[a]),sum(a+'-'+i in bays for i in models[a]),a+'.blend'])
    print('Models:',len(models),'pairs',len(extents),'viewpoints',len(bays))
    print('Scope:',Counter((by_id[a]['scope'],kinds[a]) for a in by_id))
    print('Extra:',len(set(models)-set(by_id)))

with tempfile.TemporaryDirectory(dir=base) as tmp:
    folder=Path(tmp)
    generate(folder)
    for path in folder.iterdir():
        path.replace(app/path.name)
    for prefix in ['BlenderSite', 'BlenderAircraft']:
        idx=read(app/(prefix+'-Index.json'))
        used={v['chunk'] for v in idx['entries'].values()}
        for path in app.glob(prefix+'-*.bin'):
            if int(path.stem.split('-')[-1]) not in used: path.unlink()
        for path in app.glob(prefix+'-*.usdz'): path.unlink()
    (app/'BlenderSite-Bays.json').unlink(missing_ok=True)
