"""第五步：量化、壓縮，輸出 atlas/robot3d.js"""
import json,os,gzip,base64,numpy as np
J=json.load(open("/tmp/robot_low.json"));B=open("/tmp/robot_low.bin","rb").read();X=np.fromfile("/tmp/robot_ao.bin","f4").reshape(-1,2);xo=0
zz=lambda d:((d.astype('i4')<<1)^(d.astype('i4')>>31)).astype('u4')
def split(a,k):return b''.join(((a>>(8*b))&255).astype('u1').tobytes() for b in range(k))
H=[];buf=b''
for g in J['g']:
    v=np.frombuffer(B,'f4',g['v']*6,g['o']).reshape(-1,6);i=np.frombuffer(B,'u4',g['i'],g['o']+g['v']*24).reshape(-1,3);a,c=X[xo:xo+g['v']].T;xo+=g['v'];lo=v[:,:3].min(0);sc=max(float((v[:,:3].max(0)-lo).max()),1e-4);q=np.round((v[:,:3]-lo)/sc*16383).astype('i4');d=np.diff(q,axis=0,prepend=0)
    n=np.round(v[:,3:]*127).astype('i4')
    buf+=split(zz(d.T.reshape(-1)),2)+n.T.astype('i1').tobytes()+np.round(np.concatenate([a,c])*255).astype('u1').tobytes()
    f=i.reshape(-1).astype('i4');buf+=split(zz(np.diff(f,prepend=0)),3);H.append([g['node'],g['mat'],g['v'],g['i'],*[round(float(x),5) for x in lo],round(sc,6)])
head=json.dumps(dict(**(dict(b=J['bones'],sp=J['sp']) if J.get('bones') else {}),n=[[x['part'],x['ex'],x['win'],x['parent']]+([x['bone']] if x.get('bone') else []) for x in J['nodes']],g=H),separators=(',',':')).encode();raw=len(head).to_bytes(4,'little')+head+buf;z=gzip.compress(raw,9,mtime=0)
N_=os.environ.get('MODEL','robot');out=os.path.join(os.path.dirname(os.path.abspath(__file__)),f'../../../{N_}3d.js');open(out,'w').write(f"(window.EA3D_BIN=window.EA3D_BIN||{{}}).{N_}='"+base64.b64encode(z).decode()+"';\n");print(len(raw)//1024,'KB →',len(z)//1024,'KB')
