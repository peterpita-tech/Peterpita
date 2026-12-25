"""Cycles 預覽：python look.py 輸出.png 寬 高 取樣 視角(yaw,pitch) 目標(x,y,z) 高度範圍 [only=robot|arm]"""
import sys;sys.path.insert(0,__file__.rsplit('/',1)[0] if '/' in __file__ else '.')
import bpy,math,time
bpy.ops.wm.read_factory_settings(use_empty=True)
from kit import *
import robot
MATS=dict(cer=('#d3d6da',0,.30,1),gra=('#26282c',.35,.42,.3),gun=('#4a5059',.85,.5,0),black=('#1b1d21',.5,.45,0),ink=('#141518',.1,.45,0),rubber=('#0f1012',0,.75,0),alu=('#c3c9d1',1,.4,0),chrome=('#e4e7eb',1,.12,0),steel=('#8a9098',.95,.35,0),nickel=('#b9bfc7',1,.24,0),copper=('#d97f4a',1,.28,0),gold=('#e2b765',1,.3,0),red=('#f0441c',.05,.35,.6),wire=('#f0622a',0,.5,0),white=('#dfe3e8',0,.5,0),grey=('#6d747e',.2,.6,0),pcb=('#1b2227',.2,.5,0),pcbg=('#17332c',.2,.5,0),die=('#59616e',.6,.2,.6),lens=('#131a2e',.3,.03,1),tint=('#0c0f13',.2,.05,1),ledg=('#8dffcf',0,.4,0))
def lin(h):
    c=[int(h[i:i+2],16)/255 for i in(1,3,5)];return[x/12.92 if x<=.04045 else((x+.055)/1.055)**2.4 for x in c]+[1]
def material(k):
    m=bpy.data.materials.get(k)
    if m:return m
    c,me,ro,cc=MATS[k];m=bpy.data.materials.new(k);m.use_nodes=True;b=m.node_tree.nodes['Principled BSDF'];b.inputs['Base Color'].default_value=lin(c);b.inputs['Metallic'].default_value=me;b.inputs['Roughness'].default_value=ro;b.inputs['Coat Weight'].default_value=cc;b.inputs['Coat Roughness'].default_value=.1
    if k=='tint':b.inputs['Alpha'].default_value=.72
    if k=='ledg':b.inputs['Emission Color'].default_value=lin('#4dffb0');b.inputs['Emission Strength'].default_value=3
    return m
def finish():
    n=0
    for nd in NODES:
        for o in nd.obs:
            o.data.materials.clear();o.data.materials.append(material(o['mat']));me=o.data
            me.shade_smooth()
            if o['sm']<180:
                q=o.modifiers.new('sm','NODES') if False else None
                me.set_sharp_from_angle(angle=math.radians(o['sm']))
if __name__=='__main__':
    a=sys.argv[1:];t0=time.time();robot.build();finish();print('建模',round(time.time()-t0,1),'秒 物件',sum(len(n.obs) for n in NODES),flush=True)
    out,w,h,sp=a[0],int(a[1]),int(a[2]),int(a[3]);yaw,pit=map(float,a[4].split(','));T=Vector(tuple(map(float,a[5].split(','))));hh=float(a[6]);only=a[7] if len(a)>7 else ''
    for n in NODES:
        hide=(only=='robot' and n.part=='arm') or(only=='arm' and n.part!='arm')
        for o in n.obs:o.hide_render=hide
    s=bpy.context.scene;s.render.engine='CYCLES';s.cycles.samples=sp;s.cycles.use_denoising=True;s.cycles.use_adaptive_sampling=True;s.cycles.adaptive_threshold=.03;s.render.resolution_x,s.render.resolution_y=w,h;s.render.threads_mode='AUTO';s.cycles.max_bounces=5;s.view_settings.view_transform='AgX';s.view_settings.look='AgX - Medium High Contrast';s.view_settings.exposure=.2
    cam=bpy.data.cameras.new('c');co=bpy.data.objects.new('c',cam);s.collection.objects.link(co);s.camera=co;cam.sensor_fit='VERTICAL';cam.angle=math.radians(16);D=hh/2/math.tan(math.radians(8))
    f=Vector((math.sin(yaw)*math.cos(pit),math.sin(pit),math.cos(yaw)*math.cos(pit)));co.location=C@(T+f*D);co.rotation_euler=((C@(T))-co.location).to_track_quat('-Z','Y').to_euler();cam.clip_end=500
    def area(p,sx,sy,e,c=(1,1,1)):
        l=bpy.data.lights.new('l','AREA');l.shape='RECTANGLE';l.size,l.size_y=sx,sy;l.energy=e;l.color=c;o=bpy.data.objects.new('l',l);s.collection.objects.link(o);o.location=C@Vector(p);o.rotation_euler=((C@Vector((0,0,0)))-o.location).to_track_quat('-Z','Y').to_euler()
    area((-6,7,8),3,6,860,(1,.98,.95));area((8,4,4),2,8,420,(.92,.96,1));area((3,6,-8),6,4,900);area((-8,1,-3),2,8,420,(.9,.95,1))
    wd=bpy.data.worlds.new('w');s.world=wd;wd.use_nodes=True;wd.node_tree.nodes['Background'].inputs[0].default_value=(.62,.65,.69,1);wd.node_tree.nodes['Background'].inputs[1].default_value=.7
    me=bpy.data.meshes.new('g');cyc=[(14,-3.3),(-5,-3.3)]+[(-5-5*math.sin(t*PI/24),-3.3+5-5*math.cos(t*PI/24)) for t in range(1,13)]+[(-10,60)];rr=Matrix.Rotation(yaw,4,'Y');V=[C@(rr@Vector((sx*30,y,z))) for z,y in cyc for sx in(-1,1)];me.from_pydata(V,[],[(2*i,2*i+1,2*i+3,2*i+2) for i in range(len(cyc)-1)]);me.shade_smooth();g=bpy.data.objects.new('g',me);s.collection.objects.link(g);gm=bpy.data.materials.new('g');gm.use_nodes=True;gm.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value=lin('#b9bfc6');gm.node_tree.nodes['Principled BSDF'].inputs['Roughness'].default_value=.5;me.materials.append(gm)
    s.render.filepath=out;bpy.ops.render.render(write_still=True);print('算圖',round(time.time()-t0,1),'秒',flush=True)
