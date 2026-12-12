#!/usr/bin/env python3
"""Assemble two editable, time-compressed shots from a Blender aircraft and two airport models.

Run blender-airport.py and blender-aircraft.py first. By default the 1.9 aircraft
directory contains the individual blend and JSON pairs; the airport directory holds
Projects/*.blend and Reports/*.json. Older flat inputs also work. For example:

python Build/blender-flight.py --aircraft a380-800 --departure PEK 01 --arrival LHR 09R --render

All collections are appended into a self-contained educational demonstration.
The timeline is compressed. Distances and timings are illustrative.
"""
import argparse
import json
from math import atan2, cos, pi, radians, sin
from pathlib import Path
import sys
import subprocess
import tempfile

import bpy
from mathutils import Vector as V


BASE = Path(__file__).resolve().parents[3] / 'outputs' / '民航图鉴-1.9-Blender'
FPS = 24
SECONDS = 18
CUT = 1 + SECONDS * FPS
UP = V((0, 0, 1))


def read(path):
    return json.loads(path.read_text())


def append_scene(folder, name, asset):
    with bpy.data.libraries.load(str(folder/(name+'.blend')),link=False) as (src,dst):
        if asset not in src.collections:
            raise ValueError(f'{name} has no {asset}')
        dst.collections = [asset]
    group = dst.collections[0]
    group.name = name+'_'+asset
    bpy.context.scene.collection.children.link(group)
    return group


def aircraft_name(folder, requested):
    path = folder/'aircraft-manifest.json'
    if path.is_file():
        for item in read(path):
            if requested.casefold() in (item['id'].casefold(), item['model'].casefold()):
                return item['model']
    if (folder/(requested+'.blend')).is_file():
        return requested
    raise ValueError(f'Unknown aircraft {requested!r} in {folder}')


def airfield(folder, code, strip_id, offset):
    info = read((folder/'Reports' if (folder/'Reports').is_dir() else folder)/(code+'.json'))
    strip_id = strip_id.upper()
    for strip in info['runways']:
        endpoints = strip['id'].upper().split('/')
        source = strip_id.split('/')[0]
        if source in endpoints and ('/' not in strip_id or set(strip_id.split('/')) == set(endpoints)):
            break
    else:
        strips = [r['id'] for r in info['runways']]
        raise ValueError(f'Runway {strip_id!r} missing at {code}. Available: {strips}')
    anchor = bpy.data.objects.new(code+'_Origin',None)
    bpy.context.scene.collection.objects.link(anchor)
    anchor.location = offset
    group = append_scene(folder/'Projects' if (folder/'Projects').is_dir() else folder,code,'AtlasAirport')
    for obj in group.all_objects:
        if obj.parent is None:
            obj.parent = anchor
        if obj.name.startswith(('Airport_Plinth','Aprons_Taxiways','Taxiway_Guidance')):
            # Flatten the exploded map layers for runway-level photography.
            obj.scale.z *= .25
            obj.location.z *= .25
    d = V(strip['direction']).normalized()
    if source != endpoints[0]:
        d.negate()
    mid = V(strip['center'])
    mid.z = strip.get('surface_z',mid.z)
    return mid-d*(strip['length']/2)+offset,d,info['credits']


def flight_rig(dimensions, root):
    """Detach centre bogies from wing pivots in this animation only, keeping initial transforms."""
    bpy.context.view_layer.update()
    gears = ['NoseGear','MainGearL','MainGearR']
    fans = ['RotorL','RotorR']
    if dimensions.get('engineCount',2) == 4:
        fans += ['RotorOuterL','RotorOuterR']
    if dimensions.get('bodyAxles',0) and dimensions.get('deckCount') == 1:
        gears.append('CenterGear')
    elif dimensions.get('bodyAxles',0):
        for side in 'LR':
            name = 'BodyGear'+side
            obj = bpy.data.objects[name]
            before = obj.matrix_world.copy()
            obj.parent = root
            obj.matrix_world = before
            gears.append(name)
    bpy.context.view_layer.update()
    # Resolve contact from actual wheel vertices. The aft pair touches first at flare.
    contact = set()
    for name in gears:
        vertices = [obj.matrix_world @ v.co for obj in bpy.data.objects[name].children_recursive
                    if obj.type == 'MESH' for v in obj.data.vertices]
        low = min(v.z for v in vertices)
        if abs(low+dimensions['ground']) > .003:
            raise ValueError(f'{name} is not aligned to aircraft datum: {low}')
        contact.update((round(v.x,5),round(v.z,5)) for v in vertices if v.z < low+.10)
    return gears, fans, contact


def control_surfaces():
    """Deflect the successive stations along the actual swept, kinked hinge line."""
    surfaces = []
    for side in 'LR':
        for stem,degrees in [('Flaps',31),('Spoilers',-39)]:
            parent = bpy.data.objects[stem+side]
            for obj in parent.children:
                if obj.type != 'MESH':
                    continue
                obj.shape_key_add(name='Clean')
                shape = obj.shape_key_add(name='Deploy')
                front = {}
                for point in shape.data:
                    x,y,z = point.co
                    front[y] = min(front.get(y,x),x)
                angle = radians(degrees)
                for point in shape.data:
                    x,y,z = point.co
                    chord = x-front[y]
                    # Keep both skins of the leading seam stitched to the wing.
                    point.co.x += chord*(cos(angle)-1)
                    point.co.z -= chord*sin(angle)
                surfaces.append((shape,stem,angle))
    return surfaces


def animate_rig(gears, fans, surfaces, arrival, t, gear, flaps, spoilers, frame):
    for name in gears:
        # Independent stow timing for nose, wing- and fuselage-mounted sets.
        deployed = gear
        if not arrival:
            if name == 'NoseGear':
                deployed = 1-smooth(t,13.03,15.10)
            elif name.startswith('Body') or name == 'CenterGear':
                deployed = 1-smooth(t,13.48,15.75)
        swing = radians(77)*(1-deployed)
        if name == 'NoseGear':
            rotation = (0,swing,0)
        elif name.startswith('Body') or name == 'CenterGear':
            rotation = (0,-swing,0)
        else:
            rotation = (swing*(1 if name.endswith('L') else -1),0,0)
        obj = bpy.data.objects[name]
        key(obj,'rotation_euler',rotation,frame)
        key(obj,'scale',(max(.001,deployed**.30),)*3,frame)
    for shape,stem,angle in surfaces:
        key(shape,'value',(flaps if stem=='Flaps' else -spoilers)/angle,frame)
    for i,name in enumerate(fans):
        # Display-rate fan animation, eased on spool-up and after landing.
        spin = .71*t+.035*min(4,t)**2+.28*max(0,t-4)
        if arrival:
            spin = .68*t+.18*max(0,t-7)-.32*max(0,t-11)
        key(bpy.data.objects[name],'rotation_euler',(spin*FPS*(1+i*.009),0,0),frame)


def daylight(scene):
    scene.world = bpy.data.worlds.new('Soft haze')
    if not scene.world.node_tree:
        scene.world.use_nodes = True
    tree = scene.world.node_tree
    coords = tree.nodes.new('ShaderNodeTexCoord')
    separate = tree.nodes.new('ShaderNodeSeparateXYZ')
    grad = tree.nodes.new('ShaderNodeValToRGB')
    grad.color_ramp.elements[0].color = (.64,.82,1.05,1)
    grad.color_ramp.elements[1].color = (.105,.34,.78,1)
    grad.color_ramp.elements[1].position = .33
    tree.links.new(coords.outputs['Generated'],separate.inputs[0])
    elevation = tree.nodes.new('ShaderNodeMath')
    elevation.operation = 'MULTIPLY'
    elevation.inputs[1].default_value = -1
    tree.links.new(separate.outputs['Z'],elevation.inputs[0])
    tree.links.new(elevation.outputs[0],grad.inputs[0])
    tree.links.new(grad.outputs[0],tree.nodes['Background'].inputs[0])
    tree.nodes['Background'].inputs[1].default_value = 1.0
    sun = bpy.data.lights.new('Daylight',type='SUN')
    sun.energy = 4.2
    sun.angle = radians(4)
    sun.color = (1,.92,.84)
    light = bpy.data.objects.new('Daylight',sun)
    scene.collection.objects.link(light)
    light.rotation_euler = (radians(36),radians(21),radians(36))
    # Both sets use the same ground, safely below the pavement and local grass.
    bpy.ops.mesh.primitive_plane_add(size=120000,location=(0,0,-.19))
    plane = bpy.context.object
    plane.name = 'Background grass'
    mat = bpy.data.materials.new('Background grass')
    if not mat.node_tree:
        mat.use_nodes = True
    mat.node_tree.nodes['Principled BSDF'].inputs[0].default_value = (.23,.31,.18,1)
    plane.data.materials.append(mat)


def smooth(t,start,end):
    x = min(1,max(0,(t-start)/(end-start)))
    return x*x*(3-2*x)


def key(obj,field,value,frame):
    setattr(obj,field,value)
    obj.keyframe_insert(data_path=field,frame=frame)


def pose(arrival,t):
    """Length, height, pitch, roll, gear extension, flap and spoiler deflection."""
    if not arrival:
        # Accelerate over the first 1,400 m, then pitch around the main bogie.
        turn = smooth(t,9.85,12.7)
        airborne = max(0,t-11.55)
        travel = 72+9.3*min(12,t)**2 + max(0,t-12)*223.2
        height = 26.5*airborne*airborne/(airborne+1.75)
        pitch = 10.7*turn-2.7*smooth(t,13,18)
        roll = 1.8*sin(airborne*.7)*smooth(airborne,0,3)
        gear = 1-smooth(t,13.2,15.5)
        flaps = 13-7*smooth(t,15,18)
        spoilers = 0
    else:
        # Approach, flare, main-wheel touch, nose-wheel lowering and braking.
        t0 = t-7
        travel = 345+183*t0 - 7.4*max(t0,0)**2
        h = max(0,-t0)
        height = 9.8*h*h/(h+.62)
        pitch = (2.3+2.8*smooth(t,5.4,7))*(1-smooth(t,7.12,8.9))
        roll = 1.25*sin(t*1.9)*(1-smooth(t,4.5,6.7))
        gear = 1.
        flaps = 31.-19*smooth(t,15,18)
        spoilers = 39*smooth(t,7.12,7.55)*(1-smooth(t,14.65,16.5))
    return travel,height,radians(pitch),radians(roll),gear,radians(flaps),radians(spoilers)


def movie(scene, target, fps):
    """Use the exact animated scene and camera. Keep the saved Cycles materials untouched."""
    scene.render.engine = 'BLENDER_WORKBENCH'
    scene.render.resolution_x,scene.render.resolution_y = 1280,720
    scene.render.image_settings.file_format = 'JPEG'
    scene.render.image_settings.quality = 97
    scene.display.shading.color_type = 'MATERIAL'
    scene.display.shading.light = 'STUDIO'
    scene.display.shading.show_specular_highlight = True
    scene.display.shading.show_shadows = True
    scene.display.shading.shadow_intensity = .085
    scene.display.shading.show_cavity = False
    scene.display.shading.background_type = 'WORLD'
    scene.display.render_aa = '8'
    scene.view_settings.view_transform = 'Standard'
    scene.view_settings.look = 'None'
    scene.view_settings.exposure = .82
    scene.world.color = (.25,.42,.60)
    scene.display.light_direction = (.2,-.55,-.81)
    bpy.data.materials['Background grass'].diffuse_color = (.23,.31,.18,1)
    with tempfile.TemporaryDirectory(prefix='atlas-flight-') as frames:
        scene.frame_step = FPS//fps
        scene.render.filepath = frames+'/'
        bpy.ops.render.render(animation=True)
        subprocess.run(['ffmpeg','-loglevel','error','-y','-framerate',str(fps),'-pattern_type','glob',
                        '-i',frames+'/*.jpg','-an','-c:v','libx264','-crf','17','-threads','2',
                        '-pix_fmt','yuv420p','-movflags','+faststart',
                        '-metadata',f"title={scene['aircraft']} · {scene['flight']}",
                        '-metadata',f"comment={scene['credits']}",str(target)],check=True)


def shoot(folder, aircraft_dir, airport_dir, aircraft, models, render, video, fps):
    folder.mkdir(parents=True,exist_ok=True)
    aircraft = aircraft_name(aircraft_dir,aircraft)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.save_version = 0
    scene = bpy.context.scene
    scene.unit_settings.system = 'METRIC'
    scene.unit_settings.scale_length = 1.
    scene.render.fps = FPS
    scene.frame_start = 1
    scene.frame_end = CUT*2-2
    scene.render.engine = 'CYCLES'
    scene.render.threads_mode = 'FIXED'
    scene.render.threads = 2
    scene.cycles.samples = 4
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 3
    scene.render.resolution_x, scene.render.resolution_y = 1360,800
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    scene.view_settings.view_transform = 'AgX'
    scene.view_settings.look = 'AgX - Medium High Contrast'
    shots = [airfield(airport_dir,code,strip,V((i*18000,0,0))) for i,(code,strip) in enumerate(models)]
    scene['credits'] = ' | '.join(dict.fromkeys(s[2] for s in shots))
    scene['description'] = 'Time-compressed demonstration with a hard cut from takeoff to approach.'
    scene['cut_frame'] = CUT
    append_scene(aircraft_dir,aircraft,'AtlasAircraft')
    dimensions = read(aircraft_dir/(aircraft+'.json'))
    root = bpy.data.objects['AtlasAircraft']
    ground = dimensions['ground']
    gears, fans, contact = flight_rig(dimensions,root)
    surfaces = control_surfaces()
    scale = max(dimensions['length']/38.90, dimensions['span']/38.00)
    scene['aircraft'] = aircraft
    scene['flight'] = ' → '.join(f"{code} {strip.split('/')[0]}" for code,strip in models)
    scene['rotors'] = ', '.join(fans)
    scene['gear_groups'] = ', '.join(gears)
    print(scene['flight'],scene['aircraft'],scene['rotors'],scene['gear_groups'],flush=True)
    daylight(scene)
    lens = bpy.data.cameras.new('Tracking')
    lens.clip_start = .20
    lens.clip_end = 11500
    camera = bpy.data.objects.new('Tracking',lens)
    scene.collection.objects.link(camera)
    scene.camera = camera
    camera.rotation_mode = 'QUATERNION'
    phases = [(1,'起飞滑跑'),(238,'抬头'),(279,'离地'),(314,'收起落架'),(CUT,'最后进近'),
              (CUT+130,'拉平'),(CUT+168,'主轮接地'),(CUT+181,'扰流板展开'),(CUT+214,'前轮接地')]
    for frame,title in phases:
        scene.timeline_markers.new(title,frame=frame)
    previous = None
    for frame in range(1,scene.frame_end+1):
        arrival = frame >= CUT
        t = (frame-(CUT if arrival else 1))/FPS
        start,d,_ = shots[int(arrival)]
        n = V((-d.y,d.x,0))
        travel,h,pitch,roll,gear,flaps,spoilers = pose(arrival,t)
        z = h+max(x*sin(pitch)-v*cos(pitch) for x,v in contact)
        center = start + d*travel + UP*z
        key(root,'location',center,frame)
        key(root,'rotation_euler',(roll,pitch,atan2(-d.y,-d.x)),frame)
        animate_rig(gears,fans,surfaces,arrival,t,gear,flaps,spoilers,frame)
        # Start in front of the wing. Follow the runway towards the airport backdrop.
        if arrival:
            sweep = smooth(t,2.10,11.20)
            azimuth = radians(94-128*sweep)
            radius = 70-7*sweep
            height = 16-11*sweep
        else:
            sweep = smooth(t,0,17)
            azimuth = radians(-51+91*sweep)
            radius = 63+6*sweep
            height = 4+2*sweep+9*smooth(t,13,17)
        position = center - n*(scale*radius*cos(azimuth))-d*(scale*radius*sin(azimuth))+UP*(scale*height)
        target = center+d*(scale*.55)+UP*(scale*1.35)
        quat = (target-position).to_track_quat('-Z','Y')
        if previous is not None and previous.dot(quat)<0:
            quat.negate()
        key(camera,'location',position,frame)
        key(camera,'rotation_quaternion',quat,frame)
        previous = quat.copy()
        lens.lens = 47
    # No overshoot across the one-frame editorial cut.
    for action in bpy.data.actions:
        for layer in action.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    for curve in bag.fcurves:
                        for keyframe in curve.keyframe_points:
                            keyframe.interpolation = 'LINEAR'
    scene.frame_set(286)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type=='VIEW_3D':
                view = area.spaces.active
                view.region_3d.view_perspective = 'CAMERA'
                view.clip_end = 11500
                view.clip_start = .2
                view.overlay.show_overlays = False
                view.shading.color_type = 'MATERIAL'
    name = '-'.join([aircraft,models[0][0],models[1][0]])
    scene.name=name
    if any(obj.library for obj in scene.objects):
        raise ValueError('Unexpected linked objects')
    bpy.ops.wm.save_as_mainfile(filepath=str(folder/(name+'.blend')),compress=True)
    for f in [1,240,278,286,361,400,CUT,CUT+168,CUT+183,CUT+215,scene.frame_end]:
        scene.frame_set(f)
        d = shots[int(f>=CUT)][1]
        p = root.location-shots[int(f>=CUT)][0]
        assert abs(p.dot(V((-d.y,d.x,0)))) < .02 and p.z >= ground-.001
        if f <= 278 or f >= CUT+168:
            lowest = min((obj.matrix_world @ v.co).z for gear in gears
                         for obj in bpy.data.objects[gear].children_recursive
                         if obj.type=='MESH' for v in obj.data.vertices)
            assert abs(lowest-shots[int(f>=CUT)][0].z) < .002, (f,lowest)
        print('checked',f,round(p.dot(d),2),round(p.z,2),flush=True)
    if render:
        for label,frame in [('Takeoff',286),('Approach',CUT+72),('Landing',CUT+183),
                            ('Climb',354),('Roll',82)]:
            scene.frame_set(frame)
            scene.render.filepath = str(folder/f'{name}-{label}.png')
            bpy.ops.render.render(write_still=True)
    if video:
        movie(scene,folder/(name+'.mp4'),fps)


if __name__=='__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--output',type=Path,default=BASE/'起降')
    cli.add_argument('--aircraft-root',type=Path,default=BASE/'客机')
    cli.add_argument('--airport-root',type=Path,default=BASE/'机场')
    cli.add_argument('--aircraft',default='C919')
    cli.add_argument('--departure',nargs=2,default=('SHA','18L/36R'),metavar=('AIRPORT','RUNWAY'))
    cli.add_argument('--arrival',nargs=2,default=('PKX','17L/35R'),metavar=('AIRPORT','RUNWAY'))
    cli.add_argument('--render',action='store_true')
    cli.add_argument('--movie',action='store_true',help='Render a Workbench preview with ffmpeg')
    cli.add_argument('--movie-fps',type=int,choices=(8,12,24),default=24)
    args = cli.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else None)
    routes = [(code.upper(),rw.upper()) for code,rw in (args.departure,args.arrival)]
    shoot(args.output.resolve(),args.aircraft_root.resolve(),args.airport_root.resolve(),
          args.aircraft,routes,args.render,args.movie,args.movie_fps)
