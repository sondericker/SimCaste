import os, sys, numpy as np
sys.argv=["x","paraflex_top","1"]
src=open("docs/wip/a1-scripts/symref.py").read().split("ref=go(")[0]
exec(src)
R={}
for k in(1.0,5.0):
    for env in("on","off"):
        r=R[env,k]=go(env,k); np.savez(f"docs/wip/a1-scripts/ref_{env}_{k}.npz",freqs=r.freqs,H=r.H,Za=r.Za)
def cmp(a,b,t):
    x,y=R[a],R[b]; f=np.intersect1d(x.freqs,y.freqs); ix=np.searchsorted(x.freqs,f); iy=np.searchsorted(y.freqs,f)
    d=np.abs(db(x.H[ix,0,0])-db(y.H[iy,0,0])); z=np.abs(x.Za[ix,0,0]/y.Za[iy,0,0]-1)
    print(f"## {t}: on-axis max {d.max():.3f} dB at {f[d.argmax()]:.0f} Hz, median {np.median(d):.3f}; Za max {z.max():.4f} median {np.median(z):.4f}",flush=True)
cmp(("on",5.0),("off",5.0),"the two finest agree")
for ref in(("on",5.0),("off",5.0)):
    cmp(("on",1.0),ref,f"default mirrored vs fine {ref[0]}"); cmp(("off",1.0),ref,f"default ordinary vs fine {ref[0]}")

sys.stdout.flush(); os._exit(0)
