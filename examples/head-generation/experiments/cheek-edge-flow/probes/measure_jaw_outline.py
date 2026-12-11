import numpy as np,sys,json,math
from collections import defaultdict, Counter
def rail(file,ref):
    pts,faces=json.load(open(file));x=np.array(pts)
    if ref:x=x[:,[1,2,0]]*[1,-1,1]
    h=np.ptp(x[:,2]);x=(x-[0,(x[:,1].min()+x[:,1].max())*.5,x[:,2].min()])/h*.23367
    if ref:
        _,idx,r=np.unique(np.round(x,5),axis=0,return_index=True,return_inverse=True)
        x=x[idx]
    else:r=np.arange(len(x))
    n=Counter()
    for f,tag in faces:
        if len(set(r[f]))!=len(f):continue
        n.update(tuple(sorted((r[a],r[b]))) for a,b in zip(f,f[1:]+f[:1]))
    rim=defaultdict(set)
    for (a,b),c in n.items():
        if c==1:rim[a].add(b);rim[b].add(a)
    for side in (-1,1):
        pool=set(i for i in rim if abs(x[i,0])<.001 and x[i,2]<.022)
        seed=max(pool,key=lambda i:x[i,1])
        out=[seed];seen={seed}
        while x[out[-1],2] < .060:
            i=out[-1]
            cand=[k for k in rim[i] if k not in seen and side*x[k,0]>side*x[i,0]-.00025 and x[k,2]>x[i,2]-.001]
            if not cand:break
            j=max(cand,key=lambda j:(x[j,2]-x[i,2])+.5*side*(x[j,0]-x[i,0]))
            seen.add(j);out.append(j)
        v=x[out];v[:,0]*=side
        pass
        yield v
p=sys.argv[1:]
old,new,ref=[list(rail(f,i==2)) for i,f in enumerate(p)]

def fixed(a,b,step=.002):
    # Compare anatomically corresponding center-to-ear span. Normalize by
    # height, not by relative placement of the disputed rim.
    endx=.064
    def trim(v):
        j=next(j for j in range(1,len(v)) if v[j,0]>=endx)
        return np.vstack([v[:j],v[j-1]+(v[j]-v[j-1])*(endx-v[j-1,0])/(v[j,0]-v[j-1,0])])
    def lengths(v):
        return np.r_[0,np.cumsum(np.linalg.norm(np.diff(v,axis=0),axis=1))]
    a,b=trim(a),trim(b)
    length=lengths(b)[-1];d=np.arange(0,length,step)
    def sample(v):
        src=lengths(v); u=d*(src[-1]/length)
        return np.array([np.interp(u,src,v[:,j]) for j in range(3)]).T
    e=np.linalg.norm(sample(a)-sample(b),axis=1)*1000
    return np.sqrt(np.mean(e**2)),e.max(),d[np.argmax(e)]*1000,e[0], e[-1],len(e)
for i in range(2):
    print(i,"base/candidate/reference with 2 mm reference-pitch",fixed(old[i],ref[i]),fixed(new[i],ref[i]))
