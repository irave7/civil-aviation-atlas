#!/usr/bin/env python3
"""Original procedural airliners for the Civil Aviation Atlas (bpy 5.2).

Run with a Python that has bpy installed:
    python Build/blender-aircraft.py [--type C919] [--output DIR] [--preview]
    python Build/blender-flight.py  # see its options for scene/animation assembly

The atlas AircraftProfile tables provide length, span and seat counts. Body
cross sections, wing sweep, nacelles and livery details are illustrative.
Blender coordinates are metres, -X forward, -Y port, +Z up. Exported models
use metres, -X forward, +Z port, +Y up. All animated groups have local pivots.
"""
import argparse
from collections import defaultdict
from dataclasses import dataclass
import json
from math import asin, cos, pi, radians, sin, sqrt, tan
from pathlib import Path

import bpy
from mathutils import Vector, Matrix

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT.parents[1] / "outputs/民航图鉴-1.7-Blender"
TAU = 2 * pi


@dataclass(frozen=True)
class Profile:
    length: float
    span: float
    height: float
    width: float
    depth: float
    nose: float
    ground: float
    engine_radius: float
    engine_length: float
    mounting: float
    root: float
    rows: tuple


# AircraftModels.swift / AdditionalAircraftCatalog.swift: representative cabins,
# in forward order. Main gear pivots and fairings are artistic approximations.
PROFILES = {
    "C919": Profile(38.90, 35.80, 11.95, 3.96, 4.13, 6.65, 3.64, 1.26, 3.98, 5.75, .311,
                    ((2, 2, 6.1, 8.6), (26, 3, 9.9, 34.0))),
    "A320neo": Profile(37.57, 35.80, 11.76, 3.95, 4.14, 5.50, 3.53, 1.28, 4.20, 5.74, .326,
                       ((30, 3, 5.8, 31.7),)),
    "B737-8": Profile(39.50, 35.90, 12.30, 3.76, 4.04, 6.05, 3.17, 1.18, 4.05, 5.42, .322,
                      ((4, 2, 5.8, 10.1), (25, 3, 11.5, 34.4))),
}
# PBR color, roughness, metalness, opacity. No external textures or fonts.
PALETTE = {
    "AtlasPrimary": ("ecf4f8", .30, .13), "AtlasSecondary": ("103c58", .28, .17),
    "AtlasAccent": ("efb45e", .26, .33), "AtlasNacelle": ("087c82", .27, .20),
    "Porcelain": ("f5fafb", .38, .10), "Belly": ("bdd1db", .39, .16),
    "Wing": ("d8e4ec", .37, .19), "Edge": ("afc2cd", .23, .77),
    "Titanium": ("778d9e", .34, .62), "Steel": ("425468", .38, .67),
    "Carbon": ("142437", .48, .16), "Rubber": ("101925", .79, .01),
    "Glass": ("12314b", .17, .27, .72), "Screen": ("174264", .21, .11),
    "Liner": ("f1ece3", .56, .02), "Seat": ("2d526a", .64, .02),
    "Headrest": ("8dcaca", .53, .03), "Business": ("b47440", .57, .05),
    "Runner": ("485a70", .80, .01), "Turquoise": ("29c4b6", .33, .13),
    "Red": ("dd3044", .23, .04), "Green": ("19cd8c", .25, .05),
    "Glow": ("fff1c0", .3, .04), "Ink": ("05293d", .46, .04),
    "CabinPanel": ("f3eee4", .59, .035), "CabinTrim": ("bccdd3", .47, .06),
    "CabinLid": ("d7e5ec", .51, .055), "CabinWarm": ("ffedc5", .31, .02),
    "CabinCove": ("a1f3ed", .31, .02), "CabinDay": ("c1eaff", .34, .035),
    "CabinSky": ("7ab4e2", .4, .035), "CabinSlate": ("245062", .47, .05),
}
CUSTOM = {"AtlasPrimary", "AtlasSecondary", "AtlasAccent", "AtlasNacelle"}


def srgb(code):
    def channel(v):
        c = int(v, 16) / 255
        return c / 12.92 if c < .04045 else ((c + .055) / 1.055) ** 2.4
    return tuple(channel(code[i:i+2]) for i in (0, 2, 4))


def material(name, color, roughness, metal, opacity=1.0):
    mat = bpy.data.materials.new(name)
    if mat.node_tree is None:
        mat.use_nodes = True
    pbr = mat.node_tree.nodes.get("Principled BSDF")
    rgba = (*srgb(color), 1.0)
    mat.diffuse_color = (*rgba[:3], opacity)
    pbr.inputs["Base Color"].default_value = rgba
    pbr.inputs["Roughness"].default_value = roughness
    pbr.inputs["Metallic"].default_value = metal
    pbr.inputs["Alpha"].default_value = opacity
    # A small baked fill lets the inside of the roof read even on renderers with
    # only directional sunlight. The light strips and windows supply the highlights.
    strength = {"Glow": 1.65, "Green": 1.65, "Red": 1.65, "CabinPanel": .23,
                "CabinTrim": .18, "CabinLid": .22, "CabinWarm": 2.1,
                "CabinCove": 1.32, "CabinDay": 1.52, "CabinSky": 1.15, "CabinSlate": .2}.get(name)
    if strength:
        pbr.inputs["Emission Color"].default_value = rgba
        pbr.inputs["Emission Strength"].default_value = strength
    return mat


class Batch:
    """Indexed geometry with stable material slots, all coordinates in aircraft space."""
    def __init__(self):
        self.verts, self.faces, self.slots, self.smooth = [], [], [], []
        self.index, self.materials = {}, {}

    def poly(self, verts, paint, normal=None, smooth=False):
        points = list(verts)
        if normal is not None:
            n = (Vector(points[1])-Vector(points[0])).cross(Vector(points[2])-Vector(points[0]))
            if n.dot(normal) < 0:
                points.reverse()
        ids = []
        for pt in points:
            key = tuple(round(c, 5) for c in pt)
            if key not in self.index:
                self.index[key] = len(self.verts)
                self.verts.append(key)
            ids.append(self.index[key])
        ids = tuple(dict.fromkeys(ids))
        if len(ids) < 3:
            return
        self.faces.append(ids)
        self.slots.append(self.materials.setdefault(paint, len(self.materials)))
        self.smooth.append(smooth)


class Aircraft:
    def __init__(self, name):
        self.name, self.p = name, PROFILES[name]
        self.origin = self.p.length * .5
        self.r, self.h = self.p.width / 2, self.p.depth / 2
        self.coll = bpy.data.collections.new("AtlasAircraft")
        bpy.context.scene.collection.children.link(self.coll)
        self.nodes = {}
        self.pivots = {}
        self.batches = defaultdict(Batch)
        self.materials = {key: material(key, *spec) for key, spec in PALETTE.items()}
        self.root = self.group("AtlasAircraft", parent=None)
        self.root["aircraftType"] = self.name
        self.root["groundClearance"] = self.p.ground
        self.root["seatCount"] = sum(rows * n * 2 for rows, n, _, _ in self.p.rows)
        self.build_profile()

    def group(self, name, pivot=(0, 0, 0), parent="AtlasAircraft"):
        if name in self.nodes:
            return self.nodes[name]
        n = bpy.data.objects.new(name, None)
        self.coll.objects.link(n)
        n.empty_display_size = .16
        n.empty_display_type = 'PLAIN_AXES'
        if parent:
            n.parent = self.nodes[parent]
            n.location = Vector(pivot) - self.pivots[parent]
        self.nodes[name], self.pivots[name] = n, Vector(pivot)
        return n

    def poly(self, part, paint, points, normal=None, smooth=False):
        layer = paint if paint in CUSTOM else "Detail"
        self.batches[part, layer].poly(points, paint, normal, smooth)

    def bridge(self, part, paint, a, b, normal=None, smooth=False, closed=True):
        for i in range(len(a) if closed else len(a)-1):
            j = (i + 1) % len(a)
            pts = [a[i], a[j], b[j], b[i]]
            self.poly(part, paint, pts, normal(pts) if callable(normal) else normal, smooth)

    def box(self, part, paint, center, size, tilt=0):
        c = Vector(center)
        rotation = Matrix.Rotation(tilt, 3, 'Y')
        a, b, d = [v * .5 for v in size]
        pts = [c + rotation @ Vector((x, y, z)) for z in (-d, d) for y in (-b, b) for x in (-a, a)]
        for ids in ((0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (1, 3, 7, 5), (3, 2, 6, 7), (2, 0, 4, 6)):
            self.poly(part, paint, [pts[i] for i in ids])

    def rod(self, part, paint, a, b, radius, n=10, end=None):
        axis = Vector(b)-Vector(a)
        u = axis.orthogonal().normalized()
        v = axis.normalized().cross(u)
        ring = [u*cos(TAU*i/n) + v*sin(TAU*i/n) for i in range(n)]
        start = [Vector(a)+r*radius for r in ring]
        finish = [Vector(b)+r*(radius if end is None else end) for r in ring]
        self.bridge(part, paint, start, finish, smooth=True)
        self.poly(part, paint, start[::-1])
        self.poly(part, paint, finish)

    def bake(self, only=None):
        for (part, layer), batch in self.batches.items():
            if only is not None and part != only:
                continue
            parent = self.group(part)
            label = part + "__" + layer
            data = bpy.data.meshes.new(label+"Mesh")
            pivot = self.pivots[part]
            data.from_pydata([Vector(p)-pivot for p in batch.verts], [], batch.faces)
            for key in batch.materials:
                data.materials.append(self.materials[key])
            data.polygons.foreach_set('material_index', batch.slots)
            data.polygons.foreach_set('use_smooth', batch.smooth)
            data.update()
            obj = bpy.data.objects.new(label, data)
            self.coll.objects.link(obj)
            obj.parent = parent
        bpy.context.view_layer.update()

    def add_cutaway(self):
        """Cut away the port side and forward ceiling. Preserve radome, floor and tail cone.

        Clip each original face against a rectangular opening. Splitting rather than
        dropping intersecting polygons keeps a shared, straight edge along the aisle.
        Only the discarded fragment is used to build the thin cross-sectional rim.
        """
        part = "FuselageSection"
        self.group(part)
        planes = ((0, 1, 1.91-self.origin), (0, -1, self.origin-4.27),
                  (2, 1, -.728), (1, -1, .32))

        def split(points, axis, direction, boundary):
            inside, outside = [], []
            a = points[-1]
            prev = direction * (a[axis]-boundary)
            for b in points:
                curr = direction * (b[axis]-boundary)
                if (prev < 0) != (curr < 0):
                    u = prev/(prev-curr)
                    intersection = tuple(x+(y-x)*u for x,y in zip(a,b))
                    inside.append(intersection)
                    outside.append(intersection)
                (inside if curr >= 0 else outside).append(b)
                prev, a = curr, b
            return inside, outside

        def inset(point):
            x,y,z = point
            _,_,center = self.shape(x + self.origin)
            return (x,y*.958,center + .958*(z-center))

        for (group, layer), batch in list(self.batches.items()):
            if group not in {"Fuselage", "Doors", "Windows"}:
                continue
            materials = list(batch.materials)
            for indices, slot, smooth in zip(batch.faces, batch.slots, batch.smooth):
                vertices = [batch.verts[i] for i in indices]
                for axis, direction, boundary in planes:
                    vertices, kept = split(vertices, axis, direction, boundary)
                    if len(kept) >= 3:
                        self.poly(part, materials[slot], kept, smooth=smooth)
                    if len(vertices) < 3:
                        break
                if len(vertices) < 3 or group != "Fuselage" or layer != "AtlasPrimary":
                    continue
                for start, end in zip(vertices, vertices[1:]+vertices[:1]):
                    if any(abs(start[axis]-limit) < 1e-6 and abs(end[axis]-limit) < 1e-6
                           for axis,_,limit in planes):
                        self.poly(part, "AtlasAccent", [start,end,inset(end),inset(start)])
        self.bake(only=part)

    def build_profile(self):
        nose = self.p.nose
        end = self.p.length
        self.profile = [(0, .018, .018, -.32), (.11, .17, .14, -.32),
                        (.4, .34, .27, -.32), (.84, .48, .41, -.31),
                        (1.40, .61, .52, -.27), (2.05, .725, .60, -.235),
                        (2.60, .805, .69, -.15), (3.35, .88, .82, -.04),
                        (4.20, .94, .924, .015), (5, .978, .98, .01),
                        (nose, 1, 1, 0), (end-9, 1, 1, 0), (end-7.4, .971, .962, .07),
                        (end-6.2, .93, .90, .16), (end-4.8, .834, .785, .315),
                        (end-3.4, .69, .62, .535), (end-2.1, .47, .421, .72),
                        (end-1.1, .265, .247, .90), (end-.32, .151, .14, .985), (end, .11, .125, 1.01)]
        if self.name == "B737-8":
            self.profile[2:6] = [(.42, .255, .21, -.27), (.95, .43, .373, -.25),
                                 (1.5, .575, .48, -.23), (2.05, .695, .57, -.18)]
        elif self.name == "A320neo":
            self.profile[1:5] = [(.105, .19, .19, -.255), (.38, .37, .32, -.26),
                                 (.78, .52, .44, -.26), (1.42, .64, .54, -.245)]

    def shape(self, station):
        for a, b in zip(self.profile, self.profile[1:]):
            if station <= b[0]:
                k = max(0.0, (station-a[0])/(b[0]-a[0]))
                return tuple((x + (y-x)*k)*s for x,y,s in zip(a[1:], b[1:], (self.r, self.h, 1)))
        return self.r*.11, self.h*.125, 1.01

    def side(self, station, z, sign, extra=0):
        r,h,cz = self.shape(station)
        factor = sqrt(max(0, 1-((z-cz)/h)**2))
        return station - self.origin, sign*(r*factor+extra), z

    def window_stations(self):
        start, stop = 5.33, self.p.length - 5.32
        count = {"C919": 35, "A320neo": 34, "B737-8": 37}[self.name]
        return [start + (stop-start)*i/count for i in range(count+1)]

    def windows_and_shell(self):
        stations = self.window_stations()
        start, stop, count = stations[0], stations[-1], len(stations)-1
        lo, hi, center = .10, .715, .4075
        # Continuous skin above and below the real openings. Reuse the exact
        # wall boundary at the top and bottom of each oval window cell.
        def arc(x):
            r, h, z = self.shape(x)
            low = asin((lo-z)/h)
            high = asin((hi-z)/h)
            angles = [high + (pi-2*high)*i/20 for i in range(21)]
            angles += [pi-low + (pi+2*low)*i/24 for i in range(25)]
            return [(x-self.origin, r*cos(a), z+h*sin(a)) for a in angles]

        def radial(q):
            pt = sum((Vector(v) for v in q), Vector()) / len(q)
            return Vector((0, pt.y, pt.z-self.shape(pt.x+self.origin)[2]))

        for x, x2 in zip(stations, stations[1:]):
            a, b = arc(x), arc(x2)
            self.bridge("Fuselage", "AtlasPrimary", a[:21], b[:21], radial, True, False)
            self.bridge("Fuselage", "AtlasPrimary", a[21:], b[21:], radial, True, False)
            for sign in (-1,1):
                mid, normal = (x+x2)/2, (0,sign,0)
                def oval(width, height, depth, cell=False):
                    points = []
                    for i in range(16):
                        t = i*TAU/16
                        den = max(abs(cos(t)),abs(sin(t))) if cell else (cos(t)**3 * cos(t)+sin(t)**4)**.25
                        points.append(self.side(mid + width*cos(t)/den, center+height*sin(t)/den, sign, depth))
                    return points
                cell = oval((x2-x)*.5, (hi-lo)*.5, 0, True)
                rim = oval(.176, .246, .004)
                pane = oval(.147, .216, -.005)
                self.bridge("Fuselage", "AtlasPrimary", cell, rim, normal, True)
                self.bridge("Windows", "Edge", rim, pane, normal)
                self.poly("Windows", "Glass", pane, normal)

        def closed_ring(x):
            if x == start or x == stop:
                r,h,z = self.shape(x)
                cut = arc(x)
                mid = (asin((lo-z)/h) + asin((hi-z)/h)) * .5
                edge = r*cos(mid)
                level = z+h*sin(mid)
                return [cut[-1],(x-self.origin,edge,level)] + cut[:21] + [(x-self.origin,-edge,level)] + cut[21:-1]
            # The lower and upper windshield rails trace separate curves around the
            # radome, instead of putting a flat visor across a longitudinal ring.
            lower = [2.18,2.46,2.66,2.67,2.56,2.45,2.34,2.19,2.05,1.92,1.84,1.79,1.77]
            upper = [3.63,3.98,4.17,4.21,4.17,4.10,3.56,3.18,2.94,2.81,2.72,2.68,2.66]
            if self.name=="B737-8":
                upper = [k-.16 for k in upper]
                lower = [k-.11 for k in lower]
            if self.name=="A320neo":
                upper = [k-.08 for k in upper]
            ring=[]
            for k in range(48):
                wt = min(k,24-k) if k<=24 else 0
                u=x
                if x in (2.05,2.60,3.35,4.20):
                    a,b=lower[wt],upper[wt]
                    u={2.05:a,2.60:a+.54*(b-a),3.35:b,4.20:(b+5)*.5}[x]
                r,h,z=self.shape(u)
                angle=k*TAU/48
                ring.append((u-self.origin, r*cos(angle), z+h*sin(angle)))
            return ring

        for xs in ([s[0] for s in self.profile if s[0] < start]+[start],
                   [stop]+[s[0] for s in self.profile if s[0]>stop]):
            for x, x2 in zip(xs, xs[1:]):
                a,b = closed_ring(x),closed_ring(x2)
                if 2.05 <= x < 3.35:
                    # Flight-deck windscreen wraps around the upper nose.
                    for k in range(48):
                        j=(k+1)%48
                        q=[a[k],a[j],b[j],b[k]]
                        masked = 2 <= k <= 21
                        if masked:
                            self.poly("Windows", "Glass", q, radial(q), True)
                        else:
                            self.poly("Fuselage", "AtlasPrimary", q, radial(q), True)
                else:
                    self.bridge("Fuselage", "AtlasPrimary", a, b, radial, True)
            if xs[0]==0:
                self.poly("Fuselage","AtlasPrimary",closed_ring(0),(-1,0,0))
            else:
                self.poly("Fuselage","Titanium",closed_ring(xs[-1]),(1,0,0))

        for x in (2.05, 3.35):
            pts = closed_ring(x)
            for k in range(2,22):
                self.rod("Windows","Carbon",pts[k],pts[k+1],.028,6)
        for k in (2,5,8,12,16,19,22):
            xs = [2.05,2.60,3.35]
            for x,x2 in zip(xs,xs[1:]):
                self.rod("Windows","Carbon",closed_ring(x)[k],closed_ring(x2)[k],.025,7)
        # Reinforce the lower edge of the side eyebrow windows.
        for k in (2,22):
            p0,p1 = closed_ring(2.60)[k],closed_ring(3.35)[k]
            self.rod("Windows","Carbon",p0,p1,.034,7)
        for sign in (-1,1):
            self.livery(sign)
            mid = count//2-1
            exits = [(.5*(stations[i]+stations[i+1]), .685) for i in (mid,mid+1)]
            for x,scale in ((4.67,1),(self.p.length-4.68,1), *exits):
                self.door(x,sign,scale)
        # Short APU outlet and dorsal antennae.
        self.rod("Fuselage","Steel",(self.origin-.1,0,1.02),(self.origin+.015,0,1.02),.16,18)
        for station in (8.6, 21.3, self.p.length-10):
            self.box("Fuselage","Porcelain",(station-self.origin,0,self.h+.097),(.17,.045,.24),.30)
        self.rod("Fuselage","Red",(-1,0,self.h),(-1,0,self.h+.082),.092,12,.067)

    def door(self, station, sign, scale):
        z0=.16 if scale==1 else .315
        def outline(width,height,extra):
            return [self.side(station + width * cos(a)/(cos(a)**8+sin(a)**8)**.125,
                              z0 + height * sin(a)/(cos(a)**8+sin(a)**8)**.125,sign,extra)
                    for a in [TAU*i/24 for i in range(24)]]
        outer = outline(.466*scale,.915*scale,.021)
        inner = outline(.438*scale,.89*scale,.025)
        self.bridge("Doors","Titanium",outer,inner,(0,sign,0))
        for z, w, paint in ((z0+.20,.105,"Glass"), (z0-.15,.095,"Edge"), (z0+.48,.071,"Red")):
            if scale<1 and paint=="Glass": continue
            h=.123 if paint=="Glass" else .016
            poly = [self.side(station + dx,z+dz,sign,.041) for dx,dz in ((-w,-h),(w,-h),(w,h),(-w,h))]
            self.poly("Doors",paint,poly,(0,sign,0))

    def livery(self, sign):
        L = self.p.length
        points = [(1.1,-.475,.015),(2.05,-.59,.049),(3.35,-.705,.09),(4.2,-.79,.122),(5,-.82,.145),
                  (self.p.nose,-.85,.16),(L*.51,-.85,.16),(L*.60,-.815,.18),
                  (L*.685,-.7,.215),(L*.76,-.49,.27),(L-7.4,-.245,.32),(L-6.2,-.012,.36),
                  (L-4.8,.258,.43),(L-3.4,.604,.33),(L-2.1,.89,.18),(L-1.1,1.04,.088)]
        for low, high, color in ((-.10, .76, "AtlasSecondary"),(.86,1.06,"AtlasAccent")):
            for a,b in zip(points,points[1:]):
                n = max(2, int((b[0]-a[0])/.48))
                def station(i):
                    return tuple(v+(w-v)*i/n for v,w in zip(a,b))
                for i in range(n):
                    first,second=station(i),station(i+1)
                    q=[self.side(x,z+w*f,sign,.029) for (x,z,w),f in
                       ((first,low),(second,low),(second,high),(first,high))]
                    self.poly("Fuselage",color,q,(0,sign,0),True)
        # Raised, conformal graphics use Blender's bundled outline font.
        for label, x, size in (("ATLAS   /   "+self.name.upper(), 9.7, .41), ("FLIGHT   017", self.p.length-11, .21)):
            font=bpy.data.curves.new("Lettering", "FONT")
            font.body=label
            font.align_x='CENTER'
            font.align_y='CENTER'
            font.size=size
            font.resolution_u=3
            obj=bpy.data.objects.new("Lettering",font)
            self.coll.objects.link(obj)
            mesh=bpy.data.meshes.new_from_object(obj.evaluated_get(bpy.context.evaluated_depsgraph_get()))
            verts=[self.side(x-sign*v.co.x,v.co.y-.248,sign,.027) for v in mesh.vertices]
            for face in mesh.polygons:
                self.poly("Fuselage","Ink",[verts[i] for i in face.vertices],(0,sign,0))
            bpy.data.objects.remove(obj,do_unlink=True)
            bpy.data.meshes.remove(mesh)
            bpy.data.curves.remove(font)

    def wing(self, sign, tag):
        span = self.p.span / 2
        root = self.p.root*self.p.length-self.origin
        wing = "Wing"+tag
        flaps = "Flaps"+tag
        spoiler = "Spoilers"+tag
        # (lateral position, leading edge X, trailing edge X, height, half thickness)
        stations = [(1.26,root,4.32,-1.08,.54),(2.15,root+.54,3.99,-1.08,.48),
                    (5.3,-4.12,2.56,-.84,.366),(7.15,-3.2,2.16,-.66,.285),
                    (10.6,-1.35,3.36,-.28,.205),(13.65,.30,4.16,.08,.144),
                    (16.10,1.66,4.78,.38,.101),(span-.87,2.22,4.85,.56,.085)]
        if self.name == "B737-8":
            stations = [(y,x1+.10,x2-.2,z+.13,t) for y,x1,x2,z,t in stations]
        def foil(station, u, upper):
            y, a, b, z, t = station
            camber = (.16*sin(pi*u)-.025)*t
            offset = max(.022,t * (2.57*sqrt(u)*(1-u)+.019))
            return (a+u*(b-a), sign*y, z+camber+upper*offset)
        self.group(wing)
        self.group(flaps,foil(stations[2], .755, 0))
        self.group(spoiler,foil(stations[3], .565, 1))
        for i, (a,b) in enumerate(zip(stations, stations[1:])):
            for upper in (1,-1):
                slots = [0,.015,.065,.145,.295,.565,.745,.96,1]
                for u,v in zip(slots,slots[1:]):
                    target = wing
                    paint = "Wing"
                    if u < .065: paint = "Edge"
                    elif u>=.745 and 1<=i<=4:
                        target = flaps
                        paint = "Wing" if u<.96 else "Titanium"
                    elif .565<=u<.745 and upper>0 and 1<=i<=4:
                        paint, target = "Belly", spoiler
                    pts=[foil(st,k,upper) for st,k in ((a,u),(b,u),(b,v),(a,v))]
                    self.poly(target,paint,pts,(0,0,upper))
                    if target==spoiler:
                        self.poly(wing,"Titanium",[(x,y,z-.035) for x,y,z in pts],(0,0,1))
                for u in (.145,.565,.745):
                    pa,pb = foil(a,u,upper),foil(b,u,upper)
                    self.rod(wing,"Titanium",pa,pb,.009,4)
            for u,w,normal in ((0,wing,-1),(1,flaps if 1<=i<=4 else wing,1)):
                pts=[foil(st,u,side) for st,side in ((a,1),(a,-1),(b,-1),(b,1))]
                self.poly(w,"Edge",pts,(normal,0,0))
            if 1<=i<=4:
                for target,orient in ((wing,1),(flaps,-1)):
                    pts=[foil(st,.745,side) for st,side in ((a,1),(a,-1),(b,-1),(b,1))]
                    self.poly(target,"Titanium",pts,(orient,0,0))
                for end,direction in ((a,-sign),(b,sign)):
                    pts=[foil(end,u,side) for u,side in ((.745,-1),(.745,1),(1,1),(1,-1))]
                    self.poly(flaps,"Belly",pts,(0,direction,0))
            if i in (1,2,3,4):
                x,y,z = foil(b,.68,-1)
                self.rod(wing,"Wing",(x-.1,y,z),(b[2]+.30,y,z-.076),.125,10,.086)
                self.rod(wing,"AtlasSecondary",(b[2]+.30,y,z-.076),(b[2]+.69,y,z-.069),.086,10,.015)

        def tip(shape):
            for a,b in zip(shape,shape[1:]):
                for sign_z in (1,-1):
                    for i,j,color in ((0,.105,"Edge"),(.105,.73,"AtlasSecondary"),(.73,.85,"AtlasAccent"),(.85,1,"AtlasSecondary")):
                        pts=[foil(st,k,sign_z) for st,k in ((a,i),(b,i),(b,j),(a,j))]
                        self.poly(wing,color,pts,(0,-sign*sign_z*(b[3]-a[3]),sign_z*(b[0]-a[0])))
        last = stations[-1]
        if self.name=="B737-8":
            tip([last,(span-.42,2.92,5.14,1.00,.058),(span,4.41,5.44,2.27,.032)])
            tip([last,(span-.47,3.15,5.01,.37,.061),(span-.09,4.14,5.20,-.22,.026)])
        else:
            tall=2.74 if self.name=="A320neo" else 2.27
            tip([last,(span-.53,2.48,4.89,.77,.071),(span-.26,2.90,4.95,1.20,.056),
                 (span-.07,3.41,5.11,tall-.56,.044),(span,4.16,5.24,tall,.03)])
        self.rod(wing,"Red" if sign<0 else "Green",(2.14,sign*(span-.87),last[3]),
                 (2.38,sign*(span-.63),last[3]+.135),.082,10,.051)
        self.rod(wing,"Glow",(-4.27,sign*5.31,-.8),(-4,sign*5.31,-.8),.114,11)

    def empennage(self):
        end = self.origin
        top = self.p.height - self.p.ground
        fin = [(1.4,end-10.2,end-1.58,.25),(2.24,end-7.20,end-1.65,.273),
               (top-.68,end-3.25,end-.76,.114),(top,end-2.69,end-.65,.08)]
        for a,b in zip(fin,fin[1:]):
            for s in (-1,1):
                for u,v,paint in ((0,.061,"Edge"),(.061,.688,"AtlasSecondary"),(.688,.706,"Steel"),(.706,1,"AtlasSecondary")):
                    def finpt(st,t):
                        z,x,x2,w=st
                        return x+(x2-x)*t,s*w*(.88+.12*sin(t*pi)),z
                    self.poly("Tail",paint,[finpt(st,t) for st,t in ((a,u),(a,v),(b,v),(b,u))],(0,s,0))
            for t,dx in ((0,-1),(1,1)):
                self.poly("Tail","Edge",[(x+(x2-x)*t,s*w*.88,z) for (z,x,x2,w),s in ((a,1),(a,-1),(b,-1),(b,1))],(dx,0,0))
        for s in (-1,1):
            # A stylised horizon, common to the fictional Atlas fleet.
            for i,paint in enumerate(("Porcelain","AtlasAccent","Turquoise")):
                z0=top-3.45+i*.49
                def emblem(dx,dz):
                    return end-4.01+.30*i+dx,s*(.243-.023*i-.016*dz),z0+dz
                self.poly("Tail",paint,[emblem(-.35,0),emblem(.1,-.163),emblem(2.15,.59),emblem(1.72,.63)],(0,s,0))
            hp=[(.43,end-8.17,end-3.83,1.11,.218),(3.21,end-6.27,end-3.21,1.45,.148),
                (6.19,end-4.28,end-2.71,1.85,.052)]
            for a,b in zip(hp,hp[1:]):
                for f in (-1,1):
                    for u,v,paint in ((0,.17,"Edge"),(.17,.715,"Wing"),(.715,.74,"Steel"),(.74,1,"Belly")):
                        self.poly("Tail",paint,[(x+(x2-x)*t, s*y,z+f*w*(.24+.76*sin(pi*t)))
                            for (y,x,x2,z,w),t in ((a,u),(a,v),(b,v),(b,u))],(0,0,f))
        self.rod("Tail","Glow",(end-.74,0,top-.08),(end-.68,0,top-.08),.061,8)

    def engine(self, sign, tag):
        part,rotor = "Engine"+tag,"Rotor"+tag
        R = self.p.engine_radius
        y = sign*self.p.mounting
        z = {"A320neo": -1.69, "C919": -1.78, "B737-8": -1.46}[self.name]
        x = -6.65 if self.name!="B737-8" else -6.39
        d = self.p.engine_length
        self.group(part,(x+d*.45,y,z))
        self.group(rotor,(x+.55,y,z),parent=part)
        def ring(dx, radius, scallop=0):
            pts=[]
            for i in range(40):
                a=TAU*i/40
                dz=R*radius*sin(a)
                if self.name=="B737-8": dz=max(dz,-R*.927)
                pts.append((x+dx+(i%2)*scallop,y+R*radius*cos(a),z+dz))
            return pts
        def join(paint,start,end,cut=0):
            self.bridge(part,paint,ring(*start),ring(*end,scallop=cut),smooth=True)
        join("Steel", (.58,.80),(.095,.834))
        join("Edge",(.095,.834),(0,.886))
        join("Edge",(0,.886),(.042,.94))
        join("Edge",(.042,.94),(.235,.987))
        join("Titanium",(.235,.987),(.266,.989))
        join("AtlasNacelle",(.266,.989),(.59,1))
        join("AtlasNacelle",(.59,1),(d*.50,.976))
        join("AtlasAccent",(d*.50,.976),(d*.523,.974))
        join("AtlasNacelle",(d*.523,.974),(d*.65,.925))
        join("Titanium",(d*.65,.925),(d*.665,.913))
        chevron=.19 if self.name=="B737-8" else 0
        join("AtlasNacelle",(d*.665,.913),(d*.703,.882),chevron)
        self.bridge(part,"Edge",ring(d*.703,.882,chevron),ring(d*.67,.808),smooth=True)
        join("Carbon",(d*.67,.808),(d*.54,.66))
        self.poly(part,"Carbon",ring(d*.54,.66),(1,0,0))
        join("Steel",(d*.52,.57),(d*.84,.435))
        join("Titanium",(d*.84,.435),(d*.91,.425))
        join("Carbon",(d*.91,.425),(d*.911,.225))
        join("Titanium",(d*.911,.225),(d,.028))
        self.poly(part,"Rubber",ring(.601,.827),(-1,0,0))
        def blade(r,a,offset=0):
            return (x+.532+offset,y+R*r*cos(a),z+R*r*sin(a))
        for i in range(18):
            a=TAU*i/18
            self.poly(rotor,"Titanium",[blade(.161,a-.08),blade(.45,a-.003,-.02),blade(.808,a+.25,.035),
                                        blade(.81,a+.476),blade(.45,a+.165,-.028),blade(.162,a+.22)],(-1,0,0),True)
            self.rod(rotor,"Edge",blade(.42,a-.01,-.02),blade(.796,a+.248,.036),.007,4)
        self.rod(rotor,"Carbon",(x+.305,y,z),(x+.545,y,z),.054,20,R*.227)
        for i in range(21):
            def spiral(k):
                t=k/21
                return blade(.019+.153*t,7.2*t,-.255+.155*t)
            self.rod(rotor,"Porcelain",spiral(i),spiral(i+1),.014,5)
        for s in (-1,1):
            yp=y+s*.151
            self.poly(part,"Wing",[(x+.94,yp,z+.76),(x+1.44,yp,z+1.47),(-.64,yp,-.76),
                                   (-1.15,yp,-1.43),(x+2.86,yp,z+.53)],(0,s,0))
        self.box(part,"Wing",(-3.38,y,z+.92),(3.91,.286,.53),.11)
        self.rod(part,"Titanium",(x+.58,y+sign*R*.73,z+R*.71),(x+2.04,y+sign*R*.65,z+R*.71),.026,6)

    def gear(self, name, x, y, top, nose=False):
        self.group(name,(x,y,top))
        z=-self.p.ground
        radius=.37 if nose else .574
        axle=z+radius
        self.rod(name,"Belly",(x,y,top),(x,y,axle+.32),.124 if nose else .177,12)
        self.rod(name,"Edge",(x,y,axle+.49),(x,y,axle),.096 if nose else .133,12)
        self.rod(name,"Steel",(x,y-.424,axle),(x,y+.424,axle),.093,10)
        self.rod(name,"Titanium",(x-.78,y,top),(x,y,axle+.24),.067,9)
        if not nose:
            self.rod(name,"Steel",(x,y*.65,top),(x,y,axle+.36),.081,10)
            self.box(name,"Wing",(x+.09,y*1.064,top-.42),(.69,.061,.97),-.16)
        else:
            self.box(name,"Wing",(x-.325,y,top-.345),(.058,.53,.71))
            self.rod(name,"Glow",(x-.161,y,axle+.282),(x-.08,y,axle+.282),.087,10)
        for s in (-1,1):
            center=y+s*(.245 if nose else .333)
            def tire(t,r):
                return [(x+radius*r*cos(a),center+radius*t,axle+radius*r*sin(a))
                        for a in [TAU*i/24 for i in range(24)]]
            profile=[(-.315,.54),(-.312,.78),(-.233,.946),(-.128,1),(.128,1),(.233,.946),(.312,.78),(.315,.54)]
            for a,b in zip(profile,profile[1:]):
                self.bridge(name,"Rubber",tire(*b),tire(*a),smooth=True)
            self.rod(name,"Titanium",(x,center-radius*.305,axle),(x,center+radius*.305,axle),radius*.566,20)
            self.rod(name,"Belly",(x,center,axle),(x,center+s*radius*.326,axle),radius*.415,18)
            self.rod(name,"Steel",(x,center,axle),(x,center+s*radius*.358,axle),radius*.231,14)
            for i in range(8):
                a=i*TAU/8
                dx,dz=radius*.334*cos(a),radius*.334*sin(a)
                self.rod(name,"Steel",(x+dx,center+s*radius*.324,axle+dz),
                         (x+dx,center+s*radius*.345,axle+dz),radius*.048,5)

    def cushion(self, center, width, material):
        x,y,z=center
        w=width*.5
        def sideplate(offset):
            return [(x+offset+.117*dz,y+dy,z+dz) for dy,dz in
                    ((-w,-.43),(w,-.43),(w,.19),(w-.029,.247),
                     (w-.038,.347),(-w+.038,.347),(-w+.029,.247),(-w,.19))]
        a,b=sideplate(-.056),sideplate(.056)
        self.bridge("Interior",material,a,b)
        self.poly("Interior",material,a,(-1,0,0))
        self.poly("Interior",material,b,(1,0,0))

    def cabin(self):
        L = self.p.length
        floor = -.689
        ends=[3.36,4.20,5.12,6.8,L-9,L-7.4,L-6.2,L-5.42,L-4.51]
        def slab(station):
            half=self.side(station,floor-.06,1)[1]-.083
            return [(station-self.origin,side*half,floor+dz) for side,dz in
                    ((1,-.05),(1,.05),(-1,.05),(-1,-.05))]
        for a,b in zip(ends,ends[1:]):
            self.bridge("Interior","Runner",slab(a),slab(b))
        for s in (-1,1):
            self.box("Interior","Glow",(-.59,s*.26,floor+.058),(L-9.33,.021,.017))
            self.box("CabinRoof","Liner",(-.38,s*.93,1.263),(L-12.05,.486,.291))
            self.box("CabinRoof","Glow",(-.38,s*.82,1.11),(L-12.14,.051,.032))
            for ix in range(16):
                x=-self.origin+5.65+ix*(L-12.1)/16
                self.box("CabinRoof","Belly",(x,s*.688,1.27),(.014,.022,.28))
            # Entry vestibule and aft galley.
            for x in (-self.origin+5.28,self.origin-5.25):
                self.box("Interior","Liner",(x,s*.78,.104),(.119,1.025,1.56))
                self.box("Interior","Turquoise",(x+.064,s*.78,.689),(.021,1.025,.062))
        for rowcount, widths, start, stop in self.p.rows:
            premium = widths==2
            stop=min(L-5.56,stop)
            pitch = (stop-start)/rowcount
            for i in range(rowcount):
                x=start+pitch*(i+.5)-self.origin
                side_space=min(self.side(x+self.origin+.337,z,1)[1] for z in (-.46,.68))
                seat=min(self.r-.53,side_space-.35)/widths
                for s in (-1,1):
                    self.box("Interior","Steel",(x,s*(.278+seat*widths/2),floor+.18),(.28,seat*widths-.13,.26))
                    for j in range(widths):
                        y = s*(.278 + (j+.5)*seat)
                        width=seat-.056
                        paint="Business" if premium else "Seat"
                        self.box("Interior",paint,(x,y,floor+.414),(.529,width,.153))
                        self.cushion((x+.224,y,floor+.814),width,paint)
                        self.box("Interior","Liner" if premium else "Headrest",(x+.238,y,floor+1.198),(.119,width*.89,.182),.117)
                        self.box("Interior","Carbon",(x,s*(.278+j*seat),floor+.607),(.385,.038,.046))
                    self.box("Interior","Carbon",(x,s*(.278+widths*seat),floor+.607),(.385,.038,.046))
        # The forward flight deck has two seats, a glare shield, screens,
        # a centre pedestal and paired thrust levers. It is visible in cutaway.
        x=-self.origin
        self.box("Cockpit","Steel",(x+3.36,0,-.676),(2.60,2.18,.098))
        self.box("Cockpit","Carbon",(x+2.565,0,-.06),(.589,2.28,.688),.213)
        self.box("Cockpit","Steel",(x+2.48,0,.294),(.72,2.24,.08))
        for i in range(6):
            y=(i-2.5)*.375
            self.box("Cockpit","Screen",(x+2.916,y,.038),(.047,.312,.298),.211)
            self.box("Cockpit","Turquoise",(x+2.948,y,.075),(.009,.24,.026),.211)
            self.box("Cockpit","Glow",(x+2.965,y,.19),(.018,.121,.016))
        self.box("Cockpit","Titanium",(x+3.32,0,-.296),(1.44,.36,.593))
        for s in (-1,1):
            self.box("Cockpit","Steel",(x+3.742,s*.669,-.278),(.661,.55,.261))
            self.box("Cockpit","Seat",(x+4.018,s*.669,.123),(.213,.55,.977),.15)
            self.box("Cockpit","Headrest",(x+4.045,s*.669,.614),(.19,.437,.214))
            self.rod("Cockpit","Titanium",(x+3.22,s*.074,0),(x+3.15,s*.074,.198),.024,8)
            self.rod("Cockpit","Carbon",(x+3.15,s*.115,.198),(x+3.15,s*.028,.198),.046,9)
            if self.name=="B737-8":
                self.rod("Cockpit","Carbon",(x+3.103,s*.621,-.67),(x+3.22,s*.621,.067),.038)
                self.box("Cockpit","Carbon",(x+3.22,s*.621,.067),(.038,.349,.034))
            else:
                self.rod("Cockpit","Carbon",(x+3.37,s*1.126,-.23),(x+3.38,s*1.126,.035),.041)

    def cabin_liner(self):
        """Inward-facing walkthrough shell, aligned with the exterior windows.

        The viewer is on the aisle centre line at Blender Z=0.847 m. There are
        no panels across the aisle between the two vestibules. Every light is a
        small emissive surface rather than a separate realtime light source.
        """
        group = "CabinLiner"
        self.group(group)
        stations = self.window_stations()
        x0, x1 = stations[0]-self.origin, stations[-1]-self.origin
        half = (x1-x0)*.5
        count = len(stations)-1
        sill, lintel, middle = .091, .724, .4075

        def wall(x, h, sign, inset=.065):
            return self.side(x,h,sign,-inset)

        for sign in (-1,1):
            facing = (0,-sign,0)
            for a,b in zip(stations,stations[1:]):
                mid = (a+b)/2
                # The flat oval daylight inserts match the same stations, aperture
                # heights and superellipse as the forward-facing exterior glazing.
                def frame(w,h,inset,outer=False):
                    points=[]
                    for j in range(12):
                        theta = j*TAU/12 + pi/12
                        u,v = cos(theta), sin(theta)
                        # Include all four exact rectangular corners in the wall cell.
                        div = max(abs(u),abs(v)) if outer else (u**4+v**4)**.25
                        points.append(wall(mid+w*u/div,middle+h*v/div,sign,inset))
                    return points
                cell = frame((b-a)*.5, (lintel-sill)*.5, .065, True)
                rim = frame(.210,.274,.086)
                recess = frame(.162,.222,.048)
                pane = frame(.146,.209,.025)
                self.bridge(group,"CabinPanel",cell,rim,facing,True)
                self.bridge(group,"CabinTrim",rim,recess,facing,True)
                self.bridge(group,"CabinSlate",recess,pane,facing)
                # The clearly contrasting horizon gives the eye a cue for height.
                self.poly(group,"CabinSky",pane[:6],facing)
                self.poly(group,"CabinDay",pane[6:]+[pane[0],pane[5]],facing)
                for lo,hi,paint in ((-.678,-.373,"CabinTrim"),(-.373,sill,"CabinPanel"),
                                    (lintel,.897,"CabinPanel"),(.897,.94,"CabinWarm")):
                    self.poly(group,paint,[wall(x,z,sign) for x,z in ((a,lo),(b,lo),(b,hi),(a,hi))],
                              facing,True)
                # Conceal the tapered area behind the lower edge of the overhead bins.
                self.poly(group,"CabinPanel",[wall(a,.94,sign),wall(b,.94,sign),
                          (b-self.origin,sign*1.23,1.008),(a-self.origin,sign*1.23,1.008)],(0,0,-1))
                self.poly(group,"Runner",[wall(a,-.678,sign),wall(b,-.678,sign),
                          (b-self.origin,sign*1.24,-.664),(a-self.origin,sign*1.24,-.664)],(0,0,1))

            # Cross-section from the outside toward the aisle. Rounded stowage
            # bins roll into a continuous cove, leaving the full centre aisle open.
            rails = [(1.23,1.008),(1.016,1.029),(.990,1.031),(.822,1.043),
                     (.781,1.05),(.686,1.083),(.626,1.137),(.588,1.224),
                     (.555,1.388),(.515,1.478),(.479,1.491),(.437,1.496),
                     (.366,1.627),(.157,1.679),(0,1.686)]
            paints = ["CabinTrim","CabinWarm","CabinPanel","CabinCove",
                      "CabinLid","CabinLid","CabinLid","CabinPanel",
                      "CabinPanel","CabinTrim","CabinWarm","CabinLid",
                      "CabinPanel","CabinPanel"]
            def cross(x):
                return [(x,sign*y,z) for y,z in rails]
            A, B = cross(x0),cross(x1)
            for j,color in enumerate(paints):
                self.poly(group,color,[A[j],B[j],B[j+1],A[j+1]],(0,-sign,-1))
            # Panel divisions, shallow handles and the passenger service strip.
            bins = (count+1)//2
            for i in range(bins):
                a,b = x0 + 2*half*i/bins, x0 + 2*half*(i+1)/bins
                x=(a+b)*.5
                seam = [(a,y-sign*.005,z-.002) for _,y,z in cross(a)[4:10]]
                self.bridge(group,"CabinTrim",seam,[(a+.015,y,z) for _,y,z in seam],
                            (0,-sign,-1),False,False)
                self.box(group,"CabinTrim",(x,.587*sign,1.208),(.287,.024,.043))
                self.box(group,"CabinSlate",(x,.571*sign,1.213),(.168,.011,.017))
                self.box(group,"CabinTrim",(x,.907*sign,1.032),(.385,.095,.015))
                for dx in (-.116,.116):
                    self.rod(group,"CabinWarm",(x+dx,.907*sign,1.021),(x+dx,.907*sign,1.031),.029,8)
                self.box(group,"CabinTrim",(a,.293*sign,1.641),(.019,.192,.014))

        # Close both vestibules, with the forward door on the sight line instead of
        # a view into the exterior environment beyond the aircraft.
        for x,direction in ((x0,1),(x1,-1)):
            end = stations[0] if direction==1 else stations[-1]
            edge = [(x,y,z) for y,z in rails]
            outline = [wall(end,z,1) for z in (-.678,-.37,sill,lintel,.94)] + edge
            profile = outline + [(px,-py,pz) for px,py,pz in reversed(outline[:-1])]
            self.poly(group,"CabinPanel",profile,(direction,0,0))
            self.box(group,"CabinTrim",(x+direction*.076,0,.314),(.033,.856,1.903))
            self.box(group,"CabinSlate",(x+direction*.098,0,.295),(.014,.762,1.813))
            self.box(group,"CabinLid",(x+direction*.108,0,.295),(.009,.664,1.727))
            self.box(group,"CabinSlate",(x+direction*.127,.235,.319),(.031,.075,.161))
            self.box(group,"CabinCove",(x+direction*.125,0,1.365),(.031,.473,.048))
            for sign in (-1,1):
                self.box(group,"CabinWarm",(x+direction*.096,sign*.451,.313),(.025,.027,1.749))

    def build(self):
        self.windows_and_shell()
        self.cabin()
        self.cabin_liner()
        self.empennage()
        self.gear("NoseGear",4.71-self.origin,0,-1.71,True)
        for s,t in ((-1,"L"),(1,"R")):
            self.wing(s,t)
            self.engine(s,t)
            self.gear("MainGear"+t,1.5,s*(2.91 if self.name=="B737-8" else 3.67),-1.171)
        self.bake()


def export(plane,folder):
    root=folder/plane.name
    scene=bpy.context.scene
    scene.unit_settings.system='METRIC'
    scene.unit_settings.scale_length=1
    scene.name=plane.name
    bpy.context.preferences.filepaths.save_version=0
    # Keep the walkthrough shell editable without duplicating the overview bins
    # in the standard .blend or in downstream airport animations.
    liner = plane.nodes["CabinLiner"]
    for obj in liner.children_recursive:
        obj.hide_render = True
        obj.hide_set(True)
    bpy.ops.wm.save_as_mainfile(filepath=str(root.with_suffix(".blend")),compress=True)
    for obj in liner.children_recursive:
        obj.hide_render = False
        obj.hide_set(False)
    # Keep the normal editable airframe and airport animation free of duplicate
    # surfaces. The extra selectable section is only included in the app asset.
    plane.add_cutaway()
    # Bake the axis conversion into geometry and local hinge offsets. Blender's
    # USD writer otherwise stores it on a parent, making in-app local axes differ.
    conversion=Matrix.Rotation(-pi/2, 4, 'X')
    for obj in plane.coll.objects:
        obj.location=conversion @ obj.location
        if obj.type=='MESH':
            obj.data.transform(conversion)
            obj.data.update()
    plane.root.rotation_euler.x=pi/2  # Cancel the USD exporter's top-level -90 degree rotation.
    bpy.context.view_layer.update()
    bpy.ops.wm.usd_export(filepath=str(root.with_suffix(".usdz")),check_existing=False,
        collection=plane.coll.name,export_normals=True,export_materials=True,
        export_uvmaps=False,export_mesh_colors=False,export_custom_properties=False,
        export_lights=False,export_cameras=False,convert_world_material=False,
        root_prim_path="",convert_orientation=True,export_global_up_selection='Y',
        export_global_forward_selection='NEGATIVE_Z',meters_per_unit=1,convert_scene_units='METERS',
        triangulate_meshes=True)
    stats={"model":plane.name,"ground":plane.p.ground,"length":plane.p.length,"span":plane.p.span,
           "mainGearX":1.5,"seatCount":plane.root['seatCount'],
           "triangles":sum(len(p.vertices)-2 for obj in plane.coll.objects if obj.type=='MESH' for p in obj.data.polygons),
           "meshes":sum(obj.type=='MESH' for obj in plane.coll.objects),
           "pivots":{name:[round(c,4) for c in (conversion@pos)] for name,pos in plane.pivots.items()}}
    root.with_suffix(".json").write_text(json.dumps(stats,indent=2)+"\n")
    print(plane.name,stats['triangles'],'triangles',stats['meshes'],'meshes',flush=True)


def preview(folder, name, views=("Exterior", "Cutaway", "Cabin")):
    """Render an optional inspection image. Keep lights and cameras out of the model asset."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    plane=Aircraft(name)
    plane.build()
    plane.add_cutaway()
    for group in ("FuselageSection","CabinLiner"):
        for obj in plane.nodes[group].children_recursive:
            obj.hide_render=True
    scene=bpy.context.scene
    scene.render.engine="CYCLES"
    scene.render.threads_mode="FIXED"
    scene.render.threads=2
    scene.cycles.samples=6
    scene.cycles.use_denoising=True
    scene.cycles.max_bounces=4
    scene.render.resolution_x, scene.render.resolution_y=1280,768
    scene.render.resolution_percentage=100
    scene.view_settings.view_transform="AgX"
    scene.view_settings.look="AgX - Medium High Contrast"
    scene.world=bpy.data.worlds.new("Light")
    if scene.world.node_tree is None:
        scene.world.use_nodes=True
    bg=scene.world.node_tree.nodes["Background"]
    bg.inputs[0].default_value=(.525,.68,.86,1)
    bg.inputs[1].default_value=.92
    for pos,energy,size,color in (((-14,-28,37),22000,24,(1,1,1)),((8,21,15),14800,18,(1,.824,.71))):
        bpy.ops.object.light_add(type="AREA",location=pos)
        key=bpy.context.object
        key.rotation_euler=(-key.location).to_track_quat("-Z","Y").to_euler()
        key.data.energy=energy
        key.data.size=size
        key.data.color=color
    bpy.ops.mesh.primitive_plane_add(size=220,location=(0,0,-PROFILES[name].ground-.008))
    bpy.context.object.data.materials.append(bpy.data.materials["Belly"])
    bpy.ops.object.camera_add(location=(-41,-55,22))
    camera=bpy.context.object
    scene.camera=camera
    camera.data.type="ORTHO"
    camera.rotation_euler=(Vector((0,0,1.35))-camera.location).to_track_quat("-Z","Y").to_euler()
    camera.data.ortho_scale=42.5
    if "Exterior" in views:
        scene.render.filepath=str(folder/(name+"-Exterior.png"))
        bpy.ops.render.render(write_still=True)
    if "Cabin" in views:
        # Match AtlasInteriorView and ModelSceneController's vertical field of view.
        for part in plane.nodes:
            if part=="AtlasAircraft":
                continue
            for obj in plane.nodes[part].children_recursive:
                obj.hide_render = part not in ("Interior","CabinLiner")
        angle=.045
        target=Vector((-4.8,0,.6))
        camera.location=target+Vector((cos(angle),0,sin(angle)))*5.5
        camera.rotation_euler=(target-camera.location).to_track_quat("-Z","Y").to_euler()
        camera.data.type="PERSP"
        camera.data.sensor_fit="VERTICAL"
        camera.data.sensor_height=24
        camera.data.lens=12/tan(radians(23))
        camera.data.clip_start=.005
        scene.render.filepath=str(folder/(name+"-Cabin.png"))
        bpy.ops.render.render(write_still=True)
        for obj in plane.coll.objects:
            obj.hide_render = obj.parent == plane.nodes["CabinLiner"]
        camera.data.type="ORTHO"
    if "Cutaway" not in views:
        return
    for obj in plane.nodes["FuselageSection"].children_recursive:
        obj.hide_render=False
    for group in ("Fuselage","Doors","Windows","CabinRoof"):
        for obj in bpy.data.objects[group].children_recursive:
            obj.hide_render=True
    camera.location=(-4,-18,16)
    camera.rotation_euler=(Vector((-11.6,0,.19))-camera.location).to_track_quat("-Z","Y").to_euler()
    camera.data.ortho_scale=20
    scene.render.filepath=str(folder/(name+"-Cutaway.png"))
    bpy.ops.render.render(write_still=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--type',choices=PROFILES.keys())
    parser.add_argument('--output',type=Path,default=OUTPUT)
    parser.add_argument('--preview',action='store_true')
    args=parser.parse_args()
    folder=args.output.resolve()
    folder.mkdir(exist_ok=True,parents=True)
    for name in ([args.type] if args.type else PROFILES):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        plane=Aircraft(name)
        plane.build()
        export(plane,folder)
        if args.preview:
            preview(folder,name)


if __name__=="__main__":
    main()
