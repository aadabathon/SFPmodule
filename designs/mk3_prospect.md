# SFP+ carrier: mk3 prospect

Dec 3, 2026 · draft for discussion with Rob

mk2 passes signal at 1G. mk3 should fix five known problems, prove the channel at 10G, and add only the blocks from the June deck that Rob's research actually needs.

## Where mk2 stands

mk2 works at 1G. On Dec 2 Rob got clean output on the SMAs with two different 1G modules. 10G, the rate the board was built for, has not been tested yet.

| Module | What drove it | RD+ amplitude | Edge |
| --- | --- | --- | --- |
| 1000BASE-T copper SFP | Its own auto-negotiation pattern | 339–342 mV | 143–150 ps rise |
| 1G ZX, 1550 nm single-mode | 5 MHz pulse into TD+ | 462 mV | 280 ps fall |

Those edges are set by the 1G modules, not the board. A 10G SFP+ edge is closer to 30 ps (one bit is 97 ps), so the traces have not been stressed yet.

The SMAs only seated after Rob filed 0.040" off the SMA edge. The cause is our outline, not the fab (see the fix list). Rob's first board lost an SMA to a bad cable.

## What the board was originally for

Rob's June deck (SFPpcb.pptx) scoped a TX/RX board that bridges a standard SFP+ module to his experimental laser and detector over coax. mk2 built the signal path and the module's low-speed interface. The deck itself put the control side off: "we don't need to implement this on the first pass."

| Block in the June deck | What the deck said | mk2 | mk3 |
| --- | --- | --- | --- |
| SFP+ cage and module | Industry-standard plug-in, fiber or copper, e.g. 850 nm | Built | JLC assembles the connector |
| High-speed TX/RX to laser and detector | Controlled impedance, SMA or GPPO | Built: 100 Ω GCPW pairs to four edge SMAs | SMA edge fix |
| CDR | "We don't necessarily need CDR"; SY87701 cited for 1GbE | Not built | Depends on the free-space channel |
| Clock out | On the block diagram | Not built | Comes with a CDR |
| Module low-speed interface | I2C plus logic I/O per the SFP MSA | Built: 8-pin header (Vin, GND, SDA, SCL, TX_DIS, TX_FLT, RX_LOS, MOD_ABS) | |
| Microcontroller and host control | USB from any easy microcontroller; I2C to the module | Not built | Rob's call |
| Laser and detector control | TEC, bias, analog and digital control; deferred | Not built | Rob's call |
| DC power distribution | Bias, cooler and logic power | Module only: 3.3 V LDO with SFF-8431 filtering | Grows with the control side |

## mk3: fix what mk2 taught us

Five fixes are known now, and none of them changes the architecture.

| Problem on mk2 | Cause | mk3 fix |
| --- | --- | --- |
| SMA ground pins won't seat without filing | The outline was redrawn between the Aug 11 and Aug 28 outputs (3.360" to 3.350" long) but the SMA holes didn't move, so they now sit 0.010" too deep: 4.91 mm from the edge against the Würth spec of 4.67 ± 0.05 mm. JLC matched the drawing: 3.350" designed, 3.350" measured. | Holes back at 4.67 mm, biased 0.1–0.2 mm toward a gap so JLC's routing tolerance can't block seating. Waive copper-to-edge at the SMA pads. |
| One board lost to hand-soldering the SFP connector | Fine-pitch connector soldered by hand | JLC assembles the SFP connector, at least |
| JLC audit failed with "drill file missing" | The fab zips held Gerbers only | Build the zip with `tools/jlc_package.py`, which checks drill, outline and SMA hole-to-edge |
| LDO may oscillate (not yet seen on hardware) | The LD29150 wants about 1 Ω or more of output-cap ESR (datasheet Fig. 18); C5 is a 10 µF X7R MLCC | An output cap in the stable ESR window, e.g. tantalum. First, scope the mk2 3.3 V rail. |
| 0.13 mm spike at one outline corner | Left over from the same outline redraw | Clean up the outline |

Not a layout change: put SMA connector savers on every board, since a bad cable already killed one SMA.

## Decisions for Rob

These are architecture calls, and each one changes the layout, so they need Rob before mk3 routing starts.

- [ ] SMA shell net: GND or cGND (chassis)?
- [ ] One GND-to-cGND bond point, and where. mk2 has two optional through-holes near the cage, added at Rob's request.
- [ ] Confirm the cGND pour through the cage keepout. The Samtec SFPK-SL keepout notes allow chassis ground there.
- [ ] Wider traces with a larger coplanar gap: lower conductor loss and less sensitivity to etch, but it reopens the locked geometry.
- [ ] Which of the June deck's deferred blocks (CDR, clock out, microcontroller, laser control) go on mk3, and which wait.

## Proving 10G

A 10G pass means a 10G link runs error-free through the board. A PC with a 10G SFP+ NIC can show that without a pattern generator. This is a proposal for Rob to weigh in on.

1. Put a 10G SFP+ module (an 850 nm SR, like the June deck's example) in a mk2 board. Use a board filed only about 0.010", so the SMA launch is as designed.
2. Run fiber from the module to the NIC. A 10GBASE-R port usually transmits continuously, so RD± carries 10.3125 Gb/s even before link comes up.
3. Scope RD± on the 12 GHz Infiniium. An eye diagram needs software clock recovery (the serial-data option). Without it, check edges and amplitude.
4. Loop RD± back into TD± with a matched pair of short SMA cables. The module sends back what it received, and the NIC should report link up.
5. Pass: the link holds with zero errors in the NIC's counters for 10 minutes. That is about 6 × 10¹² bits, which puts the bit error rate below about 5 × 10⁻¹³ at 95% confidence.

The SMA loopback sits where the June deck puts the laser and detector, so this test is also a dry run of the free-space setup.

## Questions for Rob

The June deck says what the board connects to, not what the research needs. These answers set mk3's scope and point toward mk4 and a product board.

1. What are the experimental laser and detector? The deck mentions LWIR and TEC control. What wavelength, modulation bandwidth, drive level and impedance should we design for?
2. What data rate does the free-space link target: 1.25 Gb/s, 10.3 Gb/s, or both?
3. Will the free-space channel need a CDR or retimer to clean up jitter before the module?
4. When should the microcontroller come in: host control over USB, module I2C, laser TEC and bias?
5. What does a product-level board mean to you: who uses it, how is it powered, and what does it plug into?
6. Fab plan for mk3: quantity, budget, timeline, and is JLC assembly OK on your account?
