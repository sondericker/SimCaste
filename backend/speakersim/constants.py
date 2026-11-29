"""Physical constants for air (20 degC, 1 atm). SI units throughout the engine."""

RHO0 = 1.204  # air density, kg/m^3
C0 = 343.2  # speed of sound, m/s
P0 = 101325.0  # static pressure, Pa
GAMMA = 1.4  # ratio of specific heats
ETA = 1.81e-5  # dynamic viscosity, Pa.s
PRANDTL = 0.71
P_REF = 20e-6  # SPL reference pressure, Pa

INCH = 0.0254
UNIT_SCALE = {"m": 1.0, "cm": 0.01, "mm": 0.001, "in": INCH, "ft": 12 * INCH}
