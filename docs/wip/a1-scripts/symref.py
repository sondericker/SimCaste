import os, sys, logging, numpy as np
from speakersim.drivers import DriverLibrary
from speakersim.project import ProjectDocument, examples as ex, pipeline as pp
from speakersim.fem import simulation as S
from speakersim.fem.simulation import log_frequencies
lib=DriverLibrary(); orig=S.run_sweep; case=sys.argv[1]
def go(env, k):
    os.environ["SIMCASTE_SYMMETRY"]=env; got=[]
    def rs(*a,**kw):
        r=orig(*a,**kw); got.append(r); return r
    S.run_sweep=rs
    p=getattr(ex,case)(); p.sweep.snap_freqs=[]; p.sweep.points_per_octave=int(os.environ.get("PPO","12"))
    p.mesh.elements_per_wavelength*=k; p.mesh.h_cone_factor/=k
    pp.run(ProjectDocument(p),name="x",lib=lib); r=got[0]; print(env,k,"ndofs",r.timings["ndofs"],r.timings.get("symmetry"),flush=True); return r
db=lambda x:20*np.log10(np.abs(x))
ref=go("on",float(sys.argv[2]))
for env in("on","off"):
    for k in(1.0,1.4):
        r=go(env,k); d=np.abs(db(r.H[:,0,0])-db(ref.H[:,0,0])); z=np.abs(r.Za[:,0,0]/ref.Za[:,0,0]-1)
        i=d.argmax(); print(f"## {env} x{k}: on-axis vs fine: max {d.max():.3f} dB at {r.freqs[i]:.0f} Hz, median {np.median(d):.4f} dB; Za max {z.max():.3f} median {np.median(z):.5f}",flush=True)
