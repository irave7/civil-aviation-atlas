#!/usr/bin/env python3
"""Original procedural airliners for the Civil Aviation Atlas (bpy 5.2).

Run with a Python that has bpy installed:
    python Build/blender-aircraft.py [--type C919] [--output DIR] [--preview]
    python Build/blender-aircraft.py --render-only --type A380-800 --type B747-8I
    python Build/blender-aircraft.py --metadata-only  # refresh fitted hinge axes only
    python Build/blender-aircraft.py --verify-only  # macOS, usdchecker and usdcat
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
import re
from math import asin, cos, pi, radians, sin, sqrt, tan
from pathlib import Path

import bpy
from mathutils import Vector, Matrix

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT.parents[1] / "outputs/民航图鉴-1.9-Blender/客机"
TAU = 2 * pi


@dataclass(frozen=True)
class Zone:
    label: str
    rows: int
    blocks: tuple
    start: float
    end: float
    last: tuple
    deck: int

    @property
    def count(self):
        return (self.rows-1)*sum(self.blocks) + sum(self.last)


@dataclass(frozen=True)
class Profile:
    identifier: str
    length: float
    span: float
    height: float
    width: float
    depth: float
    nose: float
    ground: float
    engine_radius: float
    engine_length: float
    root: float
    chord: float
    sweep: float
    main_axles: int
    body_axles: int
    body: str
    tip: str
    flat: bool
    chevrons: bool
    zones: tuple

    @property
    def decks(self):
        return 2 if self.body in ("hump", "fullDeck") else 1

    @property
    def central_truck(self):
        return self.decks == 1 and self.body_axles > 0

    @property
    def engine_count(self):
        # The single-deck A340 and double-deck 747/A380 have distinct wheel layouts.
        return 4 if self.central_truck or self.decks == 2 else 2

    @property
    def wide(self):
        return self.width > 4.3

    @property
    def hump(self):
        return self.body == "hump"

    @property
    def floor(self):
        if self.body == "fullDeck": return -1.23
        if self.hump: return -1.10
        return -min(1.16, .184*self.depth) if self.wide else -.689

    @property
    def upper(self):
        return (1.64 if self.hump else 1.24) if self.decks == 2 else None

    @property
    def main_x(self):
        return round(max(.81,(self.root+.208)*self.length - self.length*.5 + .79),3)

    def aisle(self, deck=0):
        # Positive is the port aisle in app space. The asymmetric A220 uses a
        # displaced single aisle; both rows of a twin-aisle jet share fixed lanes.
        if self.identifier.startswith("a220-"): return .206
        if not self.wide or (deck and self.hump): return 0.
        if deck: return 1.03
        return round(self.width * .179, 3)

    def camera(self, deck=0):
        z = self.upper if deck else self.floor
        x = -.12*self.length
        if deck and self.hump:
            x = -.5*self.length + 14.8
        return dict(x=round(x,3), y=round(z+1.289,3), z=self.aisle(deck), distance=5.5)

    def wing_geometry(self):
        """Common stations for mesh generation and the app's swept hinge axes."""
        span = self.span/2
        root = self.root*self.length-self.length*.5
        span_scale = span/17.90
        rounded = self.tip in ("plain","raked")
        tip_length = {"plain":.44,"fence":.18,"canted":1.28,"raked":2.7}.get(self.tip,.92)*span_scale
        start = self.width*.5*.68
        tip = span-tip_length
        root_z = -self.depth*.5*.576
        stations = []
        # Lateral distance, leading edge X, trailing edge X, height, half thickness.
        for u,chord in ((0,1),(.058,.921),(.246,.615),(.37,.49),(.581,.408),(.778,.294),(.928,.235),(1,.191)):
            y = start+(tip-start)*u
            lead = root+(y-start)*(self.sweep+.031)+(.64*span_scale*u**4 if rounded else 0)
            trailing = lead+chord*self.chord*self.length
            height = root_z+max(0,y-self.width*.5)*(.121 if self.tip=="raked" else .108)
            if self.identifier.startswith("b787"):
                height += .62*u**3
            stations.append((y,lead,trailing,height,.052*chord*self.chord*self.length))
        return stations,span_scale,tip_length

    @staticmethod
    def foil(station,u,upper,sign):
        y,a,b,z,t = station
        camber = (.16*sin(pi*u)-.025)*t
        offset = max(.022,t*(2.57*sqrt(u)*(1-u)+.019))
        return (a+u*(b-a),sign*y,z+camber+upper*offset)

    def hinge(self, spoiler=False):
        """Fit through the leading seam of the port control surface in app space.
        Use both flap skins' midpoint or the upper spoiler skin at each station.
        """
        stations,_,_ = self.wing_geometry()
        points = [self.foil(station,.565 if spoiler else .745,1 if spoiler else 0,-1)
                  for station in stations[1:6]]
        return fit_hinge([(x,z,-y) for x,y,z in points])

    def manifest(self, name):
        info = dict(id=self.identifier, model=name, file=name+".usdz", length=self.length,
                    span=self.span, height=self.height, ground=self.ground, mainGearX=self.main_x,
                    seatCount=sum(zone.count for zone in self.zones), engineCount=self.engine_count,
                    mainAxles=self.main_axles, bodyAxles=self.body_axles, deckCount=self.decks,
                    aisleZ=self.aisle(), upperDeckZ=self.upper, interiorCamera=self.camera(),
                    flapHinge=self.hinge(), spoilerHinge=self.hinge(spoiler=True),
                    seatsByDeck=[sum(zone.count for zone in self.zones if zone.deck==d) for d in range(self.decks)])
        if self.decks==2:
            info["upperInteriorCamera"]=self.camera(1)
        return info


def fit_hinge(points):
    """Orthogonal least-squares line through an ordered set of 3D samples.
    The centroid is on the line; the principal component points towards the tip.
    """
    center = [sum(values)/len(points) for values in zip(*points)]
    offsets = [[p-c for p,c in zip(point,center)] for point in points]
    direction = [0.,0.,1.]
    for _ in range(12):
        # Power iteration on the 3x3 scatter matrix, without a NumPy dependency.
        along = [sum(v*d for v,d in zip(row,direction)) for row in offsets]
        projected = [sum(t*value for value,t in zip(column,along)) for column in zip(*offsets)]
        length = sqrt(sum(v*v for v in projected))
        direction = [v/length for v in projected]
    if direction[2] < 0:
        direction = [-v for v in direction]
    return [round(v,7) for v in center+direction]


def read_profiles():
    """Read the app's public dimensions and representative first seat plan.
    Fail on unrecognised/partial layouts, rather than silently substituting seats.
    """
    files = ROOT / "App"
    catalogue = "\n".join((files / f).read_text() for f in ("AtlasData.swift","AdditionalAircraftCatalog.swift"))
    models = (files / "AircraftModels.swift").read_text()
    shapes = dict(re.findall(r'case "([^"]+)":\s+self\.init\(([^)\n]+)\)',models))
    # A350-900 is modeled explicitly in Swift, outside the generic geometry table.
    for key in ("a350-900","a350-900ulr"):
        shapes[key] = '.tapered, .sharklet, 5.94, 5.96, 17.05, 8.2, .311, .354, .66, 2, 0, 1.89, 7.08, "Trent XWB-84"'
    names = {**{f"b737-max{n}":f"B737-{n}" for n in range(7,11)},
             "a319neo":"A319neo",
             **{f"a32{x}{tail}":f"A32{x}{tail}" for x in (0,1) for tail in ("neo","ceo")}}
    result = {}
    for entry in catalogue.split("AircraftProfile(")[1:]:
        found = re.match(r'\s*id: "([^"]+)", modelName:[^\n]+manufacturer: \.(airbus|boeing|comac|embraer)',entry)
        if not found: continue
        key=found[1]
        length,span = map(float,re.search(r'lengthM: ([\d.]+), wingspanM: ([\d.]+)',entry).groups())
        shape=shapes[key]
        f = [value.strip() for value in shape.split(",")]
        body,tip = f[0][1:],f[1][1:]
        width,depth,height,nose,root,chord,sweep,ax,body_ax,er,el = map(float,f[2:13])
        clearance = re.search(r"groundClearance: ([\d.]+)",shape)
        ground=depth/2+(float(clearance[1]) if clearance else (2.05 if width>4.3 else 1.42))
        if key.startswith("b737"): ground=3.17
        if key.startswith(("a32", "a31")): ground=3.53
        if key=="c919": ground=3.64
        # Some profiles have multiple cabin() calls. Match only the first plan,
        # including multiline helper calls such as the E195-E2 120-seat layout.
        block = re.split(r"\], isIllustrative:|\]\)\s*,?\s*(?:cabin|deltaCabin)\(",entry,maxsplit=1)[0]
        block = re.sub(r'AircraftCabinZone\(label: ', 'zone(',block)
        block = re.sub(r'(numberOfRows|seatGroups|startM|endM): ', '',block).replace("partialLastRow: ", "last: ")
        zones=[]
        def counts(text): return tuple(int(i.strip()) for i in text.split(","))
        for label,n,groups,a,b,tail in re.findall(
                r'zone\("([^"]+)",\s*(\d+),\s*\[([^\]]+)\],\s*([\d.]+),\s*([\d.]+)([^)]*)\)',block):
            last=re.search(r'last: \[([^\]]+)\]',tail)
            zone=Zone(label,int(n),counts(groups),float(a),float(b),counts(last[1] if last else groups),
                      int("deck: 1" in tail))
            assert len(zone.last)==len(zone.blocks) and all(a<=b for a,b in zip(zone.last,zone.blocks)), key
            zones.append(zone)
        if not zones or (body in ("fullDeck","hump")) != any(z.deck for z in zones):
            raise ValueError(f"Check cabin zones in {key}")
        name=names.get(key,key.upper())
        result[name]=Profile(key,length,span,height,width,depth,nose,round(ground,4),er,el,root,chord,
                             sweep,int(ax),int(body_ax),body,tip,"flatNacelle: true" in shape,
                             "chevrons: true" in shape,tuple(zones))
    identifiers = re.findall(r'AircraftProfile\(\s*id: "([^"]+)"', catalogue)
    if len(result) != len(identifiers) or set(identifiers) != {p.identifier for p in result.values()}:
        raise ValueError("Catalogue is incomplete. Check the Swift schema.")
    return result


PROFILES=read_profiles()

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
        self.root["seatCount"] = sum(zone.count for zone in self.p.zones)
        self.nose_factor = self.p.nose/5.9 if self.p.wide else 1.
        self.tail_factor = min(1.66, max(1., self.p.width/3.95))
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
        planes = ((0, 1, 1.91*self.nose_factor-self.origin), (0, -1, self.origin-4.27*self.tail_factor),
                  (2, 1, -self.h+.16), (1, -1, .32))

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
        if self.p.body=="pointed":
            self.profile[2:6] = [(.42, .255, .21, -.27), (.95, .43, .373, -.25),
                                 (1.5, .575, .48, -.23), (2.05, .695, .57, -.18)]
        elif self.p.body=="rounded":
            self.profile[1:5] = [(.105, .19, .19, -.255), (.38, .37, .32, -.26),
                                 (.78, .52, .44, -.26), (1.42, .64, .54, -.245)]

        for i,(x,r,h,z) in enumerate(self.profile):
            if i<10:
                self.profile[i]=(x*self.nose_factor, r,h,z*self.nose_factor)
            elif i>10:
                self.profile[i]=(end-(end-x)*self.tail_factor, r,h,z*self.tail_factor)

    def shape(self, station):
        for a, b in zip(self.profile, self.profile[1:]):
            if station <= b[0]:
                k = max(0.0, (station-a[0])/(b[0]-a[0]))
                r,h,z = tuple((x+(y-x)*k)*v for x,y,v in zip(a[1:],b[1:],(self.r,self.h,1)))
                if self.p.hump:
                    # Upper-deck fairing over the forward hold, faired back into
                    # the cylindrical barrel aft of the last upper-deck row.
                    runout = .40 if self.p.identifier=="b747-400" else .45
                    t = min(1,max(0,(runout*self.p.length-station)/6.15))
                    rise = .91*t*t*(3-2*t)*min(1,max(0,(station-1.2)/5.1))
                    h+=rise
                    z+=rise
                return r,h,z
        return self.r*.11, self.h*.125, 1.01

    def side(self, station, z, sign, extra=0):
        r,h,cz = self.shape(station)
        factor = sqrt(max(0, 1-((z-cz)/h)**2))
        return station - self.origin, sign*(r*factor+extra), z

    def window_stations(self):
        start, stop = 5.33*self.nose_factor, self.p.length-5.32*self.tail_factor
        pitch = .923 if self.name.startswith("B787") else (.845 if self.p.wide else .797)
        count = round((stop-start)/pitch)
        return [start + (stop-start)*i/count for i in range(count+1)]

    def windows_and_shell(self):
        stations = self.window_stations()
        start, stop, count = stations[0], stations[-1], len(stations)-1
        center=self.p.floor+1.0965
        lo,hi=center-.3075,center+.3075
        # Continuous skin above and below the real openings. Reuse the exact
        # wall boundary at the top and bottom of each oval window cell.
        def arc(x):
            r, h, z = self.shape(x)
            low = asin((lo-z)/h)
            high = asin((hi-z)/h)
            if self.p.decks==2 and x<=self.upper_end():
                low2=asin((self.p.upper+.736-z)/h)
                high2=asin((self.p.upper+1.351-z)/h)
                lower=[high+(low2-high)*i/5 for i in range(6)]
                top=[high2+(pi-2*high2)*i/8 for i in range(9)]
                angles=lower+top+[pi-theta for theta in reversed(lower)]
            else:
                angles = [high + (pi-2*high)*i/20 for i in range(21)]
            angles += [pi-low + (pi+2*low)*i/24 for i in range(25)]
            return [(x-self.origin, r*cos(a), z+h*sin(a)) for a in angles]

        def radial(q):
            pt = sum((Vector(v) for v in q), Vector()) / len(q)
            return Vector((0, pt.y, pt.z-self.shape(pt.x+self.origin)[2]))

        def window(x,x2,level):
            for sign in (-1,1):
                mid, normal = (x+x2)/2, (0,sign,0)
                def oval(width, height, depth, cell=False):
                    points = []
                    for i in range(16):
                        t = i*TAU/16
                        den = max(abs(cos(t)),abs(sin(t))) if cell else (cos(t)**4+sin(t)**4)**.25
                        points.append(self.side(mid+width*cos(t)/den,level+height*sin(t)/den,sign,depth))
                    return points
                cell=oval((x2-x)*.5,.3075,0,True)
                if self.name.startswith("B787"):
                    rim,pane=oval(.206,.291,.004),oval(.174,.257,-.005)
                else:
                    rim,pane=oval(.176,.246,.004),oval(.147,.216,-.005)
                self.bridge("Fuselage","AtlasPrimary",cell,rim,normal,True)
                self.bridge("Windows","Edge",rim,pane,normal)
                self.poly("Windows","Glass",pane,normal)

        for x, x2 in zip(stations, stations[1:]):
            a,b = arc(x),arc(x2)
            if self.p.decks==2 and x2<=self.upper_end() and x>=stations[1]:
                for first,last in ((0,6),(6,15),(15,21)):
                    self.bridge("Fuselage","AtlasPrimary",a[first:last],b[first:last],radial,True,False)
                window(x,x2,self.p.upper+1.0435)
            else:
                self.bridge("Fuselage","AtlasPrimary",a[:21],b[:21],radial,True,False)
            self.bridge("Fuselage","AtlasPrimary",a[21:],b[21:],radial,True,False)
            window(x,x2,center)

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
            if self.p.body=="pointed":
                upper = [k-.16 for k in upper]
                lower = [k-.11 for k in lower]
            if self.p.body=="rounded":
                upper = [k-.08 for k in upper]
            ring=[]
            for k in range(48):
                wt = min(k,24-k) if k<=24 else 0
                u=x
                section=round(x/self.nose_factor, 3)
                if section in (2.05,2.60,3.35,4.20):
                    a,b=lower[wt],upper[wt]
                    u={2.05:a,2.60:a+.54*(b-a),3.35:b,4.20:(b+5)*.5}[section]*self.nose_factor
                r,h,z=self.shape(u)
                angle=k*TAU/48
                ring.append((u-self.origin, r*cos(angle), z+h*sin(angle)))
            return ring

        for xs in ([s[0] for s in self.profile if s[0] < start]+[start],
                   [stop]+[s[0] for s in self.profile if s[0]>stop]):
            for x, x2 in zip(xs, xs[1:]):
                a,b = closed_ring(x),closed_ring(x2)
                if 2.05*self.nose_factor <= x < 3.35*self.nose_factor:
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

        mask = .065 if self.name.startswith("A350") else .028
        for x in (2.05, 3.35):
            pts = closed_ring(x*self.nose_factor)
            for k in range(2,22):
                self.rod("Windows","Carbon",pts[k],pts[k+1],mask,6)
        for k in (2,5,8,12,16,19,22):
            xs = [v*self.nose_factor for v in (2.05,2.60,3.35)]
            for x,x2 in zip(xs,xs[1:]):
                self.rod("Windows","Carbon",closed_ring(x)[k],closed_ring(x2)[k],.025,7)
        # Reinforce the lower edge of the side eyebrow windows.
        for k in (2,22):
            p0,p1 = closed_ring(2.60*self.nose_factor)[k],closed_ring(3.35*self.nose_factor)[k]
            self.rod("Windows","Carbon",p0,p1,.034,7)
        for sign in (-1,1):
            self.livery(sign)
            door_count = 5 if self.p.decks==2 or self.p.length>71 else 4 if self.p.wide or self.p.length>43 else 2
            self.door(start-.62,sign,1)
            self.door(stop+.59,sign,1)
            for idx in range(1,door_count-1):
                i=round(count*idx/(door_count-1))
                self.door((stations[i]+stations[i+1])/2,sign,1)
            if door_count==2 or self.name in {"A321neo","A321LR","A321XLR"}:
                single = self.name in {"A318","A319","A319neo","A220-100","A220-300","B737-300",
                                       "B737-500","B737-600","B737-700","E195-E2"}
                for i in ([count//2] if single else [count//2-1,count//2]):
                    self.door(.5*(stations[i]+stations[i+1]),sign,.685)
            if self.p.decks==2:
                end = self.upper_end()
                for i in range(1 if self.p.hump else 3):
                    self.door(start+2.15+i*(end-start-3.8)/2,sign,.975,upper=True)
        # Two lower-hold openings on the starboard side follow the curved shell.
        for x in (self.p.length*.254, self.p.length*.713):
            low = -self.h*.78
            height = self.p.floor - low - .125
            width = 2.34 if self.p.wide else 1.29
            for side in (-1,1):
                for i in range(8):
                    line = [self.side(x+side*width/2,low+height*j/8,1,.026) for j in (i,i+1)]
                    self.rod("Doors","Steel",*line,.017,5)
            for h in (low,low+height):
                self.rod("Doors","Steel",self.side(x-width/2,h,1,.026),
                         self.side(x+width/2,h,1,.026),.017,5)
            self.rod("Doors","Titanium",self.side(x-.135,low+.17,1,.028),
                     self.side(x+.135,low+.17,1,.028),.043,5)
        z=1.01*self.tail_factor
        self.rod("Fuselage","Steel",(self.origin-.1,0,z),(self.origin,0,z),.159*self.tail_factor,18)
        for i,station in enumerate((.26*self.p.length,.464*self.p.length,.66*self.p.length)):
            _,h,cz=self.shape(station)
            pt=station-self.origin
            if i==1:
                self.rod("Fuselage","Red",(pt,0,h+cz-.03),(pt,0,h+cz+.082),.097,12,.067)
            else:
                self.box("Fuselage","Porcelain",(pt,0,h+cz+.092),(.173,.057,.25),.31)

    def upper_end(self):
        if self.p.hump:
            return max(zone.end for zone in self.p.zones if zone.deck)+.58
        return self.p.length-6.13*self.tail_factor

    def door(self, station, sign, scale, upper=False):
        z0=(self.p.upper if upper else self.p.floor)+(.895 if scale>.9 else 1.004)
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
        if self.p.wide:
            points=[(x*self.nose_factor if x<5.3 else (L-(L-x)*self.tail_factor if x>=L-7.4 else x),
                     z*self.tail_factor, w*self.tail_factor) for x,z,w in points]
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
        for label, x, size in (("ATLAS   /   "+self.name.upper(), 9.7*self.nose_factor, .41*self.tail_factor), ("FLIGHT   017", self.p.length-11*self.tail_factor, .21*self.tail_factor)):
            font=bpy.data.curves.new("Lettering", "FONT")
            font.body=label
            font.align_x='CENTER'
            font.align_y='CENTER'
            font.size=size
            font.resolution_u=3
            obj=bpy.data.objects.new("Lettering",font)
            self.coll.objects.link(obj)
            mesh=bpy.data.meshes.new_from_object(obj.evaluated_get(bpy.context.evaluated_depsgraph_get()))
            verts=[self.side(x-sign*v.co.x,v.co.y+self.p.floor+.44,sign,.027) for v in mesh.vertices]
            for face in mesh.polygons:
                self.poly("Fuselage","Ink",[verts[i] for i in face.vertices],(0,sign,0))
            bpy.data.objects.remove(obj,do_unlink=True)
            bpy.data.meshes.remove(mesh)
            bpy.data.curves.remove(font)

    def wing(self, sign, tag):
        wing = "Wing"+tag
        flaps = "Flaps"+tag
        spoiler = "Spoilers"+tag
        stations, span_scale, tip_length = self.p.wing_geometry()
        self.wing_profile = stations
        def foil(station, u, upper):
            return self.p.foil(station,u,upper,sign)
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
        y,x,t,z,_ = last
        chord=t-x
        def end(u,a,b,h):
            return (y+u*tip_length,x+a*chord,x+b*chord,z+h*span_scale,.03*span_scale)
        if self.p.tip=="split":
            tip([last,end(.52,.26,1.1,.38),end(1,.84,1.24,1.72)])
            tip([last,end(.43,.36,1.08,-.31),end(.93,.76,1.20,-.96)])
        elif self.p.tip=="fence":
            # Short wingtip fences extend both above and below the foil.
            tip([last,end(1,.34,.852,.51)])
            tip([last,end(.75,.44,.805,-.322)])
        elif self.p.tip in ("plain","raked"):
            rake=.73 if self.p.tip=="raked" else .15
            tip([last,end(.52,rake*.53,1+rake*.34,.136),end(1,rake+.146,1+rake*.51,.338)])
        elif self.p.tip=="canted":
            tip([last,end(.55,.316,1.08,.51),end(1,.68,1.165,1.26)])
        else:
            rise=1.74 if self.p.tip=="blended" else (2.12 if not self.p.wide else 1.56)
            tip([last,end(.33,.067,1.012,.154),end(.57,.22,1.068,.491),
                 end(.85,.465,1.111,rise-.53),end(1,.757,1.21,rise)])
        self.rod(wing,"Red" if sign<0 else "Green",(x-.068,sign*y,z),
                 (x+.179,sign*(y+.102),z+.028),.083,10,.051)
        y,x,_,z,_=stations[2]
        self.rod(wing,"Glow",(x-.088,sign*y,z),(x+.16,sign*y,z),.119,11)

    def empennage(self):
        end = self.origin
        top = self.p.height - self.p.ground
        t=min(2.12,self.p.span/35.8)**.9
        fin = [(1.39*t,end-10.2*t,end-1.58*t,.25*t),(2.22*t,end-7.20*t,end-1.65*t,.273*t),
               (top-.68*t,end-3.25*t,end-.76*t,.114*t),(top,end-2.69*t,end-.65*t,.08*t)]
        for a,b in zip(fin,fin[1:]):
            for s in (-1,1):
                for u,v,paint in ((0,.061,"Edge"),(.061,.688,"AtlasSecondary"),(.688,.706,"Steel"),(.706,1,"AtlasSecondary")):
                    def finpt(st,t):
                        z,x,x2,w=st
                        return x+(x2-x)*t,s*w*(.88+.12*sin(t*pi)),z
                    self.poly("Tail",paint,[finpt(st,t) for st,t in ((a,u),(a,v),(b,v),(b,u))],(0,s,0))
            for section,dx in ((0,-1),(1,1)):
                self.poly("Tail","Edge",[(x+(x2-x)*section,s*w*.88,z) for (z,x,x2,w),s in ((a,1),(a,-1),(b,-1),(b,1))],(dx,0,0))
        for s in (-1,1):
            # A stylised horizon, common to the fictional Atlas fleet.
            for i,paint in enumerate(("Porcelain","AtlasAccent","Turquoise")):
                z0=top-(3.45-i*.49)*t
                def emblem(dx,dz):
                    return end+(-4.01+.30*i+dx)*t,s*(.248-.023*i-.016*dz)*t,z0+dz*t
                self.poly("Tail",paint,[emblem(-.35,0),emblem(.1,-.163),emblem(2.15,.59),emblem(1.72,.63)],(0,s,0))
            hp=[(.43,end-8.17,end-3.83,1.11,.218),(3.21,end-6.27,end-3.21,1.45,.148),
                (6.19,end-4.28,end-2.71,1.85,.052)]
            hp=[(y*t,end+(a-end)*t,end+(b-end)*t,z*t,w*t) for y,a,b,z,w in hp]
            for a,b in zip(hp,hp[1:]):
                for f in (-1,1):
                    for u,v,paint in ((0,.17,"Edge"),(.17,.715,"Wing"),(.715,.74,"Steel"),(.74,1,"Belly")):
                        self.poly("Tail",paint,[(x+(x2-x)*t, s*y,z+f*w*(.24+.76*sin(pi*t)))
                            for (y,x,x2,z,w),t in ((a,u),(a,v),(b,v),(b,u))],(0,0,f))
        self.rod("Tail","Glow",(end-.74*t,0,top-.08),(end-.68*t,0,top-.08),.061,8)

    def engine(self, sign, tag, outer=False):
        slot = ("Outer" if outer else "")+tag
        part,rotor = "Engine"+slot,"Rotor"+slot
        R,d=self.p.engine_radius,self.p.engine_length
        distance=self.p.span*(.318 if outer else .173 if self.p.body_axles else .163)
        start,end=next((a,b) for a,b in zip(self.wing_profile,self.wing_profile[1:]) if a[0]<=distance<=b[0])
        f=(distance-start[0])/(end[0]-start[0])
        leading=start[1]+(end[1]-start[1])*f
        base=start[3]+(end[3]-start[3])*f
        z=max(-self.p.ground+R+.472,base-R*.836)
        x,y=leading-d*.603,sign*distance
        self.group(part,(x+d*.45,y,z),parent="Engine"+tag if outer else "AtlasAircraft")
        self.group(rotor,(x+.55,y,z),parent=part)
        def ring(dx, radius, scallop=0):
            pts=[]
            for i in range(40):
                a=TAU*i/40
                dz=R*radius*sin(a)
                if self.p.flat: dz=max(dz,-R*.927)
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
        chevron=.19 if self.p.chevrons else 0
        join("AtlasNacelle",(d*.665,.913),(d*.703,.882),chevron)
        self.bridge(part,"Edge",ring(d*.703,.882,chevron),ring(d*.67,.808),smooth=True)
        join("Carbon",(d*.67,.808),(d*.54,.66))
        self.poly(part,"Carbon",ring(d*.54,.66),(1,0,0))
        join("Steel",(d*.52,.57),(d*.84,.435))
        join("Titanium",(d*.84,.435),(d*.91,.425))
        join("Carbon",(d*.91,.425),(d*.911,.225))
        join("Titanium",(d*.911,.225),(d,.028))
        self.poly(part,"Rubber",ring(.601,.827),(-1,0,0))
        # Turbine vanes form an annulus in the exhaust; keep them in the nacelle batch.
        for i in range(20):
            theta = TAU*i/20
            pts = [(x+d*f,y+R*r*cos(theta+a),z+R*r*sin(theta+a)) for f,r,a in
                   ((.913,.221,0),(.914,.415,.118),(.916,.415,.183),(.919,.221,.084))]
            self.poly(part,"Steel",pts,(1,0,0))
        def blade(r,a,offset=0):
            return (x+.532+offset,y+R*r*cos(a),z+R*r*sin(a))
        for i in range(18):
            a=TAU*i/18
            # Twisted fan sections. The back winding stays visible in an exploded view.
            blade_lead = [blade(.161,a-.08),blade(.45,a-.003,-.02),blade(.808,a+.25,.035)]
            blade_trail = [blade(.162,a+.22,.031),blade(.45,a+.165,.008),blade(.81,a+.476,.045)]
            self.bridge(rotor,"Titanium",blade_lead,blade_trail,(-1,0,0),True,False)
            self.bridge(rotor,"Steel",blade_lead,blade_trail,(1,0,0),True,False)
            self.rod(rotor,"Edge",blade(.42,a-.01,-.02),blade(.796,a+.248,.036),.007,4)
        self.rod(rotor,"Carbon",(x+.305,y,z),(x+.545,y,z),.054,20,R*.227)
        for i in range(21):
            def spiral(k):
                t=k/21
                return blade(.019+.153*t,7.2*t,-.255+.155*t)
            self.rod(rotor,"Porcelain",spiral(i),spiral(i+1),.014,5)
        # A swept pylon joins the nacelle to this engine's own wing station.
        def plate(side):
            yp=y+side*R*.109
            return [(x+.18*d,yp,z+.75*R),(x+.36*d,yp,max(base-.09,z+R*1.04)),
                    (leading+.61*d,yp,base-.036),(leading+.49*d,yp,base-R*.43),(x+.57*d,yp,z+.46*R)]
        self.poly(part,"Wing",plate(-1),(0,-1,0))
        self.poly(part,"Wing",plate(1),(0,1,0))
        self.bridge(part,"Wing",plate(1),plate(-1))
        self.rod(part,"Titanium",(x+.58,y+sign*R*.73,z+R*.71),(x+2.04,y+sign*R*.65,z+R*.71),.026,6)

    def gear(self, name, x, y, top, nose=False, body=False):
        self.group(name,(x,y,top),parent="MainGear"+name[-1] if body and not self.p.central_truck else "AtlasAircraft")
        z=-self.p.ground
        radius=(.476 if self.p.wide else .37) if nose else (.64 if self.p.wide else .574)
        axle=z+radius
        wheels=1 if nose else self.p.body_axles if body else self.p.main_axles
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
        length=(wheels-1)*radius*2.23
        if length:
            self.box(name,"Titanium",(x,y,axle),(length+.19,.36,.23))
        for i in range(wheels):
            position=x-length*.5+i*radius*2.23
            self.rod(name,"Steel",(position,y-.431,axle),(position,y+.431,axle),.101,9)
            self.paired_tires(name,position,y,axle,radius,nose)

    def paired_tires(self,name,x,y,axle,radius,nose):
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

    def cushion(self, center, width, material, group="Interior"):
        x,y,z=center
        w=width*.5
        def sideplate(offset):
            return [(x+offset+.117*dz,y+dy,z+dz) for dy,dz in
                    ((-w,-.43),(w,-.43),(w,.19),(w-.029,.247),
                     (w-.038,.347),(-w+.038,.347),(-w+.029,.247),(-w,.19))]
        a,b=sideplate(-.056),sideplate(.056)
        self.bridge(group,material,a,b)
        self.poly(group,material,a,(-1,0,0))
        self.poly(group,material,b,(1,0,0))

    def deck_limits(self,deck):
        stations=self.window_stations()
        start=stations[0]
        stop=stations[-1]
        if deck:
            start+=.62
            stop=self.upper_end()
        return start,stop

    def fit_in_shell(self,group,alt=0,scale=1,dx=0):
        """Constrain the furniture to the curved hull even at tapered end rows."""
        for (part,_),batch in self.batches.items():
            if part!=group: continue
            for i,(x,y,z) in enumerate(batch.verts):
                x+=dx
                z+=alt
                r,h,c=self.shape(x+self.origin)
                z=max(c-h+.079,min(c+h-.079,z))
                available=max(0.,self.side(x+self.origin,z,1)[1]-.017)
                batch.verts[i]=(x,min(available,max(-available,y*scale)),z)

    def cabin(self,deck=0):
        group="UpperInterior" if deck else "Interior"
        self.group(group,parent="Interior" if deck else "AtlasAircraft")
        floor=self.p.upper if deck else self.p.floor
        aisle=self.p.aisle(deck)
        wide=self.p.wide and not (self.p.hump and deck)
        start,stop=self.deck_limits(deck)
        offset=.03 if deck else -.1
        ends=[start+offset+(stop-start-offset)*i/28 for i in range(29)]
        def slab(station):
            half=self.side(station,floor-.06,1)[1]-.096
            return [(station-self.origin,side*half,floor+dz) for side,dz in
                    ((1,-.05),(1,.05),(-1,.05),(-1,-.05))]
        for a,b in zip(ends,ends[1:]):
            self.bridge(group,"Runner",slab(a),slab(b))
        lane_positions=(-aisle,aisle) if wide else (-aisle,)
        for lane in lane_positions:
            for side in (-1,1):
                self.box(group,"Glow",((start+stop)/2-self.origin,lane+side*.243,floor+.057),
                         (stop-start-.02,.021,.013))
                if not deck:
                    self.box("CabinRoof","Liner",((start+stop)/2-self.origin,lane+side*.892,floor+1.943),
                             (stop-start-.64,.45,.31))
                    self.box("CabinRoof","Glow",((start+stop)/2-self.origin,lane+side*.795,floor+1.789),
                             (stop-start-.64,.051,.032))
        for station in (start+.147,stop-.164):
            for sign in (-1,1):
                y=sign*(aisle+.789) if wide else -aisle+sign*.803
                x=station-self.origin
                self.box(group,"Liner",(x,y,floor+.803),(.117,.974,1.56))
                self.box(group,"Turquoise",(x+.064,y,floor+1.38),(.021,.973,.062))
            if wide:
                self.box(group,"Liner",(x,0,floor+.831),(.163,2*(aisle-.319),1.62))
                self.box(group,"Turquoise",(x+.087,0,floor+1.384),(.021,2*(aisle-.321),.061))
        placed=0
        zones=[zone for zone in self.p.zones if zone.deck==deck]
        for zone in zones:
            business=sum(zone.blocks)<=4 and (wide or zone.blocks==(2,2) and self.name!="E195-E2")
            first=max(start+.296,zone.start)
            final=min(stop-.292,zone.end)
            pitch=(final-first)/zone.rows
            if pitch<.52:
                raise ValueError(f"Cabin row spacing collapsed for {self.name}, {zone.label}")
            for i in range(zone.rows):
                x=first+pitch*(i+.5)-self.origin
                half=min(self.side(x+self.origin+.321,z,1)[1] for z in (floor+.295,floor+1.293))-.125
                if len(zone.blocks)==3:
                    lanes=((-half,-aisle-.254),(-aisle+.254,aisle-.254),(aisle+.254,half))
                elif wide:
                    lanes=((-half,-aisle-.254),(aisle+.254,half))
                else:
                    lanes=((-half,-aisle-.254),(-aisle+.254,half))
                effective=zone.last if i==zone.rows-1 else zone.blocks
                for (lo,hi),nominal,n in zip(lanes,zone.blocks,effective):
                    if n<=0: continue
                    step=min(.94,(hi-lo)/nominal)
                    width=max(.153,step-.041)
                    if step<.21:
                        raise ValueError(f"Check seat clearance for {self.name}, {zone.label} at {x:.2f}")
                    self.box(group,"Steel",(x,(lo+hi)/2,floor+.183),(.278,max(.11,n*step-.106),.264))
                    for j in range(n):
                        placed+=1
                        y=(lo+hi)/2+(j+.5-n*.5)*step
                        paint="Business" if business else "Seat"
                        self.box(group,paint,(x,y,floor+.414),(.529,width,.153))
                        self.cushion((x+.224,y,floor+.814),width,paint,group)
                        self.box(group,"Liner" if business else "Headrest",(x+.238,y,floor+1.198),(.119,width*.89,.182),.117)
                        # Recessed backrest insert, stowed tray and latch are
                        # flush patches, avoiding thousands of extra boxes.
                        def patch(z0,z1,span,color,dx):
                            pts=[(x+.224+.056+.117*(z-.814)+dx, y+t*width*span, floor+z)
                                 for z,t in ((z0,-1),(z0,1),(z1,1),(z1,-1))]
                            self.poly(group,color,pts,(1,0,0))
                        if wide or self.name in {"A321XLR","A321LR"}:
                            patch(.897,1.102,.39,"Carbon",.007)
                            patch(.912,1.087,.35,"Screen",.009)
                            patch(.926,.946,.26,"Turquoise",.011)
                        patch(.582,.831,.38,"CabinTrim",.009)
                        patch(.809,.854,.08,"Steel",.012)
                        if business and wide:
                            self.box(group,"CabinPanel",(x+.146,y-step*.48,floor+.756),(.716,.036,.853))

                        self.box(group,"Carbon",(x,y-step*.5,floor+.607),(.385,.037,.046))
                    self.box(group,"Carbon",(x,(lo+hi+step*n)/2,floor+.607),(.385,.037,.046))
        assert placed==sum(zone.count for zone in zones),self.name
        self.fit_in_shell(group)
        if not deck:
            self.fit_in_shell("CabinRoof")

    def lower_hold(self):
        """Curved underfloor structure with separate forward and rear loading bays.

        The visual guide shows the volume occupied by a wing box, bags and optional
        auxiliary tank space. All station choices and load arrangements are illustrative.
        """
        part="LowerHold"
        self.group(part)
        floor, bottom = self.p.floor-.14, -.80*self.h
        start,stop = self.deck_limits(0)
        a = max(start+.44, self.p.length*.18)-self.origin
        b = min(stop-.85, self.p.length*.797)-self.origin
        # Use only the common cross-section of the tapered stations for straight rails.
        def half(z):
            return min(self.side(x+self.origin,z,1)[1] for x in (a,b))-.12
        base, shoulder = half(bottom), half(floor)
        depth = floor-bottom
        middle = (a+b)/2
        self.box(part,"Steel",(middle,0,bottom),(b-a,base*2,.059))
        for side in (-1,1):
            self.box(part,"Edge",(middle,base*side*.87,bottom+.041),(b-a,.065,.042))
        count=round((b-a)/1.36)
        for step in range(count+1):
            x=a+(b-a)*step/count
            self.box(part,"Titanium",(x,0,floor),(.082,2*shoulder,.065))
            for side in (-1,1):
                self.rod(part,"Edge",(x,base*side,bottom),(x,shoulder*side,floor),.025,5)
        width=self.p.chord*self.p.length
        front=max(a+1.29,(self.p.root+.072)*self.p.length-self.origin)
        rear=min(b-1.29,front+width*.495)
        self.box(part,"Titanium",((front+rear)/2,0,bottom+.50*depth),(rear-front,base*1.83,.89*depth))
        for x in (a,front,rear,b):
            self.box(part,"CabinTrim",(x,0,bottom+.47*depth),(.09,1.87*base,.91*depth))
        # Distinguish the removable centre tanks in an LR illustration and
        # the longer continuous rear volume of the XLR.
        if self.name in {"A321LR","A321XLR"}:
            units = 3 if self.name=="A321LR" else 1
            span = 3.6 if units==3 else 4.45
            for j in range(units):
                x=rear+(j+.5)*span/units
                self.box(part,"Turquoise",(x,0,bottom+.49*depth),(span/units-.094,1.76*base,.80*depth))
                self.box(part,"Steel",(x,-.887*base,bottom+.49*depth),(.08,.023,.80*depth))
            rear += span
        for start,end in ((a,front),(rear,b)):
            if self.p.wide:
                # Trapezoidal cargo modules follow the narrowing lower shell.
                units=int((end-start-.2)/1.52)
                for i in range(units):
                    x=start+.11+(i+.5)*1.52
                    for side in (-1,1):
                        def profile(dx):
                            return [(x+dx,side*y,bottom+z*depth) for y,z in
                                    ((.03,.12),(base*.83,.12),(shoulder*.874,.67),(shoulder*.874,.89),(.03,.89))]
                        self.bridge(part,"CabinTrim",profile(-.71),profile(.71),normal=None)
                        for sign in (-1,1):
                            self.poly(part,"CabinSlate",profile(.71*sign),(sign,0,0))
                        self.box(part,"AtlasAccent",(x,side*(shoulder*.874+.006),bottom+.796*depth),(1.02,.012,.056))
            else:
                for i in range(int((end-start-.22)/.72)):
                    x=start+.48+i*.72
                    for side in (-1,1):
                        z=bottom+depth*(.31+.035*((i+side)%3))
                        self.box(part,("Business","Steel","CabinSlate","Turquoise")[(i+side)%4],
                                 (x,side*base*.459,z),(.64,base*.819,.457*depth))
                        self.box(part,"Carbon",(x,side*base*.87,z),(.212,.022,.046))
        self.fit_in_shell(part)

    def cockpit(self):
        # The forward flight deck has two seats, a glare shield, screens,
        # a centre pedestal and paired thrust levers. It is visible in cutaway.
        x=-self.origin
        self.box("Cockpit","Steel",(x+3.36,0,-.676),(2.60,2.18,.098))
        self.box("Cockpit","Carbon",(x+2.565,0,-.06),(.589,2.28,.688),.213)
        self.box("Cockpit","Steel",(x+2.48,0,.294),(.72,2.24,.08))
        for i in range(6):
            y=(i-2.5)*.375
            self.box("Cockpit","Screen",(x+2.916,y,.038),(.047,.312,.298),.211)
            # Attitude horizon and luminous tapes on the outboard displays.
            if i in (0,5):
                self.box("Cockpit","CabinSky",(x+2.956,y,.112),(.011,.174,.091),.211)
                self.box("Cockpit","Business",(x+2.937,y,.022),(.011,.174,.091),.211)
                for k in range(3):
                    self.box("Cockpit","Glow",(x+2.944+.007*k,y,.026+.033*k),(.008,.048+.019*k,.006),.211)
            else:
                self.box("Cockpit","Turquoise",(x+2.948,y,.075),(.009,.24,.026),.211)
            for side in (-1,1):
                self.box("Cockpit","Turquoise",(x+2.942,y+side*.121,.038),(.009,.017,.211),.211)
            self.rod("Cockpit","Steel",(x+2.926,y,.256),(x+2.966,y,.256),.019,8)
            self.box("Cockpit","Glow",(x+2.965,y,.19),(.018,.121,.016))
        self.box("Cockpit","Titanium",(x+3.32,0,-.296),(1.44,.36,.593))
        for j in range(self.p.engine_count):
            pitch=.282/self.p.engine_count
            y=(j-(self.p.engine_count-1)*.5)*pitch
            self.rod("Cockpit","Titanium",(x+3.22,y,0),(x+3.15,y,.198),.018,8)
            self.rod("Cockpit","Carbon",(x+3.15,y-pitch*.42,.198),(x+3.15,y+pitch*.42,.198),.041,9)
        for s in (-1,1):
            for i in range(4):
                for j in range(3):
                    self.box("Cockpit","CabinTrim" if j != 1 else "Screen",
                             (x+3.46+.067*i,s*(.032+.046*j),.011),(.048,.032,.024))
            self.box("Cockpit","Steel",(x+3.742,s*.669,-.278),(.661,.55,.261))
            self.box("Cockpit","Seat",(x+4.018,s*.669,.123),(.213,.55,.977),.15)
            self.box("Cockpit","Headrest",(x+4.045,s*.669,.614),(.19,.437,.214))
            if self.name.startswith(("B","E")):
                self.rod("Cockpit","Carbon",(x+3.103,s*.621,-.67),(x+3.22,s*.621,.067),.038)
                self.box("Cockpit","Carbon",(x+3.22,s*.621,.067),(.038,.349,.034))
            else:
                self.rod("Cockpit","Carbon",(x+3.37,s*1.126,-.23),(x+3.38,s*1.126,.035),.041)

        pilot_floor = self.p.upper if self.p.hump else -.44 if self.p.wide else self.p.floor
        self.fit_in_shell("Cockpit",alt=pilot_floor+.689,scale=min(1.19,self.r/1.96),dx=(self.nose_factor-1)*4.5)
        # Bridge the short flight-deck vestibule to its own passenger deck.
        start=4.27+(self.nose_factor-1)*4.5
        stop=self.deck_limits(int(self.p.hump))[0]
        end_level=self.p.upper if self.p.hump else self.p.floor
        for i in range(4):
            level = pilot_floor+(end_level-pilot_floor)*i/3
            self.box("Cockpit","Runner",(-self.origin+start+(i+.5)*(stop-start)/4,0,level),
                     ((stop-start)/4+.009,1.812,.089))

    def cabin_liner(self,deck=0):
        """Inward-facing walkthrough shell, aligned with the exterior windows.

        Each camera is on a clear aisle centre line, at seated-eye height
        plus a small downward viewing angle. Every light is a
        small emissive surface rather than a separate realtime light source.
        """
        group = "UpperCabinLiner" if deck else "CabinLiner"
        self.group(group,parent="CabinLiner" if deck else "AtlasAircraft")
        floor=self.p.upper if deck else self.p.floor
        rise=floor+.689
        wide=self.p.wide and not (self.p.hump and deck)
        scale=(self.p.width/3.59 if wide else min(1,self.r/1.91))
        if deck and self.p.hump: scale=.96
        start,stop=self.deck_limits(deck)
        stations=[start]+[x for x in self.window_stations() if start+.28<x<stop-.28]+[stop]
        x0, x1 = stations[0]-self.origin, stations[-1]-self.origin
        half = (x1-x0)*.5
        count = len(stations)-1
        sill, lintel, middle = .091, .724, .4075

        def wall(x, h, sign, inset=.065):
            px,py,_=self.side(x,h+rise,sign,-inset)
            return px,py/scale,h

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

        if wide:
            w=(self.p.aisle(deck)-.38)/scale
            x=(x0+x1)*.5
            self.box(group,"CabinLid",(x,0,1.329),(x1-x0,w*2,.472))
            self.box(group,"CabinPanel",(x,0,1.546),(x1-x0,w*2,.081))
            for sign in (-1,1):
                self.box(group,"CabinCove",(x,sign*w*.95,1.088),(x1-x0,.038,.021))
                for i in range(1,bins):
                    self.box(group,"CabinTrim",(x0+(x1-x0)*i/bins,sign*w,1.313),(.015,.022,.40))
        if wide:
            lane=self.p.aisle(deck)
            for (part,_),batch in self.batches.items():
                if part!=group: continue
                def recess(v):
                    x,y,z=v
                    weight=max(0.,1-abs(abs(y*scale)-lane)/.655)
                    return x,y,z+min(.36,(1.69-z)*.80)*weight if 1.00<z<1.69 else z
                batch.verts=[recess(v) for v in batch.verts]
        self.fit_in_shell(group,rise,scale)

    def build(self):
        self.windows_and_shell()
        for deck in range(self.p.decks):
            self.cabin(deck)
            self.cabin_liner(deck)
        self.cockpit()
        self.lower_hold()
        self.empennage()
        nose_x=4.71*self.nose_factor-self.origin
        self.gear("NoseGear",nose_x,0,-self.h*.75,True)
        main_y=self.p.span*(.082 if self.name.startswith("B737") else .105 if not self.p.wide else .091)
        if self.p.hump: main_y=5.62
        if self.p.body=="fullDeck": main_y=6.22
        for s,t in ((-1,"L"),(1,"R")):
            self.wing(s,t)
            self.engine(s,t)
            self.gear("MainGear"+t,self.p.main_x,s*main_y,-self.h*.575)
            if self.p.engine_count == 4:
                self.engine(s,t,outer=True)
            if self.p.decks == 2:
                self.gear("BodyGear"+t,self.p.main_x+2.94,s*1.78,-self.h*.83,body=True)
        if self.p.central_truck:
            self.gear("CenterGear",self.p.main_x+.75,0.,-self.h*.83,body=True)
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
    stats={**plane.p.manifest(plane.name),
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
    bpy.ops.mesh.primitive_plane_add(size=450,location=(0,0,-PROFILES[name].ground-.008))
    bpy.context.object.data.materials.append(bpy.data.materials["Belly"])
    bpy.ops.object.camera_add(location=(-58,-79,32))
    camera=bpy.context.object
    scene.camera=camera
    camera.data.type="ORTHO"
    camera.rotation_euler=(Vector((0,0,plane.p.height*.115))-camera.location).to_track_quat("-Z","Y").to_euler()
    camera.data.ortho_scale=max(plane.p.span*1.13,plane.p.length*1.115)
    if "Exterior" in views:
        scene.render.filepath=str(folder/(name+"-Exterior.png"))
        bpy.ops.render.render(write_still=True)
    if "Cabin" in views or "UpperCabin" in views:
        # Match AtlasInteriorView and ModelSceneController's vertical field of view.
        for part in plane.nodes:
            if part=="AtlasAircraft":
                continue
            for obj in plane.nodes[part].children_recursive:
                obj.hide_render = part not in ("Interior","CabinLiner","UpperInterior","UpperCabinLiner")
        angle=.045
        deck=int("UpperCabin" in views)
        pose=plane.p.camera(deck)
        target=Vector((pose["x"],-pose["z"],pose["y"]))
        camera.location=target+Vector((cos(angle),0,sin(angle)))*pose["distance"]
        camera.rotation_euler=(target-camera.location).to_track_quat("-Z","Y").to_euler()
        camera.data.type="PERSP"
        camera.data.sensor_fit="VERTICAL"
        camera.data.sensor_height=24
        camera.data.lens=12/tan(radians(23))
        camera.data.clip_start=.005
        scene.render.filepath=str(folder/(name+("-UpperCabin.png" if deck else "-Cabin.png")))
        bpy.ops.render.render(write_still=True)
        for obj in plane.coll.objects:
            obj.hide_render = obj.parent in (plane.nodes["CabinLiner"],plane.nodes.get("UpperCabinLiner"))
        camera.data.type="ORTHO"
    if "Cutaway" not in views:
        return
    for obj in plane.nodes["FuselageSection"].children_recursive:
        obj.hide_render=False
    for group in ("Fuselage","Doors","Windows","CabinRoof"):
        for obj in bpy.data.objects[group].children_recursive:
            obj.hide_render=True
    camera.location=(-plane.p.length*.115,-23,18)
    camera.rotation_euler=(Vector((-plane.p.length*.27,0,1 if plane.p.decks==2 else .19))-camera.location).to_track_quat("-Z","Y").to_euler()
    camera.data.ortho_scale=plane.p.length*.527
    scene.render.filepath=str(folder/(name+"-Cutaway.png"))
    bpy.ops.render.render(write_still=True)


def verify_assets(folder, selected):
    """Validate all asset contracts, including world bounds and the aisle sightlines."""
    import subprocess
    from mathutils.bvhtree import BVHTree

    rows = json.loads((folder/"aircraft-manifest.json").read_text())
    manifest = {row["model"]: row for row in rows}
    required = {"AtlasAircraft", "Fuselage", "FuselageSection", "Doors", "Windows", "Tail",
                "Cockpit", "Interior", "LowerHold", "CabinRoof", "CabinLiner", "NoseGear"}
    required.update(stem + side for stem in ("Wing","Flaps","Spoilers","Engine","Rotor","MainGear")
                    for side in ("L","R"))
    outer = {"EngineOuterL", "EngineOuterR", "RotorOuterL", "RotorOuterR"}
    double_deck = {"UpperInterior", "UpperCabinLiner", "BodyGearL", "BodyGearR"}
    total, decks = 0, 0
    for name in selected:
        data = manifest[name]
        assert data == PROFILES[name].manifest(name), f"Stale aircraft metadata for {name}"
        assert (data["upperDeckZ"] is not None) == (data["deckCount"] == 2), name
        path = folder / data["file"]
        metadata = json.loads(path.with_suffix(".json").read_text())
        assert all(metadata[key] == value for key, value in data.items()), name
        subprocess.run(["usdchecker","--arkit",str(path)],check=True,stdout=subprocess.DEVNULL)
        stage = subprocess.check_output(["usdcat",str(path)],text=True)
        assert 'upAxis = "Y"' in stage and 'metersPerUnit = 1' in stage, name
        nodes = set(re.findall(r'def Xform "([^"]+)"', stage))
        expected = required.copy()
        if data["engineCount"] == 4: expected.update(outer)
        if data["deckCount"] == 2: expected.update(double_deck)
        if PROFILES[name].central_truck: expected.add("CenterGear")
        assert expected <= nodes, (name, expected-nodes)
        assert not (nodes-expected) & (outer | double_deck | {"CenterGear"}), name
        assert all(color in stage for color in CUSTOM), name

        # Blender writes each mesh's local extent. Reapply the absolute pivot from
        # the metadata, including the nested rotors and body-gear assemblies.
        low, high = [float("inf")]*3, [float("-inf")]*3
        for mesh in stage.split("def Mesh ")[1:]:
            part = mesh.split('"')[1].split("__")[0]
            extent = re.search(r"float3\[\] extent = \[\(([^)]*)\), \(([^)]*)\)\]", mesh)
            assert extent and part in metadata["pivots"], (name, part)
            left, right = [[float(v) for v in bound.split(",")] for bound in extent.groups()]
            for axis, pivot in enumerate(metadata["pivots"][part]):
                low[axis] = min(low[axis],left[axis]+pivot)
                high[axis] = max(high[axis],right[axis]+pivot)
        actual = [b-a for a,b in zip(low,high)] + [-low[1]]
        desired = [data[key] for key in ("length","height","span","ground")]
        assert all(abs(a-b)<.03 for a,b in zip(actual,desired)), (name,actual,desired)

        bpy.ops.wm.open_mainfile(filepath=str(path.with_suffix(".blend")))
        for part,key in (("FlapsL","flapHinge"),("SpoilersL","spoilerHinge")):
            # Confirm the fitted port seam against the actual saved, assembled geometry.
            rows = defaultdict(list)
            for obj in bpy.data.objects[part].children:
                if obj.type=="MESH":
                    for vert in obj.data.vertices:
                        x,y,z = obj.matrix_world @ vert.co
                        rows[round(-y,4)].append((x,z))
            centers = []
            for lateral,verts in sorted(rows.items()):
                front = min(x for x,z in verts)
                heights = [z for x,z in verts if abs(x-front)<.0001]
                centers.append((front,sum(heights)/len(heights),lateral))
            actual_hinge = fit_hinge(centers)
            assert len(centers)==5 and data[key][5]>0, (name,part)
            assert max(abs(a-b) for a,b in zip(actual_hinge,data[key]))<.0001, (name,part)
        for gear in (key for key in expected if "Gear" in key):
            children = bpy.data.objects[gear].children
            z = min((obj.matrix_world @ Vector(v)).z for obj in children if obj.type=="MESH"
                    for v in obj.bound_box)
            assert abs(z + data["ground"]) < .003, (name,gear,z)
        hold = [obj.matrix_world @ v.co for obj in bpy.data.objects["LowerHold"].children
                if obj.type == "MESH" for v in obj.data.vertices]
        assert hold and min(v.z for v in hold) > -PROFILES[name].depth/2, name
        assert max(v.z for v in hold) <= PROFILES[name].floor-.05, name
        for deck in range(data["deckCount"]):
            pose = data["upperInteriorCamera" if deck else "interiorCamera"]
            target = Vector((pose["x"],-pose["z"],pose["y"]))
            eye = target + Vector((cos(.045),0,sin(.045))) * pose["distance"]
            direction = (target-eye).normalized()
            prefix = "Upper" if deck else ""
            for group in ("Interior","CabinLiner"):
                obj = next(child for child in bpy.data.objects[prefix+group].children if child.type=="MESH")
                mesh = obj.data
                ray = BVHTree.FromPolygons([obj.matrix_world @ v.co for v in mesh.vertices],
                                           [tuple(poly.vertices) for poly in mesh.polygons])
                sight = ray.ray_cast(eye,direction)[3]
                assert sight is None or sight>pose["distance"], (name,prefix+group,"blocked sightline")
                if group=="CabinLiner":
                    assert sight is not None, (name,prefix,"missing end wall")
                    for test in ((0,0,1),(0,1,0),(0,-1,0)):
                        gap = ray.ray_cast(eye,Vector(test))[3]
                        assert gap is not None and gap>.09, (name,prefix,"lining",test,gap)
            decks += 1
        total += path.stat().st_size
    print(f"Validated {len(selected)} aircraft and {decks} aisle views. USDZ bytes: {total}.")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--type',choices=PROFILES.keys(),action="append")
    parser.add_argument('--output',type=Path,default=OUTPUT)
    parser.add_argument('--preview',action='store_true')
    parser.add_argument('--render-only',action='store_true',help="Render without changing exported models")
    parser.add_argument('--metadata-only',action='store_true',help="Refresh hinge data without re-exporting assets")
    parser.add_argument('--verify-only',action='store_true',help="Check exported assets and camera/geometry contracts")
    args=parser.parse_args()
    folder=args.output.resolve()
    if args.verify_only:
        verify_assets(folder,args.type or list(PROFILES))
        return
    if args.metadata_only:
        manifest = folder/"aircraft-manifest.json"
        entries = json.loads(manifest.read_text())
        changes = {}
        for row in entries:
            name = row["model"]
            path = folder/(name+".json")
            item = json.loads(path.read_text())
            updated = PROFILES[name].manifest(name)
            for key in ("flapHinge","spoilerHinge"):
                row[key] = item[key] = updated[key]
            if row != updated or any(item[k]!=v for k,v in updated.items()):
                raise ValueError(f"Existing model differs from flight catalogue: {name}")
            changes[path] = item
        for path, item in changes.items():
            path.write_text(json.dumps(item,indent=2)+"\n")
        manifest.write_text(json.dumps(entries,indent=2)+"\n")
        print(f"Updated hinge lines for {len(entries)} models.")
        return
    folder.mkdir(exist_ok=True,parents=True)
    for name in (args.type or PROFILES):
        if not args.render_only:
            bpy.ops.wm.read_factory_settings(use_empty=True)
            plane=Aircraft(name)
            plane.build()
            export(plane,folder)
        if args.preview or args.render_only:
            preview(folder,name)
            if PROFILES[name].decks==2:
                preview(folder,name,("UpperCabin",))
    if args.render_only:
        return
    manifest=[profile.manifest(name) for name,profile in PROFILES.items() if (folder/(name+".usdz")).exists()]
    (folder/"aircraft-manifest.json").write_text(json.dumps(manifest,indent=2)+"\n")


if __name__=="__main__":
    main()
