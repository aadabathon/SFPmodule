# SFP+ Carrier Board (mk2)

![mk2 board](Screenshots/mk2.png)

A 4-layer, 10 Gb/s SFP+ **interface/media board**. It holds an SFP+ module, powers it,
routes the module's two high-speed differential pairs (TD±, RD±) out to 4× SMA coax, and
breaks the low-speed control/I²C pins out to an 8-pin header. Built for a free-space optical
comms experiment (long-wavelength / QCL) where an external laser and detector sit on the
coax side and the host PC runs the bit-error test in software over its NIC/SFP.

mk1 and mk2 were designed in **Altium Designer**. mk3 is laid out in **KiCad 9**, starting from a port of mk2
that matches its fab files layer by layer. Fabbed at **JLCPCB** (4-layer), designed for **10 Gb/s**.

> **Status (Dec 2026):** mk2 fabbed (Oct 2026) and brought up on 2026-12-02. Clean output at
> **1G** with a 1000BASE-T copper module and a 1G ZX 1550 nm module. On 2026-12-17 a pair of
> **10GBASE-SR** modules ran board to board over fiber with a 456 MHz clock (0.91 Gb/s); clean
> ~600 mV differential output with 10G-class edges. **10G data is not yet tested.**
> Known mk2 issues: the SMA holes sit 0.010" too deep from the board edge (edge must be filed to
> seat the connectors), and the LDO output cap may be outside the regulator's stable ESR range.
> mk3's eight known fixes are done in the KiCad working copy (Dec 19); the list with measured results
> is in [designs/mk3_changes.md](designs/mk3_changes.md). Open decisions and the 10G test plan are in
> [designs/mk3_prospect.md](designs/mk3_prospect.md).

---

## What this board is (and isn't)

- **Is:** a passive carrier — power, high-speed pair break-out to SMA, control break-out to header.
- **Isn't:** a compute board. There is **deliberately no FPGA or MCU** on it. The host is the
  test master; the board just carries signals.

The CDR and the on-board laser driver / detector-TIA / TEC are **deferred to mk3 or later**
(gated on getting the laser/detector part numbers and any reference design).

---

## Key specs

| Item | Value |
|---|---|
| Layers | 4 (Signal / GND / 3V3 / cGND) |
| Line rate | 10 Gb/s design; verified at 1.25 Gb/s so far (10G SR modules run; 10G data untested) |
| Differential impedance | 100 Ω (SFP+ standard) |
| Differential pairs (DC100) | coplanar, 0.108 mm width / 0.127 mm gap on L1 over L2 GND |
| Single-ended fan-out to SMA (SC50) | coplanar, 0.226 mm width (deliberately ~47 Ω, return loss within tolerance) |
| Top prepreg (L1→L2) | 0.2104 mm, 7628 glass, Dk ≈ 4.4 |
| Core (L2→L3) | 1.065 mm, Dk ≈ 4.6 |
| Solder mask model | 0.03048 mm in-gap coating, Dk 3.8 |
| Intra-pair skew | matched < 3 mil (0.076 mm) |
| Fab target | JLCPCB, controlled impedance ±10% |

---

## Stackup

```
L1  Signal   — high-speed pairs (GCPW) + low-speed control routing
L2  GND      — signal reference plane (kept solid & unbroken under the pairs)
L3  3V3      — power distribution
L4  cGND     — chassis / shield ground (isolated from signal GND)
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
  RX_LOS, MOD_ABS`, with 10 kΩ pull-ups (R1–R5) per SFF-8431. Low-speed, routed on L1/inner as needed.

---

## Power

**Vin** comes in on the header and is regulated to **3.3 V** by **U1, ST LD29150DT33** (LDO;
C4 1 µF input, C5 10 µF output). The 3.3 V rail is split through a **pi-filter** (L1/L2 series
inductors, C1 bulk, C2/C3 bypass) into the module's **VccT** and **VccR** to isolate TX-side
supply noise from the RX side.

> The LD29150 datasheet (Fig. 18) wants roughly 1 Ω or more of output-cap ESR for stability;
> mk2's C5 and C1 (both on the LDO output) are X7R MLCCs with milliohm ESR. Not yet seen to
> oscillate on hardware — check the 3.3 V rail on a scope. mk3 fix, done in KiCad: C5 → tantalum,
> C1 no-fit (see [designs/mk3_changes.md](designs/mk3_changes.md)).

---

## Grounding architecture (two ground systems)

This is the core of the design and the thing to understand before modifying anything.

- **GND (signal ground)** — the L2 plane. The return reference for the high-speed pairs. Kept
  **solid and unbroken** under both pairs.
- **cGND (chassis ground)** — a separate net on L4. Bonds the **SFP cage shield**, the **SMA
  bodies** (see open questions), and the **mounting holes** to the enclosure. Isolated from GND
  on the board so chassis/shield noise stays off the signal reference.

Via net topology (net assignment decides what each via connects vs. skips via auto anti-pad):

| Via type | Net | Connects | Skips (anti-pad) |
|---|---|---|---|
| GCPW stitch | GND | L1 + L2 | L3 (3V3), L4 (cGND) |
| cGND shield / mount | cGND | L1 + L4 | L2 (GND), L3 (3V3) |
| 3V3 delivery | 3V3 | L3 | L2, L4 |

The SFP cage grounds through its own **through-hole SHIELD pins** into the L4 cGND pour — no
separate stitching vias needed for the cage. Mounting holes are plated through-pads (3.26 mm,
4-40 clearance), solder-mask-opened for metal-to-metal screw contact to the enclosure.

> **Single-point rule:** GND and cGND must meet at exactly one point (no ground loop). mk2 has
> two optional through-hole bond points near the cage; which one (if any) to use is still open.

---

## Bill of Materials — key parts

Full mk2 BOM: [Docs/MK2_BOM.xlsx](Docs/MK2_BOM.xlsx). For mk3, see the appendix:
[Docs/MK3_BOM_APPENDIX.xlsx](Docs/MK3_BOM_APPENDIX.xlsx) (parts added, and the mk2 parts that carry over).

- **SFP+ cage + connector:** Samtec **SFPK-SL** — a kit that includes both the connector and the
  metal cage/shield (one part number). Order the plain `SFPK-SL` (not `-TR` reel) for one-offs.
  Hand-soldering it cost one mk2 board; have JLC assemble it on mk3.
- **SMA connectors:** 4× Würth **60312202111562** edge-launch (S1–S4). The ground-leg holes must
  sit **4.67 ± 0.05 mm** from the board edge.
- **Regulator:** ST **LD29150DT33** 3.3 V LDO (U1).
- **Pi-filter:** L1/L2 Murata DFE252012P-1R0M (1 µH, 3.2 A), C1 10 µF, C2/C3 0.1 µF.
- **Header:** Phoenix Contact 1755794 (8-pos, 5.08 mm, vertical THT).
- **SFP+ module:** chosen by the *optical* experiment, not the board. The board is an electrical
  break-out, so a standard **10GBASE-SR** is the cheap default for bring-up unless the setup needs
  a specific wavelength/optic. Confirm with the researcher.

---

## Repo contents

```
Docs/          datasheets, the original concept deck (PDF), MK2_BOM.xlsx
designs/       review PDFs for mk1/mk2, mk3_prospect.md (mk2 results, mk3 fixes, 10G test plan),
               mk3_changes.md (exact mk3 fix list)
Screenshots/   board renders and impedance-calculator screenshots
tools/         jlc_package.py — builds and checks the JLCPCB upload zip
               gerber_diff.py — compares two sets of Gerbers/drill files layer by layer
architecture.md  system-level architecture and deferred subsystems
```

The design sources live in `PCB_workdir/`, which is not tracked: the Altium mk2 project and its fab
outputs, the KiCad 9 port of mk2, and the KiCad mk3 working copy (with its own local git history).
Build the
JLCPCB zip with `python tools/jlc_package.py` — it checks that drill and every Gerber layer are
present and from one run, the outline is closed, every drill hit is inside it, and the SMA holes
sit at their datasheet distance from the edge.

The SFPK footprint has a **corrected keepout**: the Samtec drawing (Rev J, "hatched area denotes
components and trace keep-out **except chassis ground**") permits cGND in the cage region, so the
keepout was edited to allow chassis-ground copper/traces there. Don't revert this.

---

## Design rules (JLCPCB 4-layer)

- Min clearance: 0.09 mm
- Min trace width: 0.09 mm (pairs run 0.108 mm; SMA fan-out 0.226 mm)
- Vias: GND stitching 0.3 mm drill / 0.6 mm pad; signal 0.711 mm drill / 1.27 mm pad
- Min annular ring: 0.15 mm (every via meets it)
- Copper-to-board-edge: 0.3 mm (waived at the edge-launch SMA pads)
- Order note: **impedance control ±10%** on the differential pairs

Run DRC against these before regenerating fab outputs. Every hit left on the KiCad mk3 board is a
known one: mask bridges at the untented vias (as built on mk2), the waived cGND tracks through the
cage keepout, Altium courtyard shapes, cosmetic silkscreen, and the edge-launch SMA pads at the
board edge. Then run `tools/jlc_package.py` before uploading.

---

## Open questions

These are grounding/architecture decisions that belong to the experiment, not the layout:

1. **SMA shells → GND or cGND?** The shell is the coaxial signal return and standard practice
   ties it to **signal GND** (continuous with the L2 reference). Current schematic has them on
   cGND — revisit. Depends on the experiment's grounding scheme.
2. **Where do GND and cGND meet?** Enclosure-only (board fully isolated, meet at the mounting
   screws/chassis) vs. a single on-board bond near the cage. Never bond at two points.
3. **Cage keepout cGND pour** — confirm the "except chassis ground" interpretation matches intent.

The full list for mk3, including which deferred blocks to add, is in
[designs/mk3_prospect.md](designs/mk3_prospect.md).

---

## Roadmap

- **mk1** — carrier concept proven, fully routed, DRC-clean.
- **mk2** *(this)* — 10 Gb/s target; GCPW + stitching, two-ground architecture, cage/mount holes
  to chassis, impedance geometry locked, pairs length-matched. Fabbed Oct 2026; works at 1G;
  10G SR modules run end to end (Dec 17); 10G line-rate test pending.
- **mk3** — mk2 fixes (SMA edge, JLC-assembled SFP connector, LDO output cap; all done in KiCad,
  Dec 19) plus a USB-C port with an MCP2221A for module I²C, switches for TX_DIS and Rate Select,
  and status LEDs (Rob, Dec 29; schematic drafted, layout not started). CDR, laser driver,
  detector/TIA and TEC wait for a later board.

---

## Physics / SI notes

The design intent is fully first-principles: characteristic impedance from the telegrapher's
equations (`Z0 = sqrt(L/C)`), reflections from impedance discontinuities (`Γ = (Zl − Z0)/(Zl + Z0)`),
return current concentrating in the plane directly under the trace (loop-inductance minimization,
hence "don't split the reference"), differential/common-mode behavior and why intra-pair skew
matters, why vias/stubs hurt at high speed, and how stackup geometry (width, spacing, dielectric
height, Dk) sets impedance. GCPW + λ/20 stitching keeps the coplanar side-ground and the plane
return at one potential so no via-to-via segment resonates in-band.
