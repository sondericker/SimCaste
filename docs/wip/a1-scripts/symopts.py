import os,time,numpy as np,netgen.occ as occ
from speakersim.drivers import DriverLibrary
from speakersim.project import ProjectDocument, examples as ex, pipeline as pp, published
lib=DriverLibrary()
P={n:getattr(ex,n)() for n in ("paraflex_top","sealed_bookshelf","ported_sub")}
P["tifa6"]=published.project_for(published.BY_ID["sb-tifa6"],lib)
orig=occ.OCCGeometry.GenerateMesh
for n,p in P.items():
    doc=ProjectDocument(p); pls,_=pp.resolve_drivers(p,lib)
    for tag,mode,o in [("ordinary","off",{}),("half","on",{})]:
        os.environ["SIMCASTE_SYMMETRY"]=mode
        def gm(self,*a,_o=o,**k): k.update(_o); return orig(self,*a,**k)
        occ.OCCGeometry.GenerateMesh=gm
        try:
            t=time.time(); m=pp.build_mesh(doc,pls); e=np.linalg.norm(m.points[m.tets[:,0]]-m.points[m.tets[:,1]],axis=1)
            print(f"{n:17s}{tag:18s} mirror={m.info.get('mirror')} tets {len(m.tets)} pts {len(m.points)} {time.time()-t:.1f}s",flush=True)
        except Exception as err: print(n,tag,"ERR",str(err)[:100],flush=True)
