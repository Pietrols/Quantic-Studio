# First fixed-tilt yield study

Sun position follows NREL SPA at each interval midpoint. The incident plane-of-array
irradiance is direct beam projected onto the surface, isotropic diffuse sky and
ground reflection. For horizontal modules the ground term is zero and diffuse
sky equals DHI. Irradiance losses remove their declared fraction in order.

Ross estimates cell temperature using incident POA irradiance and the explicit
NOCT parameter; the model is not a wind-dependent thermal model. PVWatts relates
DC power to effective irradiance and the temperature difference from the module
reference. DC losses precede the inverter; the PVWatts inverter curve and AC
rating are distinct from the DC module rating. AC losses follow the inverter.
Energy is the interval mean AC power times the actual interval in hours.

Only local weather is used. The CC-5 validator binds the file hash, UTC grid,
model and signal units. A missing or invalid interval terminates the run at the
last valid boundary. Monthly energy splits intervals across UTC month boundaries.
A partial period is not extrapolated or reported as annual yield.

References and parameters: `docs/sources/entries/pv-cc5-contracts.yaml`,
`docs/specs/pv-site-and-yield.md`; the tests exercise original limiting cases.
Full-year benchmark and published SPA reference qualification are still pending.
