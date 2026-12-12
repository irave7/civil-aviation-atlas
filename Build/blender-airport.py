#!/usr/bin/env python3
"""Build an editable airport study from the repository's offline public footprint snapshots.

Python 3.13, bpy==5.2.5 and Shapely>=2.1. No downloads or coordinates from web maps.
Example: python Build/blender-airport.py SHA PKX SIN --render
The scene is authored in meters, local east/north/up, exactly matching AirportSiteCatalog.
"""
import argparse
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path
from math import sin, cos, pi, radians, exp, atan2, hypot, sqrt

import bpy
import shapely as geo
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'App/Resources'
OUTPUT = ROOT.parent.parent / 'outputs' / '民航图鉴-1.9-Blender'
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
INTERIOR_SUFFIXES = ('_Floor','_Trusses','_Furnishings','_Wayfinding','_CheckIn')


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
    label = 'Runway_' + strip['id'].replace('/','_')
    axis = dict(id=strip['id'],center=list(center),direction=list(direction),length=L,width=W,
                surface_z=0,status=strip.get('status',''))
    surface = (strip.get('surface') or '').upper()
    ground = {'WATER':'sky','泥土':'sand','GVL':'apron','草地':'sod'}.get(surface)
    if surface.startswith('GRS'):
        ground = 'sod'
    if ground:
        # An unpaved strip is shown as a surface only. Do not invent painted
        # numbers, asphalt shoulders, edge lights, tyre marks or threshold bars.
        pavement.strip(a,b,W,0,ground)
        pavement.make(collection,label+'_Deck',center,length_m=L,width_m=W,heading_deg=strip['heading'])
        return axis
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
    # A catalogue key may be an OSM feature reference or an unknown label.
    # Both thresholds still exist, but only conventional designators are painted.
    ends = (strip['id'].split('/')+['',''])[:2]
    first = re.fullmatch(r'(0?[1-9]|[12][0-9]|3[0-6])[LCR]?',ends[0])
    if first and ends[1] and cos(angle-radians(int(first[1])*10))<0:
        # A few sources supply the reciprocal bearing for the first threshold.
        ends.reverse()
    for p,d,end in zip([a,b],[direction,-direction],ends):
        if re.fullmatch(r'(?:0?[1-9]|[12][0-9]|3[0-6])[LCR]?',end):
            station_marks(marks,end.zfill(3 if end[-1].isalpha() else 2),p,d,W)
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
    for part,suffix in ((pavement,'Deck'),(marks,'Markings'),(lamps,'Lights')):
        part.make(collection,label+'_'+suffix,center,length_m=L,width_m=W,heading_deg=strip['heading'])
    return axis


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


def layout_axes(code, shape):
    # A runway is often oblique to the terminal. Align the halls to the actual long wall.
    if code in ('SHA','SIN','PKX'):
        return hall_axes(code)
    rectangle = list(shape.minimum_rotated_rectangle.exterior.coords)
    a,b = max(pairs(rectangle),key=lambda e:(xy(e[0])-xy(e[1])).length)
    u = (xy(b)-xy(a)).normalized()
    if u.x<0:
        u = -u
    return u,normal(u)


def lounge_details(p,u,v,floor,furniture,desk,trim):
    """Layered teaching vignette at the close-up target. No actual gate numbers or signage."""
    for i in range(-8,9):
        # Stagger floor joints and retain the contrast of the main wayfinding strip.
        floor.strip(p+u*(1.8*i)-v*13,p+u*(1.8*i)+v*13,.014,.105,'silver')
        floor.strip(p+v*(1.6*i)-u*15,p+v*(1.6*i)+u*15,.014,.106,'silver')
    floor.strip(p-u*5.7-v*3.45,p-u*5.7+v*3.45,5,.112,'metal')
    for side in (-1,1):
        floor.strip(p-u*5.7+v*(3.51*side)+u*2.5,p-u*5.7+v*(3.51*side)-u*2.5,.06,.114,trim)
    for row in (-2.45,0,2.45):
        for k in range(4):
            a=p+v*row+u*(-7.72+k*1.345)
            furniture.beam(at(a-v*.19,.79),at(a+v*.3,.79),.047,.063,'roof')
            furniture.beam(at(a-v*.19,.39),at(a-v*.19,.79),.047,.047,'silver')
    # Slim column collars and placard. A second warm layer under the counter reflects the trim.
    for z in (.19,1.11,1.27):
        furniture.cone(p,z,z+.10,.63,.63,trim,12)
    furniture.cone(p,.1,1.08,.634,.626,'metal',12)
    billboard=p-v*.58
    furniture.beam(at(billboard-u*.61,2.45),at(billboard+u*.61,2.45),.36,1.05,'dark')
    furniture.beam(at(billboard-u*.61,3.01),at(billboard+u*.61,3.01),.365,.09,trim)
    arrow=billboard-v*.19
    for s in (-1,1):
        furniture.beam(at(arrow-u*.01,2.45),at(arrow-u*.25,2.45+s*.24),.045,.065,'lamp')
    furniture.beam(at(arrow-u*.35,2.45),at(arrow+u*.3,2.45),.045,.065,'lamp')
    q=p+u*6.2
    for z,paint in ((.22,'shadow'),(.46,trim),(1.12,'lamp')):
        desk.beam(at(q-v*2.59,z),at(q+v*2.59,z),1.435,.08,paint)
    for s in (-1,1):
        for k in range(3):
            a=p+u*(1.54+1.50*k)+v*(s*2.44)
            furniture.cone(a,.122,.17,.20,.21,'shadow',10)
            furniture.cone(a,.16,1.04,.041,.041,'silver',8)
            if k:
                furniture.beam(at(a-u*1.5,.94),at(a,.94),.056,.08,trim)
        # Planted dividers behind the waiting zone.
        pot=p+u*(s*6.6)+v*4.45
        furniture.cone(pot,.115,.68,.38,.51,'roof',14)
        furniture.cone(pot,.68,.715,.48,.48,'wood',14)
        for k in range(12):
            a=(u*cos(k*2.40)+v*sin(k*2.40))
            b=(v*cos(k*2.40)-u*sin(k*2.40))*.13
            t=pot+a*(.39+.10*(k%4))
            tip=t+a*.42
            h=1.05+.19*(k%5)
            furniture.face('sod' if k%2 else 'field',at(pot,.69),at(t+b,h),at(tip,h-.12),at(t-b,h))


def entrance(shape, apron, height, portal, accent):
    """Place a door bay on the longest suitable public-facing wall. No surveyed entry data."""
    x0,y0,x1,y1 = shape.bounds
    depth = min(3.8,.071*min(x1-x0,y1-y0))
    edges = []
    for polygon in polygons(shape):
        for start,end in pairs(list(geo.orient_polygons(polygon).exterior.coords)):
            a,b = xy(start),xy(end)
            length = (b-a).length
            if length<2.45:
                continue
            d = (b-a).normalized()
            n = -normal(d)
            mid = (a+b)/2
            # Prefer a straight wall with a clear, non-apron frontage.
            outer = mid + n*(depth+.5)
            if geo.contains_xy(shape,outer.x,outer.y):
                continue
            test = mid + n*28
            weight = .28 if geo.contains_xy(apron,test.x,test.y) else 1
            edges.append((length*weight,length,mid,d,n))
    if not edges:
        return
    _,length,mid,d,n = max(edges,key=lambda e:e[0])
    h = min(4.45, height(mid)*.64)
    if h < 1.8:
        return
    width = min(length*.85,48)
    bays = min(4,max(1,int(width/9)))
    # Layer the canopy, fascia and recessed soffit. Bound protrusion for narrow piers.
    for z,extent,thickness,material in [(h,1,.22,'silver'),(h-.15,.97,.1,accent),(h-.22,.90,.05,'shadow')]:
        c = mid+n*(depth*extent/2)
        portal.beam(at(c-d*width/2,z),at(c+d*width/2,z),depth*extent,thickness,material)
    for j in range(bays+1):
        c = mid+d*width*(j/bays-.5)
        portal.beam(at(c+n*.04,h+.13),at(c+n*depth,h+.13),.1,.08,'roof')
        if depth>1.25:
            col = c+n*depth*.84
            portal.beam(at(col,-.58),at(col,h-.22),.20,.20,'silver')
    for j in range(bays):
        p = mid+d*width*((j+.5)/bays-.5)+n*min(.18,depth*.85)
        size = min(2.6,.41*width/bays)
        lintel = min(2.85,h-.43)
        portal.beam(at(p-d*size,lintel/2),at(p+d*size,lintel/2),.056,lintel,'sky')
        for k in range(-2,3):
            q = p+d*(size*k/2)+n*.036
            portal.beam(at(q,0),at(q,lintel),.072,.072,'shadow')
        for z,w,material in [(1.01,.072,'roof'),(lintel,.14,'lamp')]:
            q = p+n*.055
            portal.beam(at(q-d*size,z),at(q+d*size,z),.035,w,material)


def concourse(p,u,v,scale,height,floor,signs,desk,accent,full=False):
    """Pedestrian-scale details near the best-inscribed bay. Keep the aisle and sightline open."""
    def pos(i,j):
        return p+(i*u+j*v)*scale
    # Lit, hanging direction board, double sided so its symbols survive an orbit.
    anchor = pos(2.9,1.1)
    top = min(4.4,height(anchor)-.86)
    if top>3.05:
        half = v*(1.85*scale)
        signs.beam(at(anchor-half,top),at(anchor+half,top),.17,.82,'dark')
        signs.beam(at(anchor-half,top-.39),at(anchor+half,top-.39),.18,.085,accent)
        for side in (-1,1):
            suspension = anchor+half*(.8*side)
            signs.beam(at(suspension,top+.4),at(suspension,height(suspension)-.1),.065,.065,'metal')
            a = anchor+u*(.1*side)
            for k in (-1,1):
                signs.beam(at(a-v*(1.51*scale),top),at(a-v*(1.24*scale),top+.235*k),.045,.07,'lamp')
            signs.beam(at(a-v*(1.51*scale),top),at(a-v*(.68*scale),top),.043,.07,'lamp')
            for j in (0,1):
                signs.beam(at(a-v*(.2*scale),top+.135-j*.24),at(a+v*((1.4-.52*j)*scale),top+.135-j*.24),
                           .04,.08,'lamp' if not j else 'silver')
    else:
        # Low roofs receive a slim freestanding marker outside the walking lane.
        marker = pos(.45,-3.55)
        edge = v*(.42*scale)
        signs.beam(at(marker-edge,.165),at(marker+edge,.165),.5*scale,.1,'metal')
        signs.beam(at(marker-edge,1.04),at(marker+edge,1.04),.145*scale,1.68,'dark')
        signs.beam(at(marker-edge,1.91),at(marker+edge,1.91),.16*scale,.06,accent)
        for side in (-1,1):
            a = marker+u*(.085*side*scale)
            signs.beam(at(a-edge*.75,1.5),at(a+edge*.72,1.5),.033,.05,'lamp')
            for k in (-1,1):
                signs.beam(at(a+edge*.72,1.5),at(a+edge*.22,1.5+k*.18),.036,.044,'lamp')
    # Self-service kiosks adjacent to, not in front of, the conventional counter.
    for j in (-1,1):
        a = pos(4.15,j*4.45)
        desk.beam(at(a-v*(.43*scale),.185),at(a+v*(.43*scale),.185),.86*scale,.09,'shadow')
        desk.beam(at(a-v*(.28*scale),.655),at(a+v*(.28*scale),.655),.54*scale,.85,'silver')
        display = a-u*(.06*scale)
        for offset,depth,span,z0,z1,c in [(0,.19,.69,1.02,1.67,'dark'),(-.097,.035,.57,1.10,1.59,'sky')]:
            q = display+u*(offset*scale)
            desk.beam(at(q-u*(.11*scale),z0),at(q+u*(.11*scale),z1),span*scale,depth*scale,c)
        q = a-u*(.29*scale)
        desk.beam(at(q-v*(.18*scale),.87),at(q+v*(.18*scale),.87),.06*scale,.048,'shadow')
    # A contrasting accessible lane, aligned to this footprint, with a split guide at each end.
    for side in (-1,1):
        a = pos(-1.86,side*5.2)
        floor.strip(pos(-1.86,side*.96),a,.16*scale,.137,accent)
        for k in (-1,1):
            floor.strip(a,a+(u*k-v*side)*(.45*scale),.12*scale,.14,accent)
    if full:
        return
    # A fine grid and an inset carpet under the central waiting bay.
    for k in range(-3,4):
        a = 1.64*k
        floor.strip(pos(a,-6.5),pos(a,6.5),.021,.115,'silver')
        floor.strip(pos(-6.5,a),pos(6.5,a),.021,.116,'silver')
    floor.strip(pos(-5.7,-3.45),pos(-5.7,3.45),4.82*scale,.119,'metal')


def compact_hall(shape, u, v, height, frame, floor, furniture, desk, signs, style, accent):
    """Keep the walk-up bay detailed and use a lighter structural grid in outlying piers."""
    from shapely.ops import polylabel
    main = max(polygons(shape),key=lambda g:g.area)
    center = xy(polylabel(main,tolerance=.5).coords[0])
    radius = main.boundary.distance(geo.Point(center.x,center.y))
    scale = min(1,radius/10.)
    if scale < .29:
        # Narrow, elongated boarding links are sometimes tagged as terminals.
        # A handrail and an unblocked passage are more appropriate here than seats.
        for polygon in polygons(shape):
            for a,b in pairs(list(polygon.exterior.coords)):
                if (xy(b)-xy(a)).length<.4:
                    continue
                frame.beam(at(a,.12),at(a,1.12),.12,.12,'metal')
                frame.beam(at(a,1.10),at(b,1.10),.11,.11,'silver')
                floor.strip(a,b,.16,.13,'amber')
        return None
    safe = shape.buffer(-min(4,radius*.36))
    geo.prepare(safe)
    x0,y0,x1,y1 = shape.bounds
    # Bound member count independently of floor area for distant terminals.
    pitch = max(23,sqrt(shape.area/125))
    span = min(110,math.ceil(hypot(x1-x0,y1-y0)/pitch))
    bases = [center]
    for i in range(-span,span+1):
        for j in range(-span,span+1):
            p = center + u*(i*pitch) + v*(j*pitch)
            if not geo.contains_xy(safe,p.x,p.y):
                continue
            high = max(2,height(p)-.54)
            frame.beam(at(p,.11),at(p,high*.73),.82*scale,.82*scale,'silver')
            for sign in (-1,1):
                q = p + u*(sign*min(3.6,.24*high)*scale)
                frame.beam(at(p,high*.72),at(q,height(q)-.55),.45,.48,'roof')
            end = p+v*pitch
            if geo.contains_xy(safe,end.x,end.y) and geo.contains_xy(safe,(p.x+end.x)/2,(p.y+end.y)/2):
                floor.strip(p,end,.14,.125,'metal')
                frame.beam(at(p,high*.72),at(end,(height(end)-.54)*.72),.42,.52,'metal')
            if (i or j) and (i+j)%4==0 and len(bases)<14:
                sample = geo.Point(p.x,p.y)
                if shape.boundary.distance(sample)>10:
                    bases.append(p)
    # Counter, glazed display, individual seat squabs, backs and a continuous shared rail.
    seat = ('chair','glass','jade','door')[style%4]
    full = radius>21
    if full:
        lounge_details(center,u,v,floor,furniture,desk,accent)
    concourse(center,u,v,scale,height,floor,signs,desk,accent,full)
    for index,p in enumerate(bases):
        q = p+u*(6.2*scale)
        desk.beam(at(q-v*(2.6*scale),.68),at(q+v*(2.6*scale),.68),1.42*scale,1.10,'wood')
        desk.beam(at(q-v*(2.7*scale),1.26),at(q+v*(2.7*scale),1.26),1.66*scale,.15,'roof')
        desk.beam(at(q,1.35),at(q,2.45),.14,.14,'metal')
        desk.beam(at(q-v*(1.1*scale),2.43),at(q+v*(1.1*scale),2.43),.19,.74,'dark')
        if index==0:
            for r in (-1.55,1.55):
                x = q + v*(r*scale) - u*(.4*scale)
                desk.beam(at(x,1.30),at(x,1.7),.14,.1,'shadow')
                desk.beam(at(x-v*.28,1.7),at(x+v*.28,1.7),.10,.41,'dark')
        for row in ((-2.45,0,2.45) if index==0 else (-1.25,1.25)):
            a = p + (v*row-u*5.7)*scale
            furniture.beam(at(a-u*2*scale,.42),at(a+u*2*scale,.42),.23*scale,.17,'metal')
            for sign in (-1,1):
                leg = a+u*(sign*1.33*scale)
                furniture.beam(at(leg,.1),at(leg,.43),.20,.26,'shadow')
            count = 6 if index==0 else 1
            for k in range(count):
                b = a + u*((k-(count-1)/2)*.67*scale)
                arm = u*((.309 if index==0 else 1.93)*scale)
                furniture.beam(at(b-arm,.56),at(b+arm,.56),.62*scale,.15,seat)
                back = b+v*(.3*scale)
                furniture.beam(at(back-arm,.91),at(back+arm,.91),.12*scale,.63,seat)
    return center + (v*1.7-u*3.9)*scale


def terminal(parent, code, feature, shape, pivot, apron, compact=False):
    """Preserve the survey silhouette. Sculpt an illustrative envelope over its clipped plan."""
    identity = feature['id']
    group = parent if shape.area < 2000 else collection(parent,'Terminal_'+identity)
    roof, walls, frame, floor, fittings, bridges = [Part() for _ in range(6)]
    portal, signs, desk = Part(), Part(), Part()
    star = code=='PKX' and identity=='r12731810'
    service_room = identity.startswith('ga-study-')
    large = shape.area > 8000
    h = feature.get('heightM') or (28 if star else 18 if large else 9)
    style = sum((k+1)*ord(c) for k,c in enumerate(code+identity))%5
    color = 'sand' if star else 'silver'
    if compact and not star:
        color = 'gold' if code=='PEK' and identity.startswith('r8476282') else ('silver','roof','silver','seam','roof')[style]
    center = xy(shape.centroid.coords[0])
    u,v = layout_axes(code,shape) if compact else hall_axes(code)
    # Shaped profiles are interpretations in the local footprint axes. Heights are schematic.
    capital = compact and code=='PEK' and identity in ('r8476282-2','r8476282-3')
    coastal = compact and code=='FOC' and large
    arch = compact and code=='LHR' and identity=='r334919'
    trim = 'copper' if capital else 'jade' if coastal else 'clerestory' if arch else None
    accent = trim or ('jade','amber','copper','clerestory','gold')[style]
    ridge_pitch = 55+10*style
    rise = min(h*.11,2.6)
    def height(p):
        q = xy(p)-center
        r = q.length
        if star:
            return h-4+17*exp(-(r/235)**2)+1.2*cos(r/53)
        if capital:
            along = q.dot(u)*(1 if identity.endswith('-3') else -1)
            across = q.dot(v)
            return h+18*exp(-((along-115)/212)**2-(across/196)**2)+2.35*cos(across/45)
        if coastal:
            return h+9*exp(-(r/169)**2)+3.4*cos(q.dot(u)/24+q.dot(v)/62)
        if arch:
            return h+13.8*max(0,1-(q.dot(v)/101)**2)+.58*cos(q.dot(u)/10)
        if compact:
            phase = q.dot(u)*(2*pi/ridge_pitch)
            if style==0:
                return h+rise*.65*cos(phase)+rise*1.7*exp(-(r/132)**2)
            if style==1:
                return h+rise*(abs(cos(phase/2))-.33)
            if style==2:
                return h+rise*cos(phase)*cos(q.dot(v)*pi/146)
            if style==3:
                return h+rise*(cos(r/67)+.38*sin(phase))
            return h+rise*(.7*cos(phase)+1.85*exp(-(r/124)**2))
        return h - 1 + (1.65 if large else .55)*cos(q.dot(u)*(2*pi/86)) + 2*exp(-(r/148)**2)
    entrance(shape,apron,height,portal,accent)
    floor.area(shape,.10,'tile')
    usable = shape.buffer(-5)
    geo.prepare(usable)
    # Constrained triangles provide exact boundary seams on curved and concave concourses.
    minx,miny,maxx,maxy = shape.bounds
    step = (max(11,min(25,int(sqrt(shape.area/430)))) if compact else 13) if large else 8
    if max(maxx-minx,maxy-miny)>9000:
        raise ValueError('Implausible footprint span: '+identity)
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
        if service_room:
            # The close-up view exposes the end caps at each freestanding corner.
            for i,p in enumerate(map(xy,ring[:-1])):
                prior = xy(ring[i-1 if i else -2])
                following = xy(ring[i+1])
                before = -normal((p-prior).normalized())
                after = -normal((following-p).normalized())
                if before.cross(after).z<=0:
                    continue
                a,b = p+before*.92,p+after*.92
                top = height(p)
                roof.face('roof',at(p,top),at(a,top),at(b,top))
                roof.face('metal',at(a,top-.6),at(b,top-.6),at(b,top),at(a,top))
        for a,b in pairs(ring):
            a,b = xy(a),xy(b)
            length = (b-a).length
            if length < .05:
                continue
            normal_out = -normal((b-a).normalized())
            num = max(1,round(length/(8.5 if compact else 6)))
            for i in range(num):
                p,q = a.lerp(b,i/num),a.lerp(b,(i+1)/num)
                z1,z2 = height(p),height(q)
                for lo,hi,paint in ((0,.16,'stone'),(.16,.49,'glass'),(.49,.53,'shadow'),
                                    (.53,.91,'clerestory' if i%3==0 else 'glass'),(.91,1,'shadow')):
                    walls.face(paint,at(p,-.64 if lo==0 else z1*lo),at(q,-.64 if lo==0 else z2*lo),
                               at(q,z2*hi),at(p,z1*hi))
                if compact:
                    if service_room:
                        # Narrower glazing modules with a recessed transom strip.
                        for f in (0,.5):
                            base = p.lerp(q,f)
                            high = height(base)
                            walls.beam(at(base,-.6),at(base,high-.39),.19,.19,'silver')
                        a0,b0 = p+normal_out*.09,q+normal_out*.09
                        walls.beam(at(a0,z1*.74),at(b0,z2*.74),.22,.16,'metal')
                    elif length>1.1:
                        point = p+normal_out*.12
                        end = point+(q-p).normalized()*(.48 if i%3==0 else .23)
                        walls.face('silver',at(point,0),at(end,0),at(end,z1*.94),at(point,z1*.94))
                    outer = normal_out*min(.92,.05*min(maxx-minx,maxy-miny))
                    roof.face('gold' if star else 'roof',at(p,z1),at(p+outer,z1),at(q+outer,z2),at(q,z2))
                    roof.face('metal',at(p+outer,z1-.6),at(q+outer,z2-.6),at(q+outer,z2),at(p+outer,z1))
                else:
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
                if compact:
                    half = n*width/2
                    roof.face(paint,at(r-half,height(r)+.48),at(s-half,height(s)+.48),
                              at(s+half,height(s)+.48),at(r+half,height(r)+.48))
                    if service_room:
                        # Fit the skylight curb down into the curved roof and
                        # support the visible glass with cross members.
                        for sign in (-1,1):
                            a0,b0 = r+sign*half,s+sign*half
                            roof.beam(at(a0,height(r)+.02),at(b0,height(s)+.02),.14,1.03,'silver')
                        for mark in (r,s):
                            roof.beam(at(mark-half,height(mark)+.02),at(mark+half,height(mark)+.02),.15,1.03,'metal')
                        mid = (r+s)/2
                        roof.beam(at(mid-half,(height(r)+height(s))/2+.5),
                                  at(mid+half,(height(r)+height(s))/2+.5),.10,.1,'silver')
                    continue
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
    elif capital:
        # Staggered diamond skylights follow the varying span of the concourse.
        for i in range(-36,36):
            a=center+u*(i*21)
            rooflight(a-v*460,a+v*460,.95,'sand')
            for j in range(-16,16):
                p=a+v*(j*26+(i%2)*13)
                points=[p-v*10,p+u*4,p+v*10,p-u*4]
                if not all(geo.contains_xy(usable,t.x,t.y) for t in points):
                    continue
                for k in range(4):
                    x,y=points[k-1],points[k]
                    roof.face('skylight' if k<2 else 'sand',at(x,height(x)+.54),
                              at(y,height(y)+.54),at(p,height(p)+2.78))
    elif coastal or arch:
        for i in range(-64,65):
            p=center+u*(i*(12.6 if coastal else 17))
            rooflight(p-v*350,p+v*350,2.05 if coastal else 1.7,'skylight' if coastal else 'silver')
            for sign in (-1,1):
                q=p+u*(1.88*sign)
                rooflight(q-v*350,q+v*350,.77,'roof')
        if arch:
            for j in range(-2,3):
                p=center+v*(j*32)
                rooflight(p-u*420,p+u*420,4.6,'clerestory')
    else:
        spacing = (10+style) if compact else 9
        radius = hypot(maxx-minx,maxy-miny) if compact else 900
        count = math.ceil(radius/spacing) if compact else 85
        for i in range(-count,count+1):
            p = center+u*(i*spacing)
            glass = i%(3+style%3 if compact else 5)==0
            rooflight(p-v*radius,p+v*radius,3.7 if glass else .58,'skylight' if glass else 'roof')
    # Public-space study. No assertion is made about actual internal circulation.
    bay = None
    if compact:
        bay = compact_hall(shape,u,v,height,frame,floor,fittings,desk,signs,style,accent)
    else:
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
                desk.beam(at(q-v*3,.65),at(q+v*3,.65),1.6,1.1,'wood')
                desk.beam(at(q-v*3,1.3),at(q+v*3,1.3),1.9,.20,'roof')
                for k in (-2,0,2):
                    pt = q+v*k-u*.4
                    desk.beam(at(pt-v*.30,1.64),at(pt+v*.30,1.64),.14,.45,'dark')
                    desk.beam(at(pt,1.32),at(pt,1.58),.10,.11,'shadow')
                desk.beam(at(q,1.4),at(q,3.2),.18,.18,'metal')
                desk.beam(at(q-v*1.2,3.1),at(q+v*1.2,3.1),.36,1.2,'dark')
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
        target = furnished_target(shape,code)
        if target is not None:
            p = target+u*4.1-v*1.7
            if shape.boundary.distance(geo.Point(p.x,p.y))>7:
                concourse(p,u,v,1,height,floor,signs,desk,accent,full=True)
    shells = []
    for part,key in ((walls,'Facade'),(roof,'Roof'),(frame,'Trusses'),(floor,'Floor'),(fittings,'Furnishings'),
                     (portal,'Portal'),(signs,'Wayfinding'),(desk,'CheckIn'),(bridges,'Boarding')):
        obj = part.make(group,'Terminal_'+identity+'_'+key,pivot,feature_id=identity,
                        design='Illustrative architectural study',source_name=feature.get('name',''))
        if obj and key in ('Facade','Roof','Portal'):
            shells.append(obj)
    if shells and bay is not None:
        local = bay-pivot
        shells[0]['bay_xz'] = [round(local.x,3),round(-local.y,3)]
    return shells if compact or large else []


def read(label):
    return json.loads((DATA/(label+'.json')).read_text())


def assemble(code, catalog, compact=False):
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
        # Keep the original seven large reference halls at the full modelling resolution.
        full = compact and code in ('SHA','SIN','PKX') and p.area>8000
        shell = terminal(buildings,code,f,p,pivot,apron,compact=compact and not full)
        if full and shell:
            target = furnished_target(p,code)
            if target is not None:
                local = target-pivot
                shell[0]['bay_xz'] = [round(local.x,3),round(-local.y,3)]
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
                      and obj.name.endswith(INTERIOR_SUFFIXES)]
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
