# same mirrored mesh: split solve vs whole solve (exactness); and against the ordinary mesh (the plan's gate)
import os, sys, time, logging, numpy as np
logging.basicConfig(level=logging.WARNING)
for n in("speakersim.sweep","speakersim.mesh"): logging.getLogger(n).setLevel(logging.INFO)
from speakersim.drivers import DriverLibrary
from speakersim.project import ProjectDocument, examples as ex, pipeline as pp, published
from speakersim.fem import simulation as S, symmetry as SY
lib=DriverLibrary(); case=sys.argv[1]
orig_rs, orig_parts = S.run_sweep, SY.parts
res={}
def go(tag, env, split):
    os.environ["SIMCASTE_SYMMETRY"]=env
    SY.parts = orig_parts if split else (lambda *a,**k: None)
    def rs(*a,**k):
        r=orig_rs(*a,**k); res.setdefault(tag,[]).append(r); return r
    S.run_sweep=rs
    if case=="tifa6":
        p=published.project_for(published.BY_ID["sb-tifa6"],lib); p.sweep.f_min,p.sweep.f_max=30.,18000.; p.sweep.engines={**p.sweep.engines,"preset":"detail"}
    else: p=getattr(ex,case)()
    p.sweep.snap_freqs=[]
    t=time.perf_counter(); pp.run(ProjectDocument(p),name="x",lib=lib); print(f"## {tag}: run {time.perf_counter()-t:.1f}s, sweeps", [round(r.timings['total_s'],1) for r in res[tag]], "ndofs", res[tag][0].timings["ndofs"], res[tag][0].timings.get("symmetry"),flush=True)
go("split","on",True); go("whole, mirrored mesh","on",False); go("ordinary mesh","off",False)
db=lambda x:20*np.log10(np.abs(x))
a=res["split"][0]
for t in("whole, mirrored mesh","ordinary mesh"):
    b=res[t][0]; print(f"## split vs {t}: H max {np.abs(db(a.H)-db(b.H)).max():.2e} dB, on-axis {np.abs(db(a.H[:,0])-db(b.H[:,0])).max():.2e} dB, Za max {(np.abs(a.Za-b.Za)/np.abs(b.Za)).max():.2e}")
