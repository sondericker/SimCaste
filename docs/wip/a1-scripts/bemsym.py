import time, numpy as np, resource
from speakersim.fem import bem as B
lo,hi=np.zeros(3),np.array([.22,.36,.28])
pat=[{"center":[.13,.25,.28],"normal":[0,0,1],"kind":"disc","radius":.06,"area":np.pi*.06**2},{"center":[.11,.1,.28],"normal":[0,0,1],"kind":"disc","radius":.013,"area":np.pi*.013**2}]
def vn(s):
    v=np.zeros((s.N,2),complex)
    for k in(0,1): v[s.patch==k,k]=s.scale[k]
    return v
import sys
full=[]
for f,cmp in((800,1),(2500,1),(3500,0),(5000,0),(7000,0),(10000,0)):
    s=B.box_surface(lo,hi,B.mesh_size(f),pat); v=vn(s)
    B.mirror_maps(s); m=s._mirror
    t=time.perf_counter(); p=B.solve_surface(s,f,v); ts=time.perf_counter()-t
    msg=""
    if cmp:
        s._mirror=[]; t=time.perf_counter(); p0=B.solve_surface(s,f,v); msg=f"whole {time.perf_counter()-t:.2f}s, rel diff {np.abs(p-p0).max()/np.abs(p0).max():.1e}"
    print(f"{f} Hz: N={s.N} planes={len(m)} split {ts:.2f}s {msg} peak {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1e9:.1f} GB",flush=True)
