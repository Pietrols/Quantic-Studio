wp: WP-4.30
model: Claude
event: changed-design
commit: none
date: 2026-12-30
summary: Rework of the solar preview after the review of 4a01ac5, asked for by Peter. Rows at a fixed tilt shade each other, impossible weather and intervals above one hour are refused, voltages carry their design temperature, an empty battery forms no island, I-V curves have named rules for low light, direct light has an incidence-angle model, and each result says what it leaves out. The tests run with the rest of the repository. Shared contracts, shell, power study and the colours stay open. No work package is accepted by this.
evidence: 88 solar tests, 17 of the 22 new ones fail on 4a01ac5; 7 browser journeys; 400 random battery days; two typical years of real stations; apps/solar/QUALIFICATION.md
