"""Rebuild the standard app's local relief and global fallback. Inputs and attribution in docs/flight-relief.md."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import argparse, hashlib, json, math, subprocess, zlib

import numpy as np
from PIL import Image

root = Path(__file__).resolve().parents[1]
resources = root/'App/Resources'
catalogs = root/'Build/Catalogs'
parser = argparse.ArgumentParser()
parser.add_argument('directory', type=Path)
parser.add_argument('mode', choices=['fetch','local','global'])
args = parser.parse_args()
folder = args.directory
cache = folder/'tiles'
cache.mkdir(exist_ok=True, parents=True)
edge, step, zoom = 40, 320, 9
pixels = 256 * (1 << zoom)

def read(file):
    return json.loads(file.read_text())

def field_pixels(a):
    metres = np.arange(-edge, edge+1, dtype=np.float64)*step
    lat = np.radians(a['lat'] - metres/110750.0)
    lon = a['lon'] + metres/(111319.49*math.cos(math.radians(a['lat'])))
    return (lon+180)*pixels/360 - 0.5, (1-np.arcsinh(np.tan(lat))/np.pi)*pixels/2 - 0.5

def required(x,y):
    return [(i,j) for i in range(math.floor(x[0]/256), math.floor((x[-1]+1)/256)+1)
            for j in range(math.floor(y[0]/256), math.floor((y[-1]+1)/256)+1)]

def file_for(i,j):
    return cache/f'{zoom}-{i%(1<<zoom)}-{j}.png'

def fetch(pair):
    i,j = pair
    final = file_for(i,j)
    if final.exists(): return True
    temp = final.with_suffix('.part')
    url = f'https://elevation-tiles-prod.s3.amazonaws.com/terrarium/{zoom}/{i%(1<<zoom)}/{j}.png'
    request = ['curl','--silent','--fail','--retry','1','--max-time','22','--user-agent',
               'CivilAviationAtlas/1.9 (airport relief sampling)', '-o',str(temp),url]
    if subprocess.run(request).returncode == 0:
        with Image.open(temp) as f:
            assert f.size == (256,256)
            f.verify()
        temp.replace(final)
        return True
    return False

def sample(a):
    x,y = field_pixels(a)
    tiles = required(x,y)
    i0,j0 = tiles[0]
    m = np.zeros(((tiles[-1][1]-j0+1)*256,(tiles[-1][0]-i0+1)*256), dtype=np.float32)
    for i,j in tiles:
        path = file_for(i,j)
        if not path.exists(): return
        with Image.open(path) as f:
            c = np.array(f.convert('RGB'),dtype=np.float32)
        row,col = 256*(j-j0),256*(i-i0)
        m[row:row+256,col:col+256] = c[:,:,0]*256 + c[:,:,1] + c[:,:,2]/256 - 32768
    x -= i0*256
    y = y[:,None]-j0*256
    u,v = x.astype(int),y.astype(int)
    fx,fy = x-u,y-v
    h = (m[v,u]*(1-fx)+m[v,u+1]*fx)*(1-fy) + (m[v+1,u]*(1-fx)+m[v+1,u+1]*fx)*fy
    assert np.isfinite(h).all() and np.abs(h).max() < 12000
    return h.round().astype('<i2').tobytes()

def pack(name, rows):
    target = resources/f'FlightRelief-{name}'
    buf, index = bytearray(), {}
    for k,raw in rows:
        block = zlib.compress(raw, 9)
        index[k] = [len(buf),len(block)]
        buf.extend(block)
    target.with_suffix('.bin').write_bytes(buf)
    target.with_suffix('.json').write_text(json.dumps(index,sort_keys=True,separators=(',',':'))+'\n')
    print(name,len(index),len(buf),hashlib.sha256(buf).hexdigest())

def globe():
    # Both products are geographic, pixel-centre registered and start in the north-west.
    Image.MAX_IMAGE_PIXELS = 240000000
    with Image.open(folder/'land.jpg') as image:
        assert image.size == (21600,10800)
        rgb = np.array(image.convert('RGB').resize((7200,3600),Image.Resampling.BOX), dtype=np.uint16)
    with Image.open(folder/'elevation.tif') as dem:
        h = np.array(dem)
    assert h.shape == (10800,21600) and np.max(h) > 8000 and np.min(h) < -9000
    # Aggregate the visible surface only. Bathymetry would lower the ocean and drag coasts down.
    grid = np.maximum(h,0).reshape(3600,3,7200,3).mean(axis=(1,3)).round().astype('<i2')
    rgb565 = (((rgb[:,:,0]>>3)<<11) | ((rgb[:,:,1]>>2)<<5) | (rgb[:,:,2]>>3)).astype('<u2')
    for j in range(30):
        for i in range(60):
            s = np.s_[120*j:120*j+120,120*i:120*i+120]
            yield str(j*60+i), grid[s].tobytes() + rgb565[s].tobytes()

if args.mode == 'global':
    pack('Earth',globe())
else:
    ids = set(read(resources/'BlenderSite-Layout.json')['kinds'])
    import csv
    with (catalogs/'airport-coverage.csv').open(encoding='utf-8-sig') as stream:
        ids.update(r['id'] for r in csv.DictReader(stream) if r['exclude'] != '1')
    ga = catalogs/'airport-ga-illustrations.json'
    if ga.exists(): ids.update(read(ga)['airports'])
    data = read(resources/'airport-data.json')['airports'] + read(catalogs/'airport-directory-additions.json')['airports']
    fields = {a['id']:a for a in data if a['id'] in ids and abs(a['lat']) < 84.8}
    assert set(fields)==ids, ids-set(fields)
    if args.mode == 'fetch':
        keys = list(dict.fromkeys(k for a in fields.values() for k in required(*field_pixels(a))))
        print(len(fields),len(keys),flush=True)
        with ThreadPoolExecutor(max_workers=12) as pool:
            missing = 0
            for i,result in enumerate(pool.map(fetch,keys),start=1):
                missing += int(not result)
                if i%150 == 0: print(i,'missing:',missing,flush=True)
            print('Unavailable:', missing)
    else:
        rows = {k:sample(v) for k,v in sorted(fields.items())}
        missing = [k for k,v in rows.items() if v is None]
        assert not missing, missing
        pack('Airfields',rows.items())
