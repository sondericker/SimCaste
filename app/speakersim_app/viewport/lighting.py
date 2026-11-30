"""Studio lighting and the cabinet material, shared by every 3D view (Design view, wizard preview, import dialog,
Analysis 3D field, example thumbnails) so they all look the same: lit, readable, with each panel a different shade.

VTK's default single headlight lights every face the camera sees equally, so a dark cabinet on a dark background
reads as a flat silhouette. Three camera-relative lights (key, fill, rim) give each face its own brightness wherever
the user orbits."""
from __future__ import annotations

# cabinet surface: enough ambient that faces in shadow stay readable, a soft satin highlight
CABINET = dict(ambient=0.34, diffuse=0.82, specular=0.22, specular_power=24)


def studio_lighting(plotter):
    """Replace the default light with a key / fill / rim set that follows the camera."""
    import pyvista as pv
    plotter.remove_all_lights()
    # camera-light coordinates: the camera sits at (0, 0, 1) looking at the origin, +y is screen up
    for pos, intensity in (((-0.7, 0.9, 1.0), 0.85),    # key: upper left, in front
                           ((1.0, 0.15, 0.7), 0.45),    # fill: right, softer
                           ((0.2, 0.8, -1.0), 0.35),    # rim: above and behind, separates the edges
                           ((0.0, 0.0, 1.0), 0.18)):    # a touch of headlight so nothing goes black
        plotter.add_light(pv.Light(position=pos, focal_point=(0, 0, 0), light_type="camera light",
                                   intensity=intensity))
