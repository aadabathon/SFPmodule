# SFP+ carrier: mk3 prospect

Dec 3, 2026 · updated Dec 29 · draft for discussion with Rob

mk2 passes signal at 1G, and 10G SR modules now run in it end to end. mk3 should fix eight known problems, prove the channel at the full 10G line rate, and add only the blocks from the June deck that Rob's research actually needs.

## Where mk2 stands

mk2 works at 1G. On Dec 2 Rob got clean output on the SMAs with two different 1G modules. On Dec 17 two mk2 boards ran a pair of 10G SR modules back to back over fiber. 10G data, the rate the board was built for, has not been tested yet.

| Module | What drove it | RD+ amplitude | Edge |
| --- | --- | --- | --- |
| 1000BASE-T copper SFP | Its own auto-negotiation pattern | 339–342 mV | 143–150 ps rise |
| 1G ZX, 1550 nm single-mode | 5 MHz pulse into TD+ | 462 mV | 280 ps fall |
| 10GBASE-SR, 850 nm multimode, board to board (Dec 17) | 456 MHz square wave from the scope's Aux Out, single-ended into one TD SMA on board A; RD± read on board B | 301 mV per leg, about 600 mV differential | 77 ps rise, 80 ps fall (10–90%, scope included) |

The 1G edges are set by the 1G modules, not the board. A 10G SFP+ edge is closer to 30 ps (one bit is 97 ps).

The Dec 17 run put the first 10G-class edge through the board. About 600 mV differential sits inside the SFF-8431 module output range of 300–850 mV. Taking out the scope's own ~35 ps leaves about 69 ps 10–90% (roughly 45 ps 20–80%) for the module, RD traces, SMA and cable together; at 25 ps per sample the measurement can't split those apart. There is small ringing after each edge, and finding its source needs the saved waveform, not a photo. Bench photo: [mk2_10G-SR_bench_2026-12-17.jpg](../Screenshots/mk2_10G-SR_bench_2026-12-17.jpg).

It is still not a 10G test. A 456 MHz square wave is a 1010 pattern at 0.91 Gb/s, with 1.1 ns to settle after every edge, so it can't show intersymbol interference or eye closure, and the TD side only carried 0.91 Gb/s. The 10G test below is still the gate.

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
| Microcontroller and host control | USB from any easy microcontroller; I2C to the module | Not built | USB-C and an MCP2221A USB-to-I2C chip on the board, no microcontroller (Rob, Dec 29) |
| Laser and detector control | TEC, bias, analog and digital control; deferred | Not built | Rob's call |
| DC power distribution | Bias, cooler and logic power | Module only: 3.3 V LDO with SFF-8431 filtering | Grows with the control side |

## mk3: fix what mk2 taught us

Eight fixes are known now, and none of them changes the architecture. The last three turned up when mk2 was ported to KiCad, and each one is confirmed in the Aug 28 fab files. As of Dec 19, all eight are done: the board and BOM fixes in KiCad 9, the zip check in `tools/`. The KiCad copy of mk2 matches its Aug 28 fab files layer by layer, so mk3 work no longer needs Altium. Exact coordinates and measured results are in [mk3_changes.md](mk3_changes.md).

| Problem on mk2 | Cause | mk3 fix |
| --- | --- | --- |
| SMA ground pins won't seat without filing | The outline was redrawn between the Aug 11 and Aug 28 outputs (3.360" to 3.350" long) but the SMA holes didn't move, so they now sit 0.010" too deep: 4.91 mm from the edge against the Würth spec of 4.67 ± 0.05 mm. JLC matched the drawing: 3.350" designed, 3.350" measured. | Outline redrawn with the edge 4.57 mm from the holes: Würth's 4.67 less 0.10 mm, so JLC's ±0.2 mm routing tolerance can't block seating. Waive copper-to-edge at the SMA pads. |
| One board lost to hand-soldering the SFP connector | Fine-pitch connector soldered by hand | JLC assembles the SFP connector, at least |
| JLC audit failed with "drill file missing" | The fab zips held Gerbers only | Build the zip with `tools/jlc_package.py`, which checks drill, outline and SMA hole-to-edge |
| LDO may oscillate (not yet seen on hardware) | The LD29150 wants 1 Ω or more of output-cap ESR (datasheet Fig. 18); C5 and C1 are both 10 µF X7R MLCCs on the LDO output | C5 → 10 µF tantalum, C1 → no-fit. First, scope the mk2 3.3 V rail. |
| 0.13 mm spike at one outline corner | Left over from the same outline redraw | Clean up the outline |
| Possible RX_LOS-to-GND short: on L3, a GND via sits 0.010 mm from the RX_LOS track | A clearance hit (rule 0.09 mm) that Altium's DRC flagged and that went to fab. A short would hold LOS low, and a data test wouldn't notice. | Move the via or the track. To check a mk2 board: with no module in, RX_LOS (J1 pin 8) should read 3.3 V; 0 V means a short. |
| The board lists L1/L2 as a Würth 6.8 µH, 165 mA, 2.8 Ω inductor, not the schematic's 1 µH Murata | The part was changed in the schematic and never pushed to the board. mk2 got the right part only because its BOM was written by hand from the schematic. The C1 and C4 values on the board are stale too. | Push the schematic to the board, and check the generated JLC BOM before upload |
| TX_DIS via pad 0.173 mm from the left edge | JLC's ±0.2 mm routing tolerance can clip the pad ring. The hole is 0.45 mm in, out of reach. | Move the via in at least 0.13 mm |

Not a layout change: put SMA connector savers on every board, since a bad cable already killed one SMA.

## mk3 scope from Rob, Dec 29

A quick spin: the mk2 fixes above, plus a USB interface. A draft is laid out and routed in the KiCad project at 100 × 84.75 mm; it still needs review before ordering. Parts: [MK3_BOM_APPENDIX.xlsx](../Docs/MK3_BOM_APPENDIX.xlsx).

- **USB:** an MCP2221A (SOIC) on the existing 3V3, SDA, SCL and GND nets, with a USB-C connector on every board. The board is still powered from the green header.
- **Green header:** stays the same, so the I2C lines can be monitored there.
- **Switches:** TX_Disable and Rate Select go to ground through switches, with pull-ups. Rate Select (pin 7) was a no-connect on mk2.
- **Status LEDs:** TX_Fault, MOD_ABS and LOS through a buffer, plus a power light.

**USB-C position:** Rob would like it on the edge opposite the SMAs if there's room. It needs 9.6 mm, and the gaps beside the header are 7.1 and 7.6 mm. A trial placement fits if the header moves 5.75 mm toward the SMAs.

Still to settle with Rob:

- [ ] Is moving the green header 5.75 mm OK?
- [ ] USB-C shell: GND or cGND? A USB cable also ties signal GND to the PC, so settle this with the two ground questions below.
- [ ] LEDs lit when healthy (as drafted) or on a fault? It's a swap to a pin-compatible buffer.
- [ ] Module pin 9 is tied to GND. On SFP+ it is RS1, the transmit rate select. Leave it, or put it on a switch too?

## Decisions for Rob

These are architecture calls, and each one changes the layout, so they need Rob before mk3 routing starts.

- [ ] SMA shell net: GND or cGND (chassis)?
- [ ] One GND-to-cGND bond point, and where. mk2 has two optional through-holes near the cage, added at Rob's request.
- [ ] Confirm the cGND pour through the cage keepout. The Samtec SFPK-SL keepout notes allow chassis ground there.
- [ ] Wider traces with a larger coplanar gap: lower conductor loss and less sensitivity to etch, but it reopens the locked geometry.
- [x] Which of the June deck's deferred blocks go on mk3. *Dec 29: the USB-to-I2C link only. CDR, clock out and laser control were not in Rob's list.*

## Proving 10G

A 10G pass means a 10G link runs error-free through the board. A PC with a 10G SFP+ NIC can show that without a pattern generator. This is a proposal for Rob to weigh in on.

1. Put a 10G SFP+ module (an 850 nm SR, like the June deck's example) in a mk2 board. Use a board filed only about 0.010", so the SMA launch is as designed. *Modules in hand and running in mk2 as of Dec 17. Still missing: a 10.3125 Gb/s source, i.e. the NIC (or a BERT or FPGA transceiver board, if the lab has one).*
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
4. When should a microcontroller come in for laser TEC and bias? (Host USB and module I2C are covered on mk3 by the MCP2221A.)
5. What does a product-level board mean to you: who uses it, how is it powered, and what does it plug into?
6. Fab plan for mk3: quantity, budget, timeline, and is JLC assembly OK on your account?
