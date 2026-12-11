import json,sys
from pathlib import Path
import numpy as np
x,grid,faces,y=json.loads(Path(sys.argv[1]).read_text())
x,y=np.array(x),np.array(y)
# The recorded JSON stores the full-strength projected control lattice.
def interp(pts,s,x):
 return np.array([np.interp(x,s,pts[:,j]) for j in range(3)])
def measure(pts,rails,h):
 out=[]
 for k,ids in enumerate(rails):
  q=pts[list(ids)];s=np.r_[0,np.cumsum(np.linalg.norm(np.diff(q,axis=0),axis=1))]
  for j,t in enumerate(s[1:-1],1):
   if t<h or t+h>s[-1]: continue
   a,b=q[j]-interp(q,s,t-h),interp(q,s,t+h)-q[j]
   ang=np.degrees(np.arccos(np.clip((a@b)/(np.linalg.norm(a)*np.linalg.norm(b)),-1,1)))
   out.append((ang,k,j))
 return len(out),round(float(np.percentile([a for a,_,_ in out],90)),3),tuple(round(v,3) for v in max(out))
for name,rails in [('horizontal',grid),('vertical',list(zip(*grid)))]:
 for h in (0.004,.008):
  print(name,h,'baseline',measure(x,rails,h),'rejected full-strength',measure(y,rails,h))
