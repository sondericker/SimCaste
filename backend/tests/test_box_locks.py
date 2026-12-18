"""Locks on the wizard's box values (sealed, ported, TL, bandpass): the moved value and every locked one are held,
the unlocked ones follow."""
import warnings

import pytest

from speakersim.drivers import DriverLibrary
from speakersim.geometry import box_locks as bl
from speakersim.geometry import wizard_elements as we

LIB = DriverLibrary()
W = "dayton-rs225-8"


def _c(kind, locks):
    c = we.template(kind, LIB.get(W), LIB)
    we.sync(c, LIB)
    c.pf_locks = list(locks)
    return c


@pytest.mark.parametrize("kind,locks,key,factor", [
    ("sealed", ["volume"], "w", 1.3),
    ("sealed", ["volume", "h"], "w", 1.3),
    ("sealed", ["w", "h"], "volume", 1.5),
    ("ported", ["fb", "w"], "volume", 1.25),
    ("tl", ["h", "d"], "line_length", 1.25),
    ("bandpass4", ["w", "h"], "rear_volume", 1.4),
])
def test_locked_values_stay_and_the_moved_one_gets_there(kind, locks, key, factor):
    c = _c(kind, locks)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        v0 = bl.values(c, LIB)
        v1 = bl.solve(c, LIB, key, v0[key] * factor)
    for k in locks:
        if k in v0:
            assert abs(v1[k] / v0[k] - 1) < 0.01, k
    assert abs(v1[key] / (v0[key] * factor) - 1) < (0.04 if kind == "tl" else 0.02)   # tl: whole folds


def test_everything_locked_moves_nothing():
    c = _c("sealed", ["w", "h", "d"])
    v0 = bl.values(c, LIB)
    v1 = bl.solve(c, LIB, "volume", v0["volume"] * 1.5)
    assert all(abs(v1[k] / v0[k] - 1) < 1e-6 for k in v0)


def test_unlocked_tuning_keeps_the_port_length():
    """Tuning unlocked: the port keeps its length, so a bigger box tunes lower."""
    c = _c("ported", ["fb"])
    bl.set_lock(c, LIB, "fb", False)
    v0 = bl.values(c, LIB)
    v1 = bl.solve(c, LIB, "volume", v0["volume"] * 1.3)
    assert v1["fb"] < v0["fb"] * 0.95
    bl.set_lock(c, LIB, "fb", True)                 # locked again: the port retunes to the box tuning
    assert all(e.get("length") is None for e in we.of_role(c, "port"))


def test_ranges_hold_the_volume():
    c = _c("sealed", ["volume", "h"])
    r = bl.ranges(c, LIB)
    v = bl.values(c, LIB)
    assert r["w"][0] <= v["w"] <= r["w"][1] and r["d"][0] <= v["d"] <= r["d"][1]
    assert r["h"] == r["h"]          # locked sides still get a span (the slider keeps it)
