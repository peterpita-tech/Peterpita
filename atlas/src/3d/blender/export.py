"""第一步：把每個節點、每種材質的網格合併，寫成 /tmp/robot_raw.bin 給 simplify.mjs"""
import json,os,sys;sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
import bpy;bpy.ops.wm.read_factory_settings(use_empty=True)
import numpy as np,look,importlib
mod=importlib.import_module(os.environ.get('MODEL','robot'))
from kit import *
mod.build();look.finish();dg=bpy.context.evaluated_depsgraph_get();G=[];buf=b''
for n in NODES:
    by={}
    for o in n.obs:by.setdefault(o['mat'],[]).append(o)
    for m,L_ in by.items():
        P=[];N=[]
        for o in L_:
            me=o.evaluated_get(dg).to_mesh();me.calc_loop_triangles();k=len(me.loop_triangles)
            li=np.empty(k*3,'i4');me.loop_triangles.foreach_get('loops',li);vi=np.empty(k*3,'i4');me.loop_triangles.foreach_get('vertices',vi)
            co=np.empty(len(me.vertices)*3,'f4');me.vertices.foreach_get('co',co);no=np.empty(len(me.loops)*3,'f4');me.corner_normals.foreach_get('vector',no)
            P.append(co.reshape(-1,3)[vi]);N.append(no.reshape(-1,3)[li])
        P=np.concatenate(P);N=np.concatenate(N);P=P[:,[0,2,1]]*[1,1,-1];N=N[:,[0,2,1]]*[1,1,-1]
        K=np.hstack([np.round(P*20000),np.round(N*60)]).astype('i4');_,a,inv=np.unique(K,axis=0,return_index=True,return_inverse=True)
        v=np.hstack([P[a],N[a]]).astype('f4');i=inv.reshape(-1).astype('u4');G.append(dict(node=n.i,mat=m,v=len(v),i=len(i),o=len(buf)));buf+=v.tobytes()+i.tobytes()
json.dump(dict(bones=getattr(mod,'BONES',None),sp=getattr(mod,'SP',None),nodes=[dict(bone=getattr(n,'bone',None),part=n.part,ex=n.ex,win=n.win,parent=n.parent.i if n.parent else -1) for n in NODES],g=G),open('/tmp/robot_raw.json','w'));open('/tmp/robot_raw.bin','wb').write(buf);print(len(G),sum(g['i'] for g in G)//3)
