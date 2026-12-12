#!/usr/bin/env python3
"""Assemble two editable, time-compressed shots from a Blender aircraft and two airport models.

Run blender-airport.py and blender-aircraft.py first. All linked collections are appended
into a self-contained file. This is an educational animation, not a performance model.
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


OUT = Path(__file__).resolve().parents[3] / 'outputs' / '民航图鉴-1.7-Blender'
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


def airfield(folder, code, strip_id, offset):
    info = read(folder/(code+'.json'))
    strip = next(r for r in info['runways'] if r['id']==strip_id)
    anchor = bpy.data.objects.new(code+'_Origin',None)
    bpy.context.scene.collection.objects.link(anchor)
    anchor.location = offset
    group = append_scene(folder,code,'AtlasAirport')
    for obj in group.all_objects:
        if obj.parent is None:
            obj.parent = anchor
    d = V(strip['direction'])
    return V(strip['center'])-d*(strip['length']/2)+offset,d,info['credits']


def daylight(scene):
    scene.world = bpy.data.worlds.new('Soft haze')
    scene.world.use_nodes = True
    tree = scene.world.node_tree
    coords = tree.nodes.new('ShaderNodeTexCoord')
    separate = tree.nodes.new('ShaderNodeSeparateXYZ')
    grad = tree.nodes.new('ShaderNodeValToRGB')
    grad.color_ramp.elements[0].color = (.91,.95,1,1)
    grad.color_ramp.elements[1].color = (.16,.38,.66,1)
    grad.color_ramp.elements[1].position = .67
    tree.links.new(coords.outputs['Generated'],separate.inputs[0])
    tree.links.new(separate.outputs['Z'],grad.inputs[0])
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
    bpy.ops.mesh.primitive_plane_add(size=120000,location=(0,0,-.70))
    plane = bpy.context.object
    plane.name = 'Background grass'
    mat = bpy.data.materials.new('Background grass')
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


def movie(scene, target):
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
    scene.view_settings.exposure = .38
    scene.world.color = (.39,.61,.80)
    scene.display.light_direction = (.2,-.55,-.81)
    bpy.data.materials['Background grass'].diffuse_color = (.23,.31,.18,1)
    with tempfile.TemporaryDirectory(prefix='atlas-flight-') as frames:
        scene.render.filepath = frames+'/'
        bpy.ops.render.render(animation=True)
        subprocess.run(['ffmpeg','-loglevel','error','-y','-framerate',str(FPS),'-start_number','1',
                        '-i',frames+'/%04d.jpg','-an','-c:v','libx264','-crf','17','-threads','2',
                        '-pix_fmt','yuv420p','-movflags','+faststart',str(target)],check=True)


def shoot(folder, aircraft, models, render, video):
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
    shots = [airfield(folder,code,strip,V((i*18000,0,0))) for i,(code,strip) in enumerate(models)]
    scene['credits'] = ' | '.join(dict.fromkeys(s[2] for s in shots))
    scene['description'] = 'Time-compressed demonstration with a hard cut from takeoff to approach.'
    scene['cut_frame'] = CUT
    append_scene(folder,aircraft,'AtlasAircraft')
    dimensions = read(folder/(aircraft+'.json'))
    root = bpy.data.objects['AtlasAircraft']
    ground = dimensions['ground']
    main_x = dimensions['mainGearX']
    daylight(scene)
    lens = bpy.data.cameras.new('Tracking')
    lens.clip_start = .20
    lens.clip_end = 11500
    camera = bpy.data.objects.new('Tracking',lens)
    scene.collection.objects.link(camera)
    scene.camera = camera
    camera.rotation_mode = 'QUATERNION'
    phases = [(1,'Roll'),(238,'Rotate'),(278,'Liftoff'),(319,'Gear up'),(CUT,'Final approach'),
              (CUT+130,'Flare'),(CUT+168,'Main wheels'),(CUT+184,'Spoilers'),(CUT+214,'Rollout')]
    for frame,title in phases:
        scene.timeline_markers.new(title,frame=frame)
    previous = None
    for frame in range(1,scene.frame_end+1):
        arrival = frame >= CUT
        t = (frame-(CUT if arrival else 1))/FPS
        start,d,_ = shots[int(arrival)]
        n = V((-d.y,d.x,0))
        travel,h,pitch,roll,gear,flaps,spoilers = pose(arrival,t)
        z = h+ground*cos(pitch)+main_x*sin(pitch)
        center = start + d*travel + UP*z
        key(root,'location',center,frame)
        key(root,'rotation_euler',(roll,pitch,atan2(-d.y,-d.x)),frame)
        # The gear groups are rigid illustrations. Rotate towards the bays before stowing.
        for name in ('MainGearL','MainGearR','NoseGear'):
            obj = bpy.data.objects[name]
            swing = radians(72)*(1-gear)
            rotation = (0,swing,0) if name=='NoseGear' else (swing*(1 if name.endswith('L') else -1),0,0)
            key(obj,'rotation_euler',rotation,frame)
            key(obj,'scale',(max(.001,gear**.33),)*3,frame)
        for side in 'LR':
            key(bpy.data.objects['Flaps'+side],'rotation_euler',(0,flaps,0),frame)
            key(bpy.data.objects['Spoilers'+side],'rotation_euler',(0,-spoilers,0),frame)
            key(bpy.data.objects['Rotor'+side],'rotation_euler',(frame*.88,0,0),frame)
        # A three-quarter side view moves to a slightly elevated chase view as the jet climbs.
        if arrival:
            sweep = smooth(t,0,12)
            azimuth = radians(58-68*sweep)
            radius = 89-19*sweep
            height = 21-14*sweep
        else:
            sweep = smooth(t,0,17)
            azimuth = radians(-35+85*sweep)
            radius = 78+10*sweep
            height = 6+5*sweep+14*smooth(t,13,17)
        position = center + n*(radius*cos(azimuth)*(-1 if arrival else 1))-d*(radius*sin(azimuth))+UP*height
        target = center+d*1.8+UP*.9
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
    scene.frame_set(281)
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
    bpy.ops.wm.save_as_mainfile(filepath=str(folder/(name+'.blend')),compress=True)
    for f in [1,240,281,361,CUT,CUT+168,CUT+183,scene.frame_end]:
        scene.frame_set(f)
        d = shots[int(f>=CUT)][1]
        p = root.location-shots[int(f>=CUT)][0]
        assert abs(p.dot(V((-d.y,d.x,0)))) < .02 and root.location.z >= ground-.001
        print('checked',f,round(p.dot(d),2),round(p.z,2),flush=True)
    if render:
        for label,frame in [('Takeoff',281),('Landing',CUT+183)]:
            scene.frame_set(frame)
            scene.render.filepath = str(folder/f'{name}-{label}.png')
            bpy.ops.render.render(write_still=True)
    if video:
        movie(scene,folder/(name+'.mp4'))


if __name__=='__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--output',type=Path,default=OUT)
    cli.add_argument('--aircraft',default='C919')
    cli.add_argument('--departure',nargs=2,default=('SHA','18L/36R'),metavar=('AIRPORT','RUNWAY'))
    cli.add_argument('--arrival',nargs=2,default=('PKX','17L/35R'),metavar=('AIRPORT','RUNWAY'))
    cli.add_argument('--render',action='store_true')
    cli.add_argument('--movie',action='store_true',help='Render a 24 fps Workbench preview with ffmpeg')
    args = cli.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else None)
    shoot(args.output.resolve(),args.aircraft,[args.departure,args.arrival],args.render,args.movie)
