"""Continuous projected-area floor shared by planning and Blender probes."""
from itertools import product
from mathutils import Matrix, Vector

def minimum(g,h):
    n=len(g)
    floor=1.; minimum_weights=[0.]*n
    for pattern in product((-1,0,1),repeat=n):
        free=[i for i in range(n) if pattern[i]<0]
        u=[max(t,0) for t in pattern]
        if free:
            m=[[2*h[i][j] for j in free] for i in free]
            rhs=[-g[i]-2*sum(h[i][j]*u[j] for j in range(n) if j not in free) for i in free]
            if len(free)==1:
                if abs(m[0][0])<1e-12:
                    continue
                sol=[rhs[0]/m[0][0]]
            else:
                mm=Matrix(m)
                if abs(mm.determinant())<1e-12:
                    continue
                sol=mm.inverted()@Vector(rhs)
            if any(not (0<t<1) for t in sol):
                continue
            for i,t in zip(free,sol):
                u[i]=t
        score=1+sum(x*y for x,y in zip(g,u))+sum(h[i][j]*u[i]*u[j] for i in range(n) for j in range(n))
        if score<floor:
            floor=score; minimum_weights=u
    return floor,minimum_weights


def triangle_mix_floor(points,triangle,fields):
    a,b,c=triangle
    p,q=points[b]-points[a],points[c]-points[a]
    n=p.cross(q)
    if n.length_squared<=0:
        return 0.
    dp,dq=[],[]
    for field in fields:
        x,y=field[b]-field[a],field[c]-field[a]
        if x.length_squared or y.length_squared:
            dp.append(x); dq.append(y)
    scale=n.length_squared
    g=[n.dot(x.cross(q)+p.cross(y))/scale for x,y in zip(dp,dq)]
    h=[[n.dot(x.cross(v)+u.cross(y))/(2*scale) for u,v in zip(dp,dq)] for x,y in zip(dp,dq)]
    return minimum(g,h)[0]
