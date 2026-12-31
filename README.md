# SFP+ Carrier Board

![mk3 board, top side](Screenshots/mk3_top.png)

A 4-layer, 10 Gb/s SFP+ **interface/media board**. It holds an SFP+ module, powers it,
routes the module's two high-speed differential pairs (TD±, RD±) out to 4× SMA coax, and
breaks the low-speed control/I²C pins out to an 8-pin header. mk3 adds USB-C access to the
module's I²C bus, two control switches and five status LEDs. Built for a free-space optical
comms experiment (long-wavelength / QCL) where an external laser and detector sit on the
coax side and the host PC runs the bit-error test in software over its NIC/SFP.

mk1 and mk2 were designed in **Altium Designer**. mk3 is designed in **KiCad 9**, starting from a port of mk2
that matches its fab files layer by layer. Fabbed at **JLCPCB** (4-layer), designed for **10 Gb/s**.

> **Status (Dec 30, 2026)**
>
> - **mk3 is the current design.** It is routed at 100 × 84.75 mm and **has not been ordered**. The design
>   review was done on Dec 30; some of its choices still need Rob's OK
>   ([designs/mk3_prospect.md](designs/mk3_prospect.md)).
> - **mk2 is the newest board that has been built** (fabbed Oct 2026, brought up 2026-12-02). Clean output
>   at **1G** with a 1000BASE-T copper module and a 1G ZX 1550 nm module. On 2026-12-17 a pair of
>   **10GBASE-SR** modules ran board to board over fiber with a 456 MHz clock (0.91 Gb/s): clean
>   ~600 mV differential output with 10G-class edges. **10G data is not yet tested on any board.**

### mk2 and mk3 compared

| | mk2 (built) | mk3 (current design) |
|---|---|---|
| Size | 58.0 × 85.1 mm | 100 × 84.75 mm; the extra width is all on the right |
| TD/RD pairs, SMA and module positions | | Same as mk2 |
| SMA holes to board edge | 4.91 mm; the edge had to be filed | 4.57 mm |
| Module I²C over USB | None | USB-C (J2) and an MCP2221A bridge (U2) |
| TX disable | Header only | LASER switch (SW1) and header |
| Rate select | RS0 not connected, RS1 tied to GND | RATE switch (SW2) sets both |
| Status LEDs | None | Power, module, laser on, RX signal, TX fault |
| Test points | None | 3V3, VCCT, VCCR and two GND |
| Swapped supply wires | No protection | Series diode D6 |
| Regulator output caps | C5 and C1, both ceramic | C5 tantalum, C1 not fitted |
| Vias | Bare | Covered with solder mask |
| Mounting holes | 4 | 5 |

Known mk2 problems and their fixes are in [designs/mk3_changes.md](designs/mk3_changes.md).

---

## What this board is (and isn't)

- **Is:** a carrier — power, high-speed pair break-out to SMA, and module control over a header,
  USB, switches and LEDs. Nothing active sits in the high-speed path.
- **Isn't:** a compute board. There is **deliberately no FPGA or programmable MCU** on it. The
  MCP2221A is a fixed-function USB-to-I²C bridge. The host is the test master.

The CDR and the on-board laser driver / detector-TIA / TEC **wait for a later board**
(gated on getting the laser/detector part numbers and any reference design).

---

## Key specs

| Item | Value |
|---|---|
| Board size (mk3) | 100 × 84.75 mm, 1.5 mm corner radius |
| Layers | 4 (Signal / GND / 3V3 / cGND) |
| Line rate | 10 Gb/s design; mk2 verified at 1.25 Gb/s so far (10G SR modules run; 10G data untested) |
| Supply | About 5 V or more at H1 on mk3; USB does not power the board |
| Differential impedance | 100 Ω (SFP+ standard) |
| Differential pairs (DC100) | coplanar on L1 over L2 GND, 0.108 mm width; 0.127 mm gap to the ground beside it on mk3 (mk2 came out at about 0.10 mm) |
| Single-ended fan-out to SMA (SC50) | coplanar, 0.226 mm width (deliberately ~47 Ω, return loss within tolerance) |
| Top prepreg (L1→L2) | 0.2104 mm, 7628 glass, Dk ≈ 4.4 |
| Core (L2→L3) | 1.065 mm, Dk ≈ 4.6 |
| Solder mask model | 0.03048 mm in-gap coating, Dk 3.8 |
| Intra-pair skew | limit 3 mil (0.076 mm); as routed, TD 0.010 mm and RD 0.052 mm |
| Fab target | JLCPCB, controlled impedance ±10% |

---

## Stackup

```
L1  Signal   — high-speed pairs (GCPW), low-speed control routing, GND fill, supply copper areas
L2  GND      — signal reference plane (no tracks; kept solid & unbroken under the pairs)
L3  3V3      — power distribution, a few low-speed tracks
L4  cGND     — chassis / shield ground (isolated from signal GND), low-speed control routing
```

High-speed pairs live on **L1** referenced to the adjacent **L2 GND** plane through the top
prepreg. Signals never reference the 3V3 plane; the GND/3V3 plane pair provides distributed
decoupling capacitance. Double-ground behavior is achieved by making L4 a separate chassis net
rather than a second signal ground.

---

## Signal chain

- **High-speed pairs (TD±, RD±):** length-matched differential GCPW (grounded coplanar
  waveguide) on L1 out of the SFP connector, splitting into single-ended coplanar 50 Ω lines to
  the SMAs. A ground-stitching via fence (~1–2 mm, ≈ λ/20) runs alongside to keep the side-ground
  and return path continuous at 10G. Each leg ends at one of 4× SMA edge-launch connectors (S1–S4).
- **Control / I²C:** broken out to 8-pin header **H1** — `Vin, GND, SDA, SCL, TX_DIS, TX_FLT,
  RX_LOS, MOD_ABS`, with 10 kΩ pull-ups per SFF-8431. The part and pinout are the same on mk2 and mk3.
- **USB (mk3):** USB-C (J2) → ESD protection (U4) → **MCP2221A** (U2) on the same SDA/SCL as the header,
  so a PC can read the module and the header can still be used to watch the bus. Data only.
- **Switches (mk3):**

  | Switch | Position | What it does |
  |---|---|---|
  | LASER (SW1) | ON | Ties TX_DIS to GND: transmitter enabled |
  | | OFF | TX_DIS pulled high (R12): transmitter disabled |
  | RATE (SW2) | LOW | Ties RS0 and RS1 to GND: 4.25 Gb/s and below |
  | | HIGH | Both pulled high (R13, R19): above 4.25 Gb/s |

  With LASER ON, TX_DIS is shorted straight to GND. If something drives TX_DIS from the header, use an
  open-drain output, never one that drives high.
- **LEDs (mk3):** POWER, MODULE and RX SIGNAL (green) and LASER ON (yellow) light when the named thing is
  true. TX FAULT (red) lights on a fault, and only with a module plugged in. The module's status lines
  are buffered by U3 (SN74LVC07A, open drain). A short guide is printed on the
  [back of the board](Screenshots/mk3_back.png).

---

## Power

**mk3:** **Vin** comes in on header H1, goes through **D6** (SS34, protects against swapped supply
wires) and is regulated to **3.3 V** by **U1, ST LD29150DT33** (LDO; C4 1 µF input, C5 10 µF tantalum
output). D6 drops up to about 0.55 V, so supply about 5 V or more. The 3.3 V rail is split by
**L1/L2** (1 µH) with C2/C3 bypass caps into the module's **VccT** and **VccR**, which keeps TX-side supply
noise off the RX side. C1 has a footprint but is not fitted.

**mk2** has no D6, and its C5 and C1 are both ceramic.

> The LD29150 datasheet (Fig. 18) wants roughly 1 Ω or more of output-cap ESR for stability. mk2's C5
> and C1 are X7R MLCCs with milliohm ESR, which is why mk3 changes them. mk2 has not been seen to
> oscillate, but nobody has scoped its 3.3 V rail yet
> (see [designs/mk3_changes.md](designs/mk3_changes.md)).

---

## Grounding architecture (two ground systems)

This is the core of the design and the thing to understand before modifying anything.

- **GND (signal ground)** — the L2 plane. The return reference for the high-speed pairs. Kept
  **solid and unbroken** under both pairs.
- **cGND (chassis ground)** — a separate net on L4. Bonds the **SFP cage shield**, the **mounting
  holes** and, on mk3, the **USB-C shell** (through R9) to the enclosure. Isolated from GND
  on the board so chassis/shield noise stays off the signal reference.

The **SMA shells are on GND** on both mk2 and mk3 (see open questions).

Via net topology (net assignment decides what each via connects vs. skips via auto anti-pad):

| Via type | Net | Connects | Skips (anti-pad) |
|---|---|---|---|
| GND stitch | GND | L1 + L2 | L3 (3V3), L4 (cGND) |
| cGND shield / mount | cGND | L1 + L4 | L2 (GND), L3 (3V3) |
| 3V3 delivery | 3V3 | L1 + L3 | L2 (GND), L4 (cGND) |

The SFP cage grounds through its own **through-hole SHIELD pins** into the L4 cGND pour — no
separate stitching vias needed for the cage. Mounting holes are plated through-pads (3.26 mm,
4-40 clearance), solder-mask-opened for metal-to-metal screw contact to the enclosure.

> **Single-point rule:** GND and cGND must meet at no more than one point (no ground loop). Nothing
> joins them on the board. One optional hole, MH5, is on cGND and marked `GND <-> cGND (NO)`; whether to use
> it is still open. On mk3 a USB cable also connects GND to the PC, and R9 connects the cable shield to
> cGND, so the PC can become a second meeting point. Never fit R8 (USB shell to GND) together with R9.

---

## Bill of Materials — key parts

mk3: [Docs/MK3_BOM_APPENDIX.xlsx](Docs/MK3_BOM_APPENDIX.xlsx), 52 fitted parts (parts added, and the mk2
parts that carry over). C1 and R8 are not fitted. mk2 as built: [Docs/MK2_BOM.xlsx](Docs/MK2_BOM.xlsx).

- **SFP+ cage + connector:** Samtec **SFPK-SL** — a kit that includes both the connector and the
  metal cage/shield (one part number). Order the plain `SFPK-SL` (not `-TR` reel) for one-offs.
  Hand-soldering it cost one mk2 board, so JLC should assemble it on mk3. JLC had none in stock on
  Dec 30, but takes pre-orders from 2 pieces.
- **SMA connectors:** 4× Würth **60312202111562** edge-launch (S1–S4). The ground-leg holes must
  sit **4.67 ± 0.05 mm** from the board edge; mk3 uses 4.57 mm on purpose, so JLC's routing tolerance
  can't stop them seating. Not on LCSC, DigiKey or Mouser; Newark sells them singly.
- **Regulator:** ST **LD29150DT33** 3.3 V LDO (U1).
- **Supply filter:** L1/L2 Murata DFE252012P-1R0M (1 µH, 3.2 A), C2/C3 0.1 µF. mk2 also has C1, 10 µF.
- **Added in mk3:** MCP2221A-I/SL (U2), SN74LVC07ADR (U3), USBLC6-2SC6 (U4), TYPE-C-31-M-12 (J2),
  2× C&K JS202011CQN (SW1, SW2), SS34 (D6), five 0805 LEDs, five test points.
- **Header:** Phoenix Contact 1755794 (8-pos, 5.08 mm, vertical THT).
- **SFP+ module:** chosen by the *optical* experiment, not the board. The board is an electrical
  break-out, so a standard **10GBASE-SR** is the cheap default for bring-up unless the setup needs
  a specific wavelength/optic. Confirm with the researcher.

---

## Repo contents

```
Docs/          datasheets, the original concept deck (PDF), MK2_BOM.xlsx, MK3_BOM_APPENDIX.xlsx
designs/       review PDFs for mk1/mk2, mk3_prospect.md (mk2 results, mk3 scope, decisions for Rob,
               10G test plan), mk3_changes.md (the mk2 problems and how mk3 fixes them)
Screenshots/   board renders and impedance-calculator screenshots
tools/         jlc_package.py — builds and checks the JLCPCB upload zip
               gerber_diff.py — compares two sets of Gerbers/drill files layer by layer
architecture.md  system-level architecture and deferred subsystems
```

The design sources live in `PCB_workdir/`, which is not tracked here:

```
PCB_workdir/
  mk3_KiCad/             the current design, in its own private git repo (SFPmodule-pcb);
                         open SFP_mk3.kicad_pro in KiCad 9
  mk2_KiCad_reference/   KiCad port of mk2, matched to the fabbed Gerbers (don't edit)
  mk2_Altium_reference/  original Altium mk2 project and its fab outputs (don't edit)
  archive/               old zips and step-by-step fab outputs
```

Build the JLCPCB zip with `python tools/jlc_package.py`. It packages mk3's `fab/` folder by default, so
re-export the Gerbers and drill file from KiCad first. It checks that drill and every Gerber layer are
present and from one run, the outline is closed, every drill hit is inside it, and the SMA holes sit at
mk3's target distance from the edge.

The SFPK footprint has a **corrected keepout**: the Samtec drawing (Rev J, "hatched area denotes
components and trace keep-out **except chassis ground**") permits cGND in the cage region, so the
keepout was edited to allow chassis-ground copper/traces there. Don't revert this.

---

## Design rules (JLCPCB 4-layer)

- Min clearance: 0.09 mm. On mk3 the copper pours keep 0.2 mm from pads and holes, and 0.127 mm from the 10G traces
- Min trace width: 0.09 mm (pairs run 0.108 mm; SMA fan-out 0.226 mm; mk3 low-speed tracks 0.2 mm;
  mk3 VCCT/VCCR 0.5 mm)
- Vias on mk3: 0.3 mm drill / 0.6 mm pad, except five 0.711 / 1.27 mm vias on GND and 3V3 left from mk2.
  All covered with solder mask. mk2 used 0.711 / 1.27 mm for signals and left its vias bare.
- Min annular ring: 0.15 mm (every via meets it)
- Copper-to-board-edge: 0.3 mm (waived at the edge-launch SMA pads)
- Order note: **impedance control ±10%** on the differential pairs

Run DRC against these before regenerating fab outputs. On Dec 30 mk3 has 0 unconnected nets, 0 clearance
hits and 0 schematic mismatches. The 111 hits left were reviewed and are acceptable: courtyard shapes from
the Altium footprints (40), cGND copper through the cage keepout (26), library mismatches (15), the SMA pads
at the board edge (12) plus one cGND track there, H1 pad shapes (8), and small silkscreen and thermal-relief
items (9). Details are in `notes/MK3_REVIEW_2026-12-30.md` in the board repo. Then
run `tools/jlc_package.py` before uploading.

---

## Open questions

These are grounding/architecture decisions that belong to the experiment, not the layout:

1. **SMA shells → GND or cGND?** The shell is the coaxial signal return and standard practice
   ties it to **signal GND** (continuous with the L2 reference). That is how mk2 and mk3 are drawn.
   Still to confirm against the experiment's grounding scheme.
2. **Where do GND and cGND meet?** Enclosure-only (board fully isolated, meet at the mounting
   screws/chassis) vs. a single on-board bond at MH5. Never bond at two points, and count the USB cable.
3. **USB-C shell → cGND or GND?** mk3 has it on cGND (R9 fitted, R8 empty).
4. **Cage keepout cGND pour** — confirm the "except chassis ground" interpretation matches intent.

The full list, with what the mk3 board does today, is in
[designs/mk3_prospect.md](designs/mk3_prospect.md).

---

## Roadmap

- **mk1** — carrier concept proven, fully routed, DRC-clean.
- **mk2** *(built)* — 10 Gb/s target; GCPW + stitching, two-ground architecture, cage/mount holes
  to chassis, impedance geometry locked, pairs length-matched. Fabbed Oct 2026; works at 1G;
  10G SR modules run end to end (Dec 17); 10G line-rate test pending.
- **mk3** *(current design)* — the mk2 fixes plus the scope Rob set on Dec 29: USB-C with an MCP2221A for
  module I²C, LASER and RATE switches, status LEDs. Routed at 100 × 84.75 mm. Reviewed Dec 30. Next: Rob's
  OK on the open choices, then order.
- **Later board** — CDR, laser driver, detector/TIA and TEC.

---

## Physics / SI notes

The design intent is fully first-principles: characteristic impedance from the telegrapher's
equations (`Z0 = sqrt(L/C)`), reflections from impedance discontinuities (`Γ = (Zl − Z0)/(Zl + Z0)`),
return current concentrating in the plane directly under the trace (loop-inductance minimization,
hence "don't split the reference"), differential/common-mode behavior and why intra-pair skew
matters, why vias/stubs hurt at high speed, and how stackup geometry (width, spacing, dielectric
height, Dk) sets impedance. GCPW + λ/20 stitching keeps the coplanar side-ground and the plane
return at one potential so no via-to-via segment resonates in-band.
