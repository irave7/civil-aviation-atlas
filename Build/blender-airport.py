#!/usr/bin/env python3
"""Build an editable airport study from the repository's offline public footprint snapshots.

Python 3.13, bpy==5.2.5 and Shapely>=2.1. No downloads or coordinates from web maps.
Example: python Build/blender-airport.py SHA PKX SIN --render
The scene is authored in meters, local east/north/up, exactly matching AirportSiteCatalog.
"""
import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path
from math import sin, cos, pi, radians, exp, atan2, hypot, sqrt

import bpy
import shapely as geo
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'App/Resources'
OUTPUT = ROOT.parent.parent / 'outputs' / '民航图鉴-1.7-Blender'
CREDIT = '© OpenStreetMap contributors (ODbL 1.0) | OurAirports'
OSM = 'https://www.openstreetmap.org/copyright'
V = Vector
UP = V((0, 0, 1))
# Muted architectural palette. The same simple Principled materials survive both exporters.
COLORS = dict(
    field='8c9f7f', sod='96aa82', rim='637c70', studio='e0e8e6',
    apron='b9bcb5', taxi='9fa7a5', edge='78847f', runway='434e56', shoulder='626f76',
    paint='f8f6e9', marking='f9bf47', tyre='354149', lamp='f9e8b3', join='899491',
    stone='bcc6c4', foundation='81969a', shadow='334f5c', metal='9cb2bd', silver='d9e3e5',
    roof='eaf0ec', seam='adc3cb', glass='3c798f', sky='82bed0', clerestory='508fa2',
    copper='c48d65', gold='edc79d', sand='deae84', skylight='3b7588', jade='6aa59e',
    dark='213c50', amber='ffb567', wood='cd9971', tile='d4dcd9', chair='447792',
    safety='dc6554', door='708992'
)
MATERIALS = {}


def material(key):
    if key not in MATERIALS:
        m = bpy.data.materials.new(key)
        m.use_nodes = True
        s = m.node_tree.nodes.get('Principled BSDF')
        c = COLORS[key]
        rgba = [((int(c[i:i + 2], 16) / 255 + .055) / 1.055) ** 2.4 for i in (0, 2, 4)] + [1]
        m.diffuse_color = rgba
        s.inputs['Base Color'].default_value = rgba
        glass = key in ('glass', 'sky', 'clerestory', 'skylight')
        metallic = key in ('roof', 'seam', 'metal', 'silver', 'gold', 'copper', 'sand')
        s.inputs['Metallic'].default_value = .27 if metallic or glass else .035
        s.inputs['Roughness'].default_value = .20 if glass else .39 if metallic else .75
        if key == 'lamp':
            s.inputs['Emission Color'].default_value = rgba
            s.inputs['Emission Strength'].default_value = 1.3
        MATERIALS[key] = m
    return MATERIALS[key]


def xy(p):
    return V((p[0], p[1], 0))


def normal(v):
    return V((-v.y, v.x, 0))


def at(p, z):
    return (p[0], p[1], z)


def polygons(shape):
    return [s for s in geo.get_parts(shape) if s.geom_type == 'Polygon' and s.area > .01]


def pairs(points):
    return zip(points, points[1:])


class Part:
    """A single independently editable, indexed, multi-material mesh."""
    def __init__(self):
        self.vertices, self.faces, self.colors = [], [], []
        self.index = {}

    def face(self, color, *points):
        ids = []
        for v in points:
            p = tuple(round(x, 4) for x in v)
            if p not in self.index:
                self.index[p] = len(self.vertices)
                self.vertices.append(p)
            ids.append(self.index[p])
        if len(set(ids)) == len(ids):
            self.faces.append(ids)
            self.colors.append(color)

    def area(self, shape, z, color):
        for polygon in polygons(shape):
            for triangle in geo.constrained_delaunay_triangles(polygon).geoms:
                a, b, c = list(triangle.exterior.coords)[:3]
                if not triangle.exterior.is_ccw:
                    b, c = c, b
                self.face(color, at(a, z), at(b, z), at(c, z))

    def strip(self, a, b, width, z, color):
        a, b = xy(a), xy(b)
        if (a - b).length < .01:
            return
        n = normal((b - a).normalized()) * (width / 2)
        self.face(color, at(a - n, z), at(b - n, z), at(b + n, z), at(a + n, z))

    def beam(self, a, b, width, height, color):
        a, b = V(a), V(b)
        if (b - a).length < .005:
            return
        d = (b - a).normalized()
        v = d.cross(UP if abs(d.z) < .999 else V((0, 1, 0))).normalized()
        w = d.cross(v)
        offsets = [(v * x * width + w * y * height) / 2 for x, y in [(-1,-1),(1,-1),(1,1),(-1,1)]]
        ring = [a + q for q in offsets]
        top = [b + q for q in offsets]
        self.face(color, *reversed(ring))
        self.face(color, *top)
        for i in range(4):
            self.face(color, ring[i-1], ring[i], top[i], top[i-1])

    def cone(self, p, z0, z1, r0, r1, color, sides=24):
        ring = [V((cos(2*pi*i/sides), sin(2*pi*i/sides), 0)) for i in range(sides)]
        for i, v in enumerate(ring):
            w = ring[i-1]
            self.face(color, at(p+w*r0,z0), at(p+v*r0,z0), at(p+v*r1,z1), at(p+w*r1,z1))
            self.face(color, at(p,z1), at(p+w*r1,z1), at(p+v*r1,z1))

    def make(self, collection, name, pivot=None, **extra):
        if not self.faces:
            return None
        mesh = bpy.data.meshes.new(name)
        pivot = V((0,0,0)) if pivot is None else pivot
        mesh.from_pydata([(x-pivot.x, y-pivot.y, z) for x,y,z in self.vertices], [], self.faces)
        slots = list(dict.fromkeys(self.colors))
        for key in slots:
            mesh.materials.append(material(key))
        lookup = {key: i for i,key in enumerate(slots)}
        mesh.polygons.foreach_set('material_index', [lookup[k] for k in self.colors])
        # Consecutive beams can share an end cap. Remove coincident faces before export.
        mesh.validate()
        mesh.update()
        obj = bpy.data.objects.new(name, mesh)
        collection.objects.link(obj)
        obj.location = pivot
        for key, val in extra.items():
            obj[key] = val
        return obj


def collection(parent, name):
    sub = bpy.data.collections.new(name)
    parent.children.link(sub)
    return sub


def station_marks(part, name, center, d, width):
    # Stencil outlines in local longitudinal/lateral coordinates.
    n = normal(d)
    scale = min(1.,width/34)
    paths = {
        '0':'ABCDEF', '1':'BC', '2':'ABGED', '3':'ABGCD', '4':'FGBC', '5':'AFGCD',
        '6':'AFGECD', '7':'ABC', '8':'ABCDEFG', '9':'ABCFGD', 'L':'FED', 'C':'AFED',
        'R':'ABFEGH'
    }
    segments = dict(A=(-2.6,7,2.6,7),B=(2.6,7,2.6,0),C=(2.6,0,2.6,-7),D=(-2.6,-7,2.6,-7),
                    E=(-2.6,-7,-2.6,0),F=(-2.6,0,-2.6,7),G=(-2.6,0,2.6,0),H=(0,0,2.6,-7))
    digits = [v for v in name if v.isdigit()]
    for i, v in enumerate(name):
        centerline = (i-(len(digits)-1)/2)*9 if v.isdigit() else 0
        p = center - n * (centerline*scale) + d * (67 if v.isdigit() else 48)
        if v == '1':
            p += n * 2.6 * scale
        for k in paths.get(v,''):
            x,y,u,w = segments[k]
            a = p + (d*y - n*x)*scale
            b = p + (d*w - n*u)*scale
            ext = (b-a).normalized()*.55*scale
            part.strip(a-ext,b+ext,1.2*scale,.035,'paint')


def runway(collection, strip, project):
    L, W = strip['lengthM'], strip.get('widthM') or 45
    angle = radians(strip['heading'])
    direction = V((sin(angle),cos(angle),0))
    n = normal(direction)
    center = xy(project((strip['lat'],strip['lon'])))
    a, b = center-direction*(L/2), center+direction*(L/2)
    pavement, marks, lamps = Part(), Part(), Part()
    pavement.strip(a,b,W+11,-.06,'shoulder')
    pavement.strip(a,b,W,0,'runway')
    for side in [-1,1]:
        offset = n*((W/2-.7)*side)
        marks.strip(a+offset,b+offset,.90,.035,'paint')
        for i in range(0,int(L)+1,60):
            loc = a + direction*i + n*((W/2+1.4)*side)
            lamps.cone(loc,-.07,.24,.20,.14,'marking',6)
            lamps.cone(loc,.24,.37,.15,.15,'lamp',6)
    for i in range(92,int(L)-92,60):
        marks.strip(a+direction*i,a+direction*min(L-92,i+30),.86,.035,'paint')
    for p, d, end in zip([a,b],[direction,-direction],strip['id'].split('/')):
        station_marks(marks,end,p,d,W)
        keys = 8 if W>=55 else 6 if W>=40 else 4
        for side in [-1,1]:
            for k in range(1,keys+1):
                edge = p + n*(side*W*.43*k/keys)
                marks.strip(edge + d*7,edge + d*36,W*.24/keys,.035,'paint')
            for dist, count in [(150,3),(300,1),(450,2),(600,2),(750,1),(900,1)]:
                if dist + 75 > L/2:
                    break
                for k in range(count):
                    edge = p + n*(side*W*(.23+.055*k))
                    marks.strip(edge+d*dist,edge+d*(dist+(39 if dist==300 else 22)),
                                W*(.115 if dist==300 else .028),.035,'paint')
            if L > 1500:
                for k in range(9):
                    edge = p + n*(side*(3+k*.49))
                    pavement.strip(edge + d*(190+k*14), edge + d*(510+(k*31)%240), .35,.014,'tyre')
    label = 'Runway_' + strip['id'].replace('/','_')
    for part,suffix in ((pavement,'Deck'),(marks,'Markings'),(lamps,'Lights')):
        part.make(collection,label+'_'+suffix,center,length_m=L,width_m=W,heading_deg=strip['heading'])
    return dict(id=strip['id'],center=list(center),direction=list(direction),length=L,width=W,
                surface_z=0,status=strip.get('status',''))


def apron_and_taxi(collection, features):
    ground, pavement, linework = Part(),Part(),Part()
    aprons, taxiways, shoulders, taxi_areas = [], [], [], []
    for f,p in features:
        if f['kind'] not in ('boundary','taxiway','apron'):
            continue
        if f['kind']=='boundary':
            ground.area(p,-.60,'field')
            for g in polygons(p):
                ground.area(g.buffer(6).difference(g),-.58,'rim')
                for a,b in pairs(list(g.exterior.coords)):
                    ground.face('rim',at(a,-8),at(b,-8),at(b,-.6),at(a,-.6))
        elif f['kind']=='apron':
            aprons.append(p)
        elif f['area']:
            taxi_areas.append(p)
        else:
            w = f.get('widthM') or 20
            if not 3 < w < 100:
                w = 20
            if p.length < .1:
                continue
            shoulders.append(p.buffer(w/2+1,cap_style='flat',join_style='bevel'))
            taxiways.append(p.buffer(w/2,cap_style='flat',join_style='bevel'))
            for a,b in pairs(list(p.coords)):
                linework.strip(a,b,.77,-.21,'edge')
                linework.strip(a,b,.43,-.18,'marking')
    # Merge overlapping branches before triangulation. A single surface at a
    # junction also avoids double shadows in the offline path tracer.
    apron = geo.union_all(aprons,grid_size=.01)
    pavement.area(apron,-.43,'apron')
    pavement.area(geo.union_all(taxi_areas,grid_size=.01),-.32,'taxi')
    pavement.area(geo.union_all(shoulders,grid_size=.01),-.29,'edge')
    pavement.area(geo.union_all(taxiways,grid_size=.01),-.24,'taxi')
    ground.make(collection,'Airport_Plinth')
    pavement.make(collection,'Aprons_Taxiways')
    linework.make(collection,'Taxiway_Guidance')
    return apron


def tower(collection, f, shape):
    p = xy(shape.centroid.coords[0])
    h = f.get('heightM') or 50
    radius = min(15,max(7,sqrt(shape.area/pi))) if f['area'] else 9
    shaft, cab = Part(),Part()
    for z1,z2,r1,r2,paint in [(0,.07,.99,.96,'stone'),(.07,.13,.96,.58,'silver'),
                               (.13,.70,.58,.43,'roof'),(.70,.79,.43,.93,'metal'),
                               (.79,.82,1.,1.,'silver'),(.82,.88,.91,.92,'shadow'),
                               (.88,.96,.92,1.14,'glass'),(.96,.98,1.19,1.14,'roof'),(.98,1.,1.14,.8,'metal')]:
        (shaft if z2<.8 else cab).cone(p,z1*h-(.65 if z1==0 else 0),z2*h,r1*radius,r2*radius,paint)
    for i in range(24):
        u = V((cos(i*pi/12),sin(i*pi/12),0))*radius
        cab.beam(at(p+u*.92,h*.88),at(p+u*1.14,h*.96),.16,.20,'silver')
        if i%3==0:
            shaft.beam(at(p+u*.58,h*.13),at(p+u*.43,h*.7),.45,.45,'metal')
    cab.cone(p,h,h+3.1,.18,.12,'shadow',10)
    cab.cone(p,h+3.1,h+3.5,.20,.19,'safety',10)
    for part,s in ((shaft,'Shaft'),(cab,'Cab')):
        part.make(collection,'Tower_'+f['id']+'_'+s,p,feature_id=f['id'])


def service(part, f, shape):
    hangar = f['kind']=='hangar'
    h = f.get('heightM') or (14 if hangar else min(11,4+sqrt(shape.area)/14))
    part.area(shape,h,'silver' if hangar else 'stone')
    for g in polygons(shape):
        coords = list(geo.orient_polygons(g).exterior.coords)
        for a,b in pairs(coords):
            part.face('foundation',at(a,-.65),at(b,-.65),at(b,h),at(a,h))
            a,b = xy(a),xy(b)
            if (b-a).length > 15:
                n = -normal((b-a).normalized())*.15
                if hangar:
                    start,end = a.lerp(b,.1)+n,a.lerp(b,.9)+n
                    part.face('silver',at(start,0),at(end,0),at(end,h*.82),at(start,h*.82))
                    for i in range(9):
                        q = start.lerp(end,i/8)
                        part.beam(at(q,0),at(q,h*.82),.36,.36,'door')
                part.face('shadow',at(a+n*2,h*.62),at(b+n*2,h*.62),
                          at(b+n*2,h*.73),at(a+n*2,h*.73))


def hall_axes(code):
    theta = radians({'SHA':4,'SIN':-23,'PKX':7}.get(code,0))
    u = V((cos(theta),sin(theta),0))
    return u,normal(u)


def column_grid(shape):
    minx,miny,maxx,maxy = shape.bounds
    radius = int(max(maxx-minx,maxy-miny)/24)+1
    return range(-radius,radius+1)


def furnished_target(shape,code):
    # A target is only eligible when the corresponding counter and all three
    # rows of seats were generated. Prefer a spacious bay away from the walls.
    center = xy(shape.centroid.coords[0])
    u,v = hall_axes(code)
    usable = shape.buffer(-5)
    geo.prepare(usable)
    candidates = []
    for i in column_grid(shape):
        for j in column_grid(shape):
            if (i+j)%3:
                continue
            p = center + u*(i*24)+v*(j*24)
            samples = [p,p+u*8]+[p-u*7+v*row for row in (-3,0,3)]
            if all(geo.contains_xy(usable,s.x,s.y) for s in samples):
                target = p-u*4.1+v*1.7
                clearance = shape.boundary.distance(geo.Point(target.x,target.y))
                candidates.append((clearance,target))
    return max(candidates,key=lambda item:item[0])[1] if candidates else None


def write_bays(out,catalog,codes):
    filename = out/'BlenderSite-Bays.json'
    bays = json.loads(filename.read_text()) if filename.exists() else {}
    for code in codes:
        info = json.loads((out/(code+'.json')).read_text())
        origin = info['reference']
        east = 111319.49*cos(radians(origin[0]))
        rows = catalog['airport-site-layouts']['airports'].get(code,[]) + catalog['airport-building-layouts']['airports'].get(code,[])
        for row in rows:
            key = row['id']
            if key not in info['terminal_pivots']:
                continue
            shell = geo.Polygon([((b-origin[1])*east,(a-origin[0])*110750) for a,b in row['points']]).buffer(0)
            target = furnished_target(shell,code)
            if target is not None:
                local = target - V(info['terminal_pivots'][key])
                bays[code+'-'+key] = [round(local.x,3),round(-local.y,3)]
    filename.write_text(json.dumps(bays,indent=2,sort_keys=True)+'\n')


def terminal(parent, code, feature, shape, pivot, apron):
    """Preserve the survey silhouette. Sculpt an illustrative envelope over its clipped plan."""
    identity = feature['id']
    group = parent if shape.area < 2000 else collection(parent,'Terminal_'+identity)
    roof, walls, frame, floor, fittings, bridges = [Part() for _ in range(6)]
    star = code=='PKX' and identity=='r12731810'
    large = shape.area > 8000
    h = feature.get('heightM') or (28 if star else 18 if large else 9)
    color = 'sand' if star else 'silver'
    center = xy(shape.centroid.coords[0])
    u,v = hall_axes(code)
    def height(p):
        q = xy(p)-center
        r = q.length
        if star:
            return h-4+17*exp(-(r/235)**2)+1.2*cos(r/53)
        return h - 1 + (1.65 if large else .55)*cos(q.dot(u)*(2*pi/86)) + 2*exp(-(r/148)**2)
    floor.area(shape,.10,'tile')
    usable = shape.buffer(-5)
    geo.prepare(usable)
    # Constrained triangles provide exact boundary seams on curved and concave concourses.
    minx,miny,maxx,maxy = shape.bounds
    step = 13 if large else 8
    cells = [geo.box(x,y,x+step,y+step) for x in range(math.floor(minx),math.ceil(maxx),step)
             for y in range(math.floor(miny),math.ceil(maxy),step)]
    for piece in geo.intersection(cells,shape):
        if piece.is_empty:
            continue
        for g in polygons(piece):
            for t in geo.constrained_delaunay_triangles(g).geoms:
                xyz = list(t.exterior.coords)[:3]
                if not t.exterior.is_ccw:
                    xyz.reverse()
                roof.face(color,*(at(q,height(q)) for q in xyz))
    gates = []
    for g in polygons(shape):
        ring = list(geo.orient_polygons(g).exterior.coords)
        for a,b in pairs(ring):
            a,b = xy(a),xy(b)
            length = (b-a).length
            if length < .05:
                continue
            normal_out = -normal((b-a).normalized())
            num = max(1,round(length/6))
            for i in range(num):
                p,q = a.lerp(b,i/num),a.lerp(b,(i+1)/num)
                z1,z2 = height(p),height(q)
                for lo,hi,paint in ((0,.16,'stone'),(.16,.49,'glass'),(.49,.53,'shadow'),
                                    (.53,.91,'clerestory' if i%3==0 else 'glass'),(.91,1,'shadow')):
                    walls.face(paint,at(p,-.64 if lo==0 else z1*lo),at(q,-.64 if lo==0 else z2*lo),
                               at(q,z2*hi),at(p,z1*hi))
                if length>1.3:
                    walls.beam(at(p,0),at(p,z1*.93),.52 if i%3==0 else .26,.42,'silver')
                roof.beam(at(p,z1-.3),at(q,z2-.3),2.65,.9,'gold' if star else 'roof')
            # Only offer illustrative bridges facing an existing paved apron.
            if large and length >= 25:
                for j in range(max(1,int(length/67))):
                    mid = a.lerp(b,(j+.5)/max(1,int(length/67)))
                    end = mid + normal_out*27
                    contact = mid + normal_out*52
                    if not geo.contains_xy(apron,contact.x,contact.y) or shape.intersects(geo.Point(end.x,end.y)):
                        continue
                    if any((other-contact).length < 46 for other in gates):
                        continue
                    gates.append(contact)
                    join = mid + normal_out*14
                    bridges.beam(at(mid,6.5),at(join,6.5),4,3.8,'clerestory')
                    bridges.beam(at(mid,8.6),at(join,8.6),4.4,.45,'roof')
                    bridges.cone(join,-.6,5,.8,.8,'shadow',10)
                    bridges.cone(join,4.7,8.9,3.1,3.1,'silver',12)
                    bridges.beam(at(join,6.5),at(end,5.1),3.8,3.3,'silver')
                    bridges.cone(end,-.6,3.8,.65,.65,'shadow',10)
                    bridges.cone(end,3.6,7.1,2.9,3.2,'glass',12)
                    tangent = normal(normal_out)
                    bridges.strip(contact-tangent*3.8,contact+tangent*3.8,.48,-.36,'marking')
                    bridges.strip(contact,contact+normal_out*41,.47,-.36,'marking')
                    for sign in (-1,1):
                        side = contact+tangent*(sign*17)
                        bridges.strip(side,side+normal_out*35,.46,-.36,'safety')
    # Loft narrow rooflights over the local profile, in the architectural axes of each airport.
    def rooflight(a,b,width,paint):
        line = usable.intersection(geo.LineString([(a.x,a.y),(b.x,b.y)]))
        for segment in geo.get_parts(line):
            if segment.geom_type!='LineString' or segment.length < 3:
                continue
            p,q = xy(segment.coords[0]),xy(segment.coords[-1])
            count = math.ceil(segment.length/9)
            n = normal((q-p).normalized())
            for j in range(count):
                r,s = p.lerp(q,j/count),p.lerp(q,(j+1)/count)
                roof.beam(at(r,height(r)+.45),at(s,height(s)+.45),width,.32,paint)
                if width>2:
                    roof.beam(at(r-n*width/2,height(r)+.66),at(r+n*width/2,height(r)+.66),.33,.30,'roof')
    if star:
        for i in range(6):
            angle = radians(97+i*60)
            direction = V((cos(angle),sin(angle),0))
            cross = normal(direction)
            for k in range(-5,6):
                root = center+direction*59+cross*(k*8)
                rooflight(root,root+direction*560,5 if k==0 else .68,'skylight' if k==0 else 'gold')
        for radius in [18,34,51]:
            for i in range(80):
                a,b = i*pi/40,(i+1)*pi/40
                p,q = center+V((cos(a),sin(a),0))*radius,center+V((cos(b),sin(b),0))*radius
                roof.beam(at(p,height(p)+.56),at(q,height(q)+.56),5.2,.56,'skylight')
    else:
        for i in range(-85,86):
            p = center+u*(i*9)
            rooflight(p-v*900,p+v*900,3.7 if i%5==0 else .58,'skylight' if i%5==0 else 'roof')
    # Public-space study. No assertion is made about actual internal circulation.
    for i in column_grid(shape):
        for j in column_grid(shape):
            p = center + u*(i*24)+v*(j*24)
            if not geo.contains_xy(usable,p.x,p.y):
                continue
            top = height(p)-1
            frame.cone(p,.1,top*.62,1.05,.72,'silver',10)
            for offset in (u,-u,v,-v):
                q = p+offset*4.5
                frame.beam(at(p,top*.61),at(q,height(q)-1),.7,.7,'roof')
            for axis in (u,v):
                end = p+axis*24
                if geo.contains_xy(usable,end.x,end.y):
                    floor.strip(p,end,.16,.125,'metal')
                    frame.beam(at(p+axis*4.5,top-.4),at(end-axis*4.5,height(end)-1.4),.60,.44,'silver')
            if (i+j)%3:
                continue
            q = p+u*8
            if not geo.contains_xy(usable,q.x,q.y):
                continue
            fittings.beam(at(q-v*3,.65),at(q+v*3,.65),1.6,1.1,'wood')
            fittings.beam(at(q-v*3,1.3),at(q+v*3,1.3),1.9,.20,'roof')
            for k in (-2,0,2):
                pt = q+v*k-u*.4
                fittings.beam(at(pt-v*.30,1.64),at(pt+v*.30,1.64),.14,.45,'dark')
                fittings.beam(at(pt,1.32),at(pt,1.58),.10,.11,'shadow')
            fittings.beam(at(q,1.4),at(q,3.2),.18,.18,'metal')
            fittings.beam(at(q-v*1.2,3.1),at(q+v*1.2,3.1),.36,1.2,'dark')
            for row in (-3,0,3):
                r = p-u*7+v*row
                if geo.contains_xy(usable,r.x,r.y):
                    fittings.beam(at(r-u*2,.42),at(r+u*2,.42),.22,.14,'metal')
                    for side in (-1,1):
                        pt = r + u*(1.38*side)
                        fittings.beam(at(pt,.10),at(pt,.48),.33,.24,'shadow')
                    for k in range(6):
                        pt = r+u*((k-2.5)*.68)
                        fittings.beam(at(pt-u*.31,.56),at(pt+u*.31,.56),.65,.17,'chair')
                        fittings.beam(at(pt-u*.31+v*.31,.93),at(pt+u*.31+v*.31,.93),.15,.62,'glass')
    shells = []
    for part,key in ((walls,'Facade'),(roof,'Roof'),(frame,'Trusses'),(floor,'Floor'),(fittings,'Furnishings'),(bridges,'Boarding')):
        obj = part.make(group,'Terminal_'+identity+'_'+key,pivot,feature_id=identity,
                        design='Illustrative architectural study',source_name=feature.get('name',''))
        if obj and key in ('Facade','Roof'):
            shells.append(obj)
    return shells if large else []


def read(label):
    return json.loads((DATA/(label+'.json')).read_text())


def assemble(code, catalog):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.save_version = 0
    MATERIALS.clear()
    scene = bpy.context.scene
    scene.unit_settings.system = 'METRIC'
    scene.unit_settings.scale_length = 1
    airport = next(a for a in catalog['airport-data']['airports'] if a['id']==code)
    east = 111319.49*cos(radians(airport['lat']))
    def project(p):
        return ((p[1]-airport['lon'])*east,(p[0]-airport['lat'])*110750)
    features = []
    for key in ('airport-site-layouts','airport-building-layouts'):
        for f in catalog[key]['airports'].get(code,[]):
            pts = [project(p) for p in f['points']]
            if f['area']:
                p = geo.Polygon(pts).buffer(0)
            elif len(pts)==1:
                p = geo.Point(pts[0])
            else:
                p = geo.LineString(pts)
            if not p.is_empty:
                features.append((f,p))
    if not features:
        raise ValueError('No public footprints for '+code)
    airport_group = collection(scene.collection,'AtlasAirport')
    ground = collection(airport_group,'Airside')
    buildings = collection(airport_group,'Architecture')
    strips = airport.get('runways') or catalog['airport-runway-supplements']['airports'].get(code,[])
    axis = [runway(ground,r,project) for r in strips if all(r.get(k) is not None for k in ('lat','lon','heading'))]
    apron = apron_and_taxi(ground,features)
    terminals = sorted([(f,p) for f,p in features if f['kind']=='terminal'],key=lambda a:-a[1].area)
    shell_map = {}
    retained = []
    skipped = []
    for f,p in terminals:
        if any(p.intersection(q).area > p.area*.97 for q in retained):
            skipped.append(f['id'])
            continue
        retained.append(p)
        x0,y0,x1,y1 = p.bounds
        pivot = V(((x0+x1)/2,(y0+y1)/2,0))
        shell = terminal(buildings,code,f,p,pivot,apron)
        if shell:
            shell_map[f['id']] = shell
    # Public general-purpose footprint masks sometimes misclassify pavement.
    # Exclude ambiguous Overture solids in the runway corridor. Keep the source
    # records and every excluded ID in the report for independent review.
    corridors = []
    excluded = []
    for r in axis:
        d,center = V(r['direction']),V(r['center'])
        n = normal(d)
        half_length,half_width = r['length']/2+15,r['width']/2+15
        corners = [center+d*(a*half_length)+n*(b*half_width) for a,b in ((1,1),(-1,1),(-1,-1),(1,-1))]
        corridors.append(geo.Polygon([(p.x,p.y) for p in corners]))
    services = Part()
    for f,p in features:
        if f['kind']=='tower':
            tower(buildings,f,p)
        if f['kind'] in ('hangar','building') and f['area']:
            if f.get('provenance')=='overture' and any(p.intersects(c) for c in corridors):
                excluded.append(f['id'])
                continue
            if any(p.intersection(q).area > p.area*.95 for q in retained):
                continue
            service(services,f,p)
    services.make(buildings,'Support_Buildings')
    credit = CREDIT
    if any(f.get('provenance')=='overture' for f,p in features):
        credit += ' | Overture Maps Foundation | East Asian Buildings, Qian Shi et al. (CC BY 4.0)'
    scene['attribution'] = credit
    scene['source'] = OSM
    scene['airport'] = code
    info = dict(id=code,name=airport.get('localizedName',airport['name']),source_date=catalog['airport-data']['updatedAt'],
                credits=credit,units='meters',axes='Blender +X east / +Y north / +Z up. GLB and USDZ +X east / +Y up / +Z south.',
                reference=[airport['lat'],airport['lon']],runways=axis,features=Counter(f['kind'] for f,p in features),
                filtered_terminal_ids=skipped,filtered_runway_overlaps=excluded,
                terminal_pivots={k:list(v[0].location) for k,v in shell_map.items()})
    return airport_group,shell_map,info,retained


def usd(path):
    result = bpy.ops.wm.usd_export(
        filepath=str(path),selected_objects_only=True,convert_orientation=True,
        export_global_forward_selection='NEGATIVE_Z',export_global_up_selection='Y',
        export_cameras=False,export_lights=False,convert_world_material=False,export_custom_properties=False,
        export_uvmaps=False,export_mesh_colors=False,convert_scene_units='METERS',meters_per_unit=1.,
        export_normals=False,generate_preview_surface=True)
    if 'FINISHED' not in result or not path.exists():
        raise RuntimeError('USD export failed: '+str(path))


def select(objects):
    bpy.ops.object.select_all(action='DESELECT')
    for obj in objects:
        obj.select_set(True)
    bpy.context.view_layer.update()


def setup(group):
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    scene.cycles.samples = 4
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 3
    scene.cycles.diffuse_bounces = 1
    scene.cycles.glossy_bounces = 1
    scene.render.threads_mode = 'FIXED'
    scene.render.threads = 2
    scene.render.resolution_x = 1260
    scene.render.resolution_y = 840
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    scene.view_settings.view_transform = 'AgX'
    scene.view_settings.look = 'AgX - Medium High Contrast'
    studio = collection(scene.collection,'Studio')
    plane = Part()
    plane.strip((-60000,0),(60000,0),120000,-8.2,'studio')
    plane.make(studio,'Backdrop')
    world = bpy.data.worlds.new('Studio_Daylight')
    scene.world = world
    world.use_nodes = True
    world.node_tree.nodes['Background'].inputs[0].default_value = (.82,.90,1,1)
    world.node_tree.nodes['Background'].inputs[1].default_value = .88
    sun = bpy.data.lights.new('Soft sunlight',type='SUN')
    sun.energy = 3.9
    sun.angle = radians(6)
    sun.color = (1,.89,.74)
    obj = bpy.data.objects.new('Key',sun)
    studio.objects.link(obj)
    obj.rotation_euler = (radians(56),radians(-22),radians(-36))
    cam = bpy.data.cameras.new('Overview')
    obj = bpy.data.objects.new('Overview',cam)
    studio.objects.link(obj)
    scene.camera = obj
    cam.clip_end = 60000
    cam.clip_start = .3
    for obj in group.all_objects:
        obj['attribution'] = scene['attribution']
    bpy.context.view_layer.update()


def frame(target, direction, width, perspective=False):
    camera = bpy.context.scene.camera
    camera.data.type = 'PERSP' if perspective else 'ORTHO'
    camera.data.ortho_scale = width
    camera.data.lens = 49
    camera.location = V(target)+V(direction).normalized()*(width*49/36 if perspective else width*1.6)
    camera.rotation_euler = (V(target)-camera.location).to_track_quat('-Z','Y').to_euler()
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type=='VIEW_3D':
                view = area.spaces.active
                view.clip_end = 60000
                view.clip_start = .2
                view.region_3d.view_distance = width*.85
                view.region_3d.view_location = V(target)
                view.region_3d.view_rotation = camera.rotation_euler.to_quaternion()
                view.region_3d.view_perspective = 'CAMERA'
                view.shading.color_type = 'MATERIAL'
    bpy.context.view_layer.update()


def overview(group,code):
    corners = [obj.matrix_world@V(q) for obj in group.all_objects for q in obj.bound_box]
    lo,hi = [V([op(p[i] for p in corners) for i in range(3)]) for op in (min,max)]
    direction = dict(SHA=(1,-.36,.95),PKX=(.10,-1,.92),SIN=(.88,-.58,1)).get(code,(1,-1,1))
    frame((lo+hi)/2,direction,max(hi-lo)*1.30)


def render(path):
    bpy.context.scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


def preview(code,out,group,terminals,shots):
    if not terminals:
        return
    if 'overview' in shots:
        render(out/(code+'-Overview.png'))
    focus = terminals[0]
    center = xy(focus.centroid.coords[0])
    x,y,X,Y = focus.bounds
    direction = dict(SHA=(1,-.35,.62),PKX=(.12,-1,.76),SIN=(-1,-.40,.74)).get(code,(1,-1,.6))
    width = max(X-x,Y-y)*1.16
    frame(center+UP*13,direction,width)
    if 'terminal' in shots:
        render(out/(code+'-Terminal.png'))
    if 'inside' not in shots:
        return
    for obj in list(group.all_objects):
        if obj.name.endswith('_Roof'):
            obj.hide_render = True
    # Look down the hall from below its roofline even when render visibility is cached.
    p = furnished_target(focus,code)
    if p is None:
        p = xy(focus.representative_point().coords[0])
    frame(p+UP*2.2,(.65,-1,.40),23,True)
    bpy.context.view_layer.update()
    render(out/(code+'-Inside.png'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('codes',nargs='+')
    parser.add_argument('--output',type=Path,default=OUTPUT)
    parser.add_argument('--render',action='store_true')
    parser.add_argument('--bays-only',action='store_true',help='Update preview targets for previously exported terminals')
    parser.add_argument('--preview-only',action='store_true',help='Render the existing scene without replacing model files')
    parser.add_argument('--shots',nargs='+',default=['overview','terminal','inside'],choices=['overview','terminal','inside'])
    opt = parser.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else None)
    out = opt.output.resolve()
    (out/'Shells').mkdir(parents=True,exist_ok=True)
    (out/'Interiors').mkdir(parents=True,exist_ok=True)
    catalog = {k:read(k) for k in ('airport-data','airport-site-layouts','airport-building-layouts','airport-runway-supplements')}
    codes = [code.upper() for code in opt.codes]
    if opt.bays_only:
        write_bays(out,catalog,codes)
        return
    for code in codes:
        if opt.preview_only:
            bpy.ops.wm.open_mainfile(filepath=str(out/(code+'.blend')),load_ui=False)
            group = bpy.data.collections['AtlasAirport']
            origin = json.loads((out/(code+'.json')).read_text())['reference']
            east = 111319.49*cos(radians(origin[0]))
            rows = catalog['airport-site-layouts']['airports'].get(code,[]) + catalog['airport-building-layouts']['airports'].get(code,[])
            terms = [geo.Polygon([((b-origin[1])*east,(a-origin[0])*110750) for a,b in row['points']]).buffer(0)
                     for row in rows if row['kind']=='terminal']
            preview(code,out,group,sorted(terms,key=lambda s:-s.area),opt.shots)
            continue
        print('Building',code,flush=True)
        group,shells,info,terminals = assemble(code,catalog)
        setup(group)
        overview(group,code)
        (out/(code+'.json')).write_text(json.dumps(info,ensure_ascii=False,indent=2))
        bpy.ops.wm.save_as_mainfile(filepath=str(out/(code+'.blend')),compress=True)
        for key,items in shells.items():
            pivot = items[0].location.copy()
            inside = [obj for obj in group.all_objects if obj.get('feature_id')==key
                      and obj.name.endswith(('_Floor','_Trusses','_Furnishings'))]
            for obj in items+inside:
                obj.location = (0,0,0)
            select(items)
            usd(out/'Shells'/f'{code}-{key}.usdz')
            select(inside)
            usd(out/'Interiors'/f'{code}-{key}.usdz')
            for obj in items+inside:
                obj.location = pivot
        select(group.all_objects)
        usd(out/(code+'.usdz'))
        bpy.ops.export_scene.gltf(filepath=str(out/(code+'.glb')),export_format='GLB',use_selection=True,
                                  export_yup=True,export_animations=False,export_copyright=info['credits'],export_extras=True)
        if opt.render:
            preview(code,out,group,terminals,opt.shots)
    write_bays(out,catalog,codes)


if __name__=='__main__':
    main()
