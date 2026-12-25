"""Blender 建模工具。座標沿用網站的 three.js：x 右、y 上、z 前；進 Blender 時換成 (x,-z,y)。"""
import bpy,bmesh,math,numpy as np
from mathutils import Matrix,Vector,Euler
PI=math.pi
C=Matrix(((1,0,0,0),(0,0,-1,0),(0,1,0,0),(0,0,0,1)))      # three → Blender
CI=C.inverted()
NODES=[];STACK=[Matrix()]
def L(a,b,t):return a+(b-a)*t
def ease(t):t=max(0,min(1,t));return t*t*(3-2*t)
class Node:
    def __init__(s,part,ex=(0,0,0),win=(0,1),parent=None):s.part,s.ex,s.win,s.parent,s.obs,s.i=part,list(ex),list(win),parent,[],len(NODES);NODES.append(s)
    def sub(s,ex,win=(0,1)):return Node(s.part,ex,win,s)
class at:
    """with at(x,y,z,rx,ry,rz): 內部座標"""
    def __init__(s,x=0,y=0,z=0,rx=0,ry=0,rz=0,sc=None):
        s.m=Matrix.Translation((x,y,z))@Euler((rx,ry,rz),'XYZ').to_matrix().to_4x4()
        if sc:s.m=s.m@Matrix.Diagonal((*sc,1))
    def __enter__(s):STACK.append(STACK[-1]@s.m)
    def __exit__(s,*a):STACK.pop()
def put(node,mat,verts,faces,mods=(),smooth=35,m=None):
    """mods：依序加上的 Blender 修改器 [(類型,{屬性})]"""
    M=STACK[-1]@m if m is not None else STACK[-1].copy()
    me=bpy.data.meshes.new('m');me.from_pydata([C@(M@Vector(v)) for v in verts],[],faces)
    if M.to_3x3().determinant()<0:me.flip_normals()
    me.update();o=bpy.data.objects.new(f'{node.part}_{node.i}_{mat}',me);bpy.context.scene.collection.objects.link(o)
    o['node']=node.i;o['mat']=mat;o['sm']=smooth
    for k,(t,p) in enumerate(mods):
        q=o.modifiers.new(f'{t}{k}',t)
        for a,b in p.items():setattr(q,a,b)
    node.obs.append(o);return o
def bev(w,seg=2,ang=30):return('BEVEL',dict(width=w,segments=seg,limit_method='ANGLE',angle_limit=math.radians(ang),harden_normals=False,use_clamp_overlap=True))
# ---------- 基本件 ----------
def box(n,mat,x,y,z,w,h,d,r=.02,seg=2,rot=(0,0,0),taper=None):
    V=[];tx,tz=taper or(1,1)
    for sy in(-1,1):
        kx,kz=(tx,tz) if sy>0 else(1,1)
        for sx,sz in((-1,-1),(1,-1),(1,1),(-1,1)):V.append((sx*w/2*kx,sy*h/2,sz*d/2*kz))
    F=[(0,1,2,3),(7,6,5,4),(0,4,5,1),(1,5,6,2),(2,6,7,3),(3,7,4,0)]
    r=min(r,w*.49,h*.49,d*.49)
    with at(x,y,z,*rot):return put(n,mat,V,F,[bev(r,seg)] if r>0 else [])
AX={'y':(0,0,0),'x':(0,0,-PI/2),'z':(PI/2,0,0)}
def turn(n,mat,P,x=0,y=0,z=0,ax='y',k=40,b=.006,seg=2,rot=None,arc=None):
    """車削件：P 是 [半徑,高] 的剖面，由下到上；半徑 0 會收成一點"""
    V=[];F=[];R=[]
    for r,h in P:
        if r<1e-5:R.append([len(V)]*k);V.append((0,h,0))
        else:R.append(list(range(len(V),len(V)+k)));V+=[(r*math.cos(2*PI*i/k),h,-r*math.sin(2*PI*i/k)) for i in range(k)]
    for a,c in zip(R,R[1:]):
        for i in range(k):
            j=(i+1)%k;f=[a[i],a[j],c[j],c[i]];g=[f[0]]
            for q in f[1:]:
                if q not in g:g.append(q)
            if len(g)>2:F.append(g)
    if P[0][0]>1e-5 and P[-1][0]>1e-5 and P[0]!=P[-1]:F+=[R[0][::-1],R[-1]]
    if P[0]==P[-1]:
        d=dict(zip(R[-1],R[0]));F=[[d.get(q,q) for q in f] for f in F];V=V[:len(V)-k]
    with at(x,y,z,*(rot or AX[ax])):return put(n,mat,V,F,[bev(b,seg)] if b else [])
def cyl(n,mat,x,y,z,r,h,ax='y',k=32,b=.006,r2=None,rot=None,seg=2):return turn(n,mat,[(r,-h/2),(r2 if r2 else r,h/2)],x,y,z,ax,k,b,seg,rot)
def ring(n,mat,x,y,z,R,r,h,ax='y',k=48,b=.006,rot=None):return turn(n,mat,[(r,-h/2),(R,-h/2),(R,h/2),(r,h/2),(r,-h/2)],x,y,z,ax,k,b,2,rot)
def tube(n,mat,P,r,res=5,bres=3,cyc=False):
    """沿曲線的管線，用 Blender 的曲線倒角"""
    c=bpy.data.curves.new('c','CURVE');c.dimensions='3D';c.bevel_depth=r;c.bevel_resolution=bres;c.resolution_u=res;c.use_fill_caps=True
    s=c.splines.new('BEZIER');s.bezier_points.add(len(P)-1);s.use_cyclic_u=cyc
    for b,p in zip(s.bezier_points,P):b.co=C@(STACK[-1]@Vector(p));b.handle_left_type=b.handle_right_type='AUTO'
    o=bpy.data.objects.new('t',c);bpy.context.scene.collection.objects.link(o);dg=bpy.context.evaluated_depsgraph_get();me=bpy.data.meshes.new_from_object(o.evaluated_get(dg));bpy.data.objects.remove(o)
    o=bpy.data.objects.new(f'{n.part}_{n.i}_{mat}',me);bpy.context.scene.collection.objects.link(o);o['node']=n.i;o['mat']=mat;o['sm']=180;n.obs.append(o);return o
def bolt(n,x,y,z,r=.018,ax='z',s=1,mat='chrome',rot=None):
    """內六角螺絲"""
    k=6;P=[(r,0),(r,r*.8),(r*.82,r)]
    V=[];F=[];N=18
    for a,h in P:V+=[(a*math.cos(2*PI*i/N),h,-a*math.sin(2*PI*i/N)) for i in range(N)]
    q=len(V);V+=[(r*.5*math.cos(2*PI*i/N),r,-r*.5*math.sin(2*PI*i/N)) for i in range(N)];V+=[(r*.5*math.cos(2*PI*i/N),r*.45,-r*.5*math.sin(2*PI*i/N)) for i in range(N)]
    for a in range(4):
        for i in range(N):j=(i+1)%N;F.append((a*N+i,a*N+j,(a+1)*N+j,(a+1)*N+i))
    F.append(tuple(range(q+N,q+2*N)))
    R=rot or(AX[ax] if s>0 else{'x':(0,0,PI/2),'z':(-PI/2,0,0),'y':(PI,0,0)}[ax])
    with at(x,y,z,*R):return put(n,mat,V,F,smooth=30)
def bolts(n,x,y,z,R,k,r=.016,ax='x',s=1,ph=0,mat='chrome'):
    for i in range(k):
        a=ph+2*PI*i/k;c,d=math.cos(a)*R,math.sin(a)*R
        bolt(n,*{'x':(x,y+c,z+d),'y':(x+c,y,z+d),'z':(x+c,y+d,z)}[ax],r,ax,s,mat)
# ---------- 曲面外殼：控制網格＋厚度＋細分曲面 ----------
def shell(n,mat,f,nu,nv,t=.03,holes=(),lv=2,rim=.75,wrap=False,corner=True,inner=None,smooth=60):
    """f(u,v) 回傳外表面座標；holes 是要挖掉的格子 (i,j)。Solidify 給厚度，Subdivision Surface 磨圓"""
    V=[f(i/nu,j/nv) for i in range(nu+1) for j in range(nv+(0 if wrap else 1))];W=nv if wrap else nv+1;F=[]
    H=set(holes)
    for i in range(nu):
        for j in range(nv):
            if (i,j) in H:continue
            a=i*W+j;b=i*W+(j+1)%W;F.append((a,b,b+W,a+W))
    o=put(n,mat,V,F,[('SOLIDIFY',dict(thickness=t,offset=-1,use_even_offset=True,use_rim=True,edge_crease_rim=rim,edge_crease_outer=rim,edge_crease_inner=rim)),('SUBSURF',dict(levels=lv,render_levels=lv,boundary_smooth='ALL'))],smooth);return o
def cage(n,mat,S,lv=2,cap=True,k=16,crease=(),smooth=60,mods=()):
    """封閉的放樣體：S 是剖面清單 [(y,cx,cz,半寬,前深,後深,方正度)]，用 Subdivision Surface 磨圓；crease 是要保持俐落的剖面序號"""
    V=[];F=[]
    for y,cx,cz,a,bf,bb,e in S:
        for j in range(k):
            t=2*PI*j/k;c,s=math.cos(t),math.sin(t);V.append((cx+math.copysign(abs(s)**e,s)*a,y,cz+math.copysign(abs(c)**e,c)*(bf if c>0 else bb)))
    for i in range(len(S)-1):
        for j in range(k):q=(j+1)%k;F.append((i*k+j,i*k+q,(i+1)*k+q,(i+1)*k+j))
    if cap:F+=[tuple(range(k))[::-1],tuple((len(S)-1)*k+j for j in range(k))]
    o=put(n,mat,V,F,list(mods)+[('SUBSURF',dict(levels=lv,render_levels=lv))],smooth)
    if crease:
        me=o.data;at_=me.attributes.new('crease_edge','FLOAT','EDGE');E={i*k+j:i for i in range(len(S)) for j in range(k)}
        for e_ in me.edges:
            a,b=e_.vertices
            if E[a]==E[b] and E[a] in dict(crease):at_.data[e_.index].value=dict(crease)[E[a]]
    return o
def prof(P,u):
    """剖面數列平滑內插（Catmull-Rom）；P=[(u,值...)]"""
    i=0
    while i<len(P)-2 and u>P[i+1][0]:i+=1
    a,b=P[i],P[i+1];t=(u-a[0])/(b[0]-a[0]);o=[]
    for k in range(1,len(a)):
        p0=P[i-1][k] if i>0 else a[k];x0=P[i-1][0] if i>0 else a[0]-(b[0]-a[0]);p3=P[i+2][k] if i+2<len(P) else b[k];x3=P[i+2][0] if i+2<len(P) else b[0]+(b[0]-a[0]);h=b[0]-a[0]
        m0=(b[k]-p0)/(b[0]-x0)*h;m1=(p3-a[k])/(x3-a[0])*h;o.append((2*t**3-3*t*t+1)*a[k]+(t**3-2*t*t+t)*m0+(-2*t**3+3*t*t)*b[k]+(t**3-t*t)*m1)
    return o
def sec(cx,cz,a,bf,bb,e,th):
    c,s=math.cos(th),math.sin(th);return(cx+math.copysign(abs(s)**e,s)*a,cz+math.copysign(abs(c)**e,c)*(bf if c>0 else bb))
