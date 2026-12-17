import sys, ctypes, os, gc
lib=ctypes.CDLL(None); task=ctypes.c_uint.in_dll(lib,"mach_task_self_").value
lib.task_set_exception_ports(task, 1<<10|1<<1, 0, 1, 0)
case,fix=sys.argv[1],sys.argv[2]
if case.startswith("axi"):
    import netgen.occ as occ
    f=occ.WorkPlane().Rectangle(1,1).Face(); m=occ.OCCGeometry(f,dim=2).GenerateMesh(maxh=.05)
elif case=="fail":
    import netgen.occ as occ
    from netgen.meshing import MeshingStep
    b=occ.Box(occ.Pnt(0,0,0),occ.Pnt(1,1,1)); m=occ.OCCGeometry(b).GenerateMesh(maxh=.08,perfstepsend=MeshingStep.MESHSURFACE)
else:
    from speakersim.drivers import DriverLibrary
    from speakersim.project import ProjectDocument, examples as ex, pipeline as pp, published
    L=DriverLibrary(); p=published.project_for(published.BY_ID["sb-tifa6"],L) if case=="tifa6" else getattr(ex,case)()
    m=pp.build_mesh(ProjectDocument(p),pp.resolve_drivers(p,L)[0])
if fix=="fix":
    import atexit
    from netgen.meshing import Mesh
    atexit.register(lambda: Mesh(3))
