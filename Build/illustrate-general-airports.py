#!/usr/bin/env python3
"""Prepare explicitly synthetic, small general-aviation service rooms for the Blender batch.

Only civil, fixed-wing fields with a published strip designation and dimensions
qualify. Positions are local diagram coordinates in the App's approximate runway
frame, never observed buildings. Keep this layer separate from public outlines.
Requires Shapely >= 2.1.
"""
import json
import math
import re
from collections import Counter
from pathlib import Path

import shapely as geo

BUILD = Path(__file__).resolve().parent
CATALOG = BUILD/'Catalogs'
ASSETS = BUILD.parent/'App/Resources'


def layer(path):
    return json.loads(path.read_text())['airports']


def diagram(airport, existing):
    """Align to AirportSiteCatalog.runways. Leave surrounding strips and outlines clear."""
    east = 111319.49*math.cos(math.radians(airport['lat']))
    def local(lat, lon):
        return ((lon-airport['lon'])*east,(lat-airport['lat'])*110750)

    def geographic(x, y):
        return [round(airport['lat']+y/110750,8),round(airport['lon']+x/east,8)]

    obstacles = []
    boundaries = []
    for f in existing:
        points = [local(*p) for p in f['points']]
        if f['area'] and len(points)>=3:
            poly = geo.Polygon(points).buffer(0)
            if f['kind']=='boundary':
                boundaries.append(poly)
            else:
                obstacles.append(poly)
        elif points:
            obstacles.append((geo.Point(points[0]) if len(points)==1 else geo.LineString(points)).buffer(12))

    strips = []
    for i,r in enumerate(airport.get('runways',[])):
        match = re.match(r'^(\d+)',r['id'])
        if not match or not 1<=int(match[1])<=36:
            return None
        length = r.get('lengthM',0)
        width = r.get('widthM',0)
        if not (100<=length<=5500 and 3<=width<=100):
            return None
        angle = math.radians(r.get('heading',int(match[1])*10))
        x,y = local(r['lat'],r['lon']) if 'lat' in r and 'lon' in r else (0,-230*i)
        u,v = math.sin(angle),math.cos(angle)
        strips.append((length,width,x,y,u,v))
        runway = geo.LineString([(x+j*u*length/2,y+j*v*length/2) for j in (-1,1)])
        obstacles.append(runway.buffer(width/2+25,cap_style='square'))
    if not strips:
        return None
    zone = geo.union_all(obstacles)
    boundary = geo.union_all(boundaries)
    geo.prepare(zone)
    geo.prepare(boundary)
    length,width,x,y,u,v = max(strips)
    # Local footprint proportions vary by strip length and facility access category.
    # These are illustrations. They do not describe an operator's actual services.
    category = airport['generalAviationCategory']
    span = min(62,max(33,length*.036)) if category=='A1' else min(39,max(25,length*.028))
    depth = max(16,min(26,span*.54))
    w,h = span/2,depth/2
    if category=='A1':
        outline = [(-w,-h),(w,-h),(w,h),(.36*w,h),(.36*w,1.5*h),(-.36*w,1.5*h),(-.36*w,h),(-w,h)]
    elif category=='A2':
        outline = [(-w,-h),(w,-h),(w,h*.54),(w*.68,h),(-w*.68,h),(-w,h*.54)]
    else:
        outline = [(-w,-h),(w,-h),(w,h),(-w,h)]
    # Stay within the observed perimeter where possible. In its absence the model
    # is a schematic companion to the local strip, not a geographic observation.
    candidates = []
    for distance in (width/2+55,width/2+79,width/2+103,width/2+137):
        for delta in (0,-.12,.12,-.23,.23,-.34,.34):
            for side in (-1,1):
                corners = [(x+u*(length*delta+a)-v*side*(distance+b),
                            y+v*(length*delta+a)+u*side*(distance+b)) for a,b in outline]
                poly=geo.Polygon(corners)
                if geo.intersects(zone,poly):
                    continue
                coordinates = [geographic(*pt) for pt in corners]
                if geo.intersects(zone,geo.Polygon([local(*pt) for pt in coordinates])):
                    continue
                if boundary.is_empty or geo.contains(boundary,poly):
                    return coordinates
                candidates.append(coordinates)
    if candidates:
        return candidates[0]
    raise ValueError('No room beside strip at '+airport['id'])


def main():
    airports=layer(ASSETS/'airport-data.json')
    sources=[layer(ASSETS/'airport-site-layouts.json'),layer(ASSETS/'airport-building-layouts.json'),
             layer(CATALOG/'airport-terminal-supplements.json')]
    result={}
    categories=Counter()
    for airport in airports:
        if not (airport.get('civilUse')=='通用机场' and airport['countryCode']=='CN'
                and airport['type']=='small_airport' and airport.get('sources')):
            continue
        key=airport['id']
        existing = [feature for source in sources for feature in source.get(key,[])]
        if any(f['kind']=='terminal' and f.get('area') for f in existing):
            continue
        corners=diagram(airport,existing)
        if corners:
            result[key]=[dict(id='ga-study-'+key,kind='terminal',area=True,name='通航服务室 · 布局示意',
                              provenance='illustrative',points=corners)]
            categories[airport['generalAviationCategory']]+=1
    output=CATALOG/'airport-ga-illustrations.json'
    doc=dict(updatedAt='2026-12-12',source='目录内民航局通用机场公开记录。服务室布局、轮廓与位置均为科普示意，跑道仅按编号及尺寸布置，不代表实际位置、建筑或定期客运服务。',airports=result)
    output.write_text(json.dumps(doc,sort_keys=True,ensure_ascii=False,indent=2)+'\n')
    print(f'Illustrative general aviation service rooms: {len(result)}',dict(categories))


if __name__=='__main__':
    main()
