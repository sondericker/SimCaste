from .io import ProjectDocument
from .model import DriveSpec, DriverInstance, EnclosureSpec, MeasurementRecord, Project, RunRecord, SweepSettings

__all__ = ["Project", "ProjectDocument", "EnclosureSpec", "DriverInstance", "DriveSpec", "SweepSettings",
           "RunRecord", "MeasurementRecord", "example_ported_sub"]


def example_ported_sub() -> Project:
    """The validated ported-sub test case as a ready-to-run project."""
    from ..geometry.wizard import ported_sub_example
    params, drivers = ported_sub_example()
    return Project(name="Ported sub (example)", enclosure=EnclosureSpec(kind="wizard", params=params),
                   drivers=[DriverInstance(**d) for d in drivers])
