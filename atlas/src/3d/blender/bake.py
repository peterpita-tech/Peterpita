"""第三步：用 Cycles 烘焙兩組環境遮蔽（組合時、拆開時），寫成 /tmp/robot_ao.bin"""
import json,time;import bpy,numpy as np
bpy.ops.wm.read_factory_settings(use_empty=True);J=json.load(open('/tmp/robot_low.json'));B=open('/tmp/robot_low.bin','rb').read();s=bpy.context.scene;s.render.engine='CYCLES';s.cycles.samples=48;w=bpy.data.worlds.new('w');s.world=w;w.light_settings.distance=.9
obs=[];t0=time.time()
for g in J['g']:
    v=np.frombuffer(B,'f4',g['v']*6,g['o']).reshape(-1,6);i=np.frombuffer(B,'u4',g['i'],g['o']+g['v']*24).reshape(-1,3);g['V'],g['I']=v,i
    me=bpy.data.meshes.new('m');me.from_pydata((v[:,[0,2,1]]*[1,-1,1]).tolist(),[],i.tolist());me.shade_smooth();me.normals_split_custom_set_from_vertices((v[:,[3,5,4]]*[1,-1,1]).tolist());a=me.color_attributes.new('ao','FLOAT_COLOR','POINT');me.color_attributes.active_color=a
    o=bpy.data.objects.new('o',me);s.collection.objects.link(o);m=bpy.data.materials.new('m');me.materials.append(m);o['n']=g['node'];o['k']=g['mat'];obs.append(o)
    if g['mat']=='tint':o.visible_diffuse=o.visible_shadow=False
s.render.bake.target='VERTEX_COLORS'
def bake():
    for o in obs:o.select_set(True)
    bpy.context.view_layer.objects.active=obs[0];bpy.ops.object.bake(type='AO');R=[]
    for o in obs:c=np.empty(len(o.data.vertices)*4,'f4');o.data.color_attributes['ao'].data.foreach_get('color',c);R.append(np.clip(c.reshape(-1,4)[:,0],0,1))
    return R
A=bake();print('組合',time.time()-t0,flush=True)
for o in obs:o.location=((o['n']%9)*40,(o['n']//9)*40,0)
C=bake();print('拆開',time.time()-t0,flush=True)
open('/tmp/robot_ao.bin','wb').write(b''.join(np.stack([x,y],1).astype('f4').tobytes() for x,y in zip(A,C)))
