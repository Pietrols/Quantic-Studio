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
The sun position reproduces the published SPA example (NREL/TP-560-34302, Table A5.1)
through the whole study. The angle includes atmospheric refraction, so air pressure
and temperature matter most when the sun is low. A full synthetic year is checked
hour by hour against the equations above, written out separately in the test. Its
energy belongs to that authored scenario and says nothing about a real site.
