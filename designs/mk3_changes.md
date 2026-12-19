# SFP+ carrier: mk3 change list (known fixes)

Dec 18, 2026 · updated Dec 19 · fixes that don't depend on Rob's architecture decisions

Layout and schematic fixes, plus one in the fab flow. All numbers come from the mk2 fab outputs (Aug 28 run), the mk2 schematic and BOM, and the part datasheets. Items 5–7 turned up while porting mk2 to KiCad 9 and are checked against Altium's own outputs. The open architecture calls (SMA shell net, GND-to-cGND bond, trace geometry, deferred blocks) are listed in [mk3_prospect.md](mk3_prospect.md), not here.

| # | Fix | Change | Status |
| --- | --- | --- | --- |
| 1 | SMA edge and corner spike | Redraw the outline as a rectangle with the SMA edge at y = 109.750 | Dry run passes the checker |
| 2 | LDO output capacitance | C5 → 10 µF tantalum, C1 → no-fit | Scope a mk2 3.3 V rail first |
| 3 | JLC assembles the board | Clean up part parameters, add LCSC numbers, output BOM + CPL | BOM mapped below; needs item 6 first |
| 4 | Drill missing from the fab zip | `tools/jlc_package.py` builds and checks the zip | Done; checker now enforces the mk3 SMA target |
| 5 | GND via 0.010 mm from RX_LOS on L3 | Move the via or the L3 track to clear the 0.09 mm rule | In the fabbed mk2 boards; check one for a short |
| 6 | Board says L1/L2 are a 6.8 µH Würth part | Push the schematic's 1 µH Murata part to the board; fix the C1/C4 values | Fix before generating the JLC BOM |
| 7 | TX_DIS via 0.173 mm from the left edge | Move it in at least 0.13 mm | |

## 1. Board outline: SMA edge and corner spike

One outline edit fixes both: the SMA hole depth and the leftover spike.

**mk2 as built (Gerber/Excellon coordinates, mm):**

- SMA leg holes (8 × Ø1.39) all at y = 105.180. SMA pad ends at y = 109.850, so the footprint itself is right: holes 4.67 mm from the pad ends.
- Outline: x = 25.000 to 82.981, y = 25.000 to 110.090, plus a spike at the top-right corner: (82.9124, 110.090) → (83.0394, 109.963) → (82.9810, 109.9046).
- Holes to routed edge: 4.910 mm against Würth's 4.67 ± 0.05 mm. That 0.24 mm interference is why the SMAs wouldn't seat until the edge was filed.

**mk3:** the outline becomes the rectangle (25.000, 25.000) to (82.981, 109.750). Holes to edge: 4.570 mm. The board goes from 58.039 × 85.090 mm to 57.981 × 84.750 mm. Both spike segments sit above y = 109.750, so they're gone.

**Why 4.57 and not Würth's 4.67:** JLC's regular CNC routing tolerance is ±0.2 mm (±0.1 mm on the precision tier). An edge routed long stops the connector seating, which is a hard failure; an edge routed short only leaves a small gap at the launch, which is a soft one. With the 0.10 mm bias:

| Routing tier | Hole-to-edge range | Worst interference | Worst gap |
| --- | --- | --- | --- |
| Regular, ±0.2 mm | 4.37 to 4.77 mm | 0.10 mm (mk2 had 0.24) | 0.30 mm |
| Precision, ±0.1 mm | 4.47 to 4.67 mm | none | 0.20 mm |

Rob's mk2 board measured on nominal (3.350" designed, 3.350" measured), so the typical result is 4.57 mm: a 0.10 mm gap. If the precision tier is cheap at order time, take it.

**Side effects:**

- The SMA pads now run 0.10 mm past the edge, and the router trims their ends. Keep the copper-to-edge waiver on the SMA pads.
- Repour all polygons. Today the L2 (GND), L3 (3V3) and L4 (cGND) pours, and the top-layer ground islands between the SMAs, stop at y = 109.784, which is outside the new edge.
- Nothing else comes within 0.3 mm of the new edge on any copper or mask layer. The nearest other hole is a 0.3 mm via at (53.086, 105.791), 3.96 mm away.

**In Altium** (names as in recent versions; check them against the CAE machine's build): edit the outline lines on the mechanical layer that outputs the .GM file to the rectangle above, select them, run *Design » Board Shape » Define Board Shape from Selected Objects*, then *Tools » Polygon Pours » Repour All*. Run DRC and expect only the SMA-pad edge-clearance hits.

**Check:** `python tools/jlc_package.py` must report 4 outline segments and the SMA legs at 4.570 mm. Run on the mk2 files with only the outline redrawn, it already does: `0 FAIL, 0 WARN`.

## 2. LDO output capacitance

C1 is on the same node as C5, so changing C5 alone wouldn't fix the stability problem.

**The requirement:** in LD29150 datasheet Fig. 18 (stability vs. Co, VI 2.5–13 V, IO 10 mA–1.5 A), the stable region is Co ≥ about 1.5 µF with ESR from 1 Ω up to the top of the chart, about 11 Ω. Near 1.5 µF the floor rises to about 2 Ω. The chart's x-axis stops at about 12 µF.

**mk2 as built:** the 3V3 node at U1's output carries C5 and C1. Both are 10 µF X7R 1206 MLCCs (CC1206KKX7R8BB106 in `Docs/MK2_BOM.xlsx`), with ESR in milliohms, below the 1 Ω floor. C1 is the host-side bulk cap from the module vendor's reference circuit (1 µH series, 10 µF host side, 0.1 µF module side), on the 3V3 side of L1/L2. Not seen oscillating on hardware yet, but nobody has scoped the rail.

**Why a tantalum C5 alone fails:** with C1 in parallel, the tantalum's ESR zero, at 1/(2π·ESR·C5), is followed right away by a pole from C1. With equal caps those sit about 2× apart in frequency, so the phase boost peaks near 19°. The ESR zero only does its job if every bulk cap on the node has the ESR.

The 1 µH inductors don't help here either. At the loop's frequencies (kHz to a few hundred kHz) they are 0.06 to 0.6 Ω, so C2, C3 and the module's own internal capacitance also sit on the LDO output.

**mk3:**

- C5 → Kyocera AVX TAJA106K016RNJ: 10 µF, 16 V, tantalum, case A (3216-18, the same body as a 1206), ESR 3 Ω max at 100 kHz. LCSC C7171, a JLC basic part. Pin 1 = anode = 3V3. It also takes over as the host-side bulk cap; it's on the same 3V3 plane.
- C1 → no-fit. Delete it, or keep the footprint marked DNP as a fallback.
- C2, C3 (0.1 µF, module side) stay.

**Margin:** 3 Ω is a catalog maximum; typical parts sit lower, and tantalum ESR falls as it heats. The floor is 1 Ω. If the scope shows that's too tight, there are two options. A 10 µF MLCC with a 2.2 Ω resistor in series gives a fixed ESR, but needs one more part. A ceramic-stable LDO costs a footprint change, but no longer depends on the module's internal capacitance, which the board can't control. That LDO is the better answer for a product board.

**On mk2 boards now:** scope 3V3 at U1 pin 3 with an SR module running, AC-coupled. Toggle TX_DIS for a load step and look for sustained oscillation, or ringing that doesn't settle. If the rail rings: remove C1 and C5, then fit one TAJA106K016RNJ on C5's pads with its band (the anode) on pin 1, the 3V3 side.

**Schematic parameters to fix** (JLC's BOM is built from them):

- C5: Value = 10 uF, but Comment and Manufacturer Part Number = CC1206KRX7R8BB104, which is the 0.1 µF part, and the Digikey Description says 0.1 µF.
- C4: Value = 1 uF, Capacitance = 0.33 uF, and the descriptions say 100 nF. The MPN, 12065C105KAT2A, is the 1 µF part.
- The Altium BOM output folds C1–C5 into one line with a stray KEMET C1206C104K3RAC as manufacturer. That's why `MK2_BOM.xlsx` had to be fixed by hand.
- The board's own fields have drifted too: see item 6 in section 5.

## 3. JLC assembles the board

If JLC places J1, it might as well place everything. JLC needs two files: a BOM (Comment, Designator, Footprint, LCSC part number) and a CPL (Designator, Mid X, Mid Y, Layer, Rotation).

**In Altium:** make every part's Comment, Value and MPN agree (section 2). Add an `LCSC` parameter to each part, group the BOM by Comment + Footprint, and add a Pick and Place output to the OutJob. Check the tantalum's polarity in JLC's placement preview before paying.

| Designator | Part | LCSC | Notes |
| --- | --- | --- | --- |
| C5 | TAJA106K016RNJ, 10 µF tantalum | [C7171](https://jlcpcb.com/partdetail/KyoceraAVX-TAJA106K016RNJ/C7171) | JLC basic. New part (section 2) |
| C1 | no-fit | – | Section 2 |
| C2, C3 | 100 nF X7R 1206 | [C82601](https://jlcpcb.com/partdetail/YAGEO-CC1206KRX7R9BB104/C82601) | CC1206KRX7R8BB104 isn't on LCSC; C82601 is the 50 V version of the same part |
| C4 | 12065C105KAT2A, 1 µF X7R 1206 | [C597505](https://www.lcsc.com/product-detail/C597505.html) | |
| R1–R5 | RC1206FR-0710KL, 10 kΩ 1206 | [C132649](https://www.lcsc.com/product-detail/C132649.html) | |
| L1, L2 | DFE252012P-1R0M=P2, 1 µH 1008 | [C882955](https://www.lcsc.com/product-image/C882955.html) | Not the DFE252012**PD** variant. The mk2 board fields say Würth 744762368A (6.8 µH): fix first (section 5, item 6) |
| U1 | LD29150DT33R, DPAK | [C155674](https://lcsc.com/product-detail/Voltage-Regulators-Linear-Low-Drop-Out-LDO-Regulators_STMicroelectronics-LD29150DT33R_C155674.html) | |
| J1 | Samtec SFPK-SL, cage + connector kit | [C20691304](https://lcsc.com/product-detail/Edgeboard-Connectors_Samtec-SFPK-SL_C20691304.html) | Through-hole solder posts. LCSC had about 5 in stock; otherwise JLC global sourcing from DigiKey |
| S1–S4 | Würth 60312202111562 SMA | not on LCSC | Global sourcing, or solder them yourself after delivery (easy, and JLC handling of edge-launch parts is unverified) |
| H1 | Phoenix Contact 1755794 | not on LCSC | Global sourcing, or solder it yourself |

Part classes and stock come from search results on Dec 18, 2026. JLC's BOM matcher at upload has the final word. JLC reviews global-sourcing parts in 1–7 days, with a 9–15 day lead time; once paid they can't be cancelled, and they can't ship unassembled ([JLC help](https://jlcpcb.com/help/article/how-to-use-jlcpcb-global-sourcing-parts-service)).

## 4. Fab package

Done. `tools/jlc_package.py` puts the drill file in the zip, and as of this change it checks the SMA legs against the mk3 target of 4.57 ± 0.05 mm. To check against Würth's own figure instead: `--no-default-edge-holes --edge-hole "SMA=1.39,4.67,0.05"`.

Not a layout change, but still on the list: SMA connector savers on every board.

## 5. Found in the KiCad port

Porting mk2 to KiCad 9 (Dec 19) meant comparing the KiCad outputs against Altium's Aug 28 Gerbers layer by layer (`tools/gerber_diff.py`). Outline, drill, mask and paste match exactly, and copper matches to within 2.5 µm. The KiCad DRC turned up three problems that are in the fabbed mk2 boards. Each one is checked below against Altium's own Gerbers, drill file or DRC report.

### Item 5: GND via 0.010 mm from RX_LOS on L3

On L3 (Inner Layer 2, the 3V3 plane layer), the RX_LOS track runs along x = 37.663 from y = 66.585 to 74.780, 0.254 mm wide. A GND via at (38.100, 69.215) has a 0.6 mm pad on that layer. Edge to edge, that's 0.437 − 0.127 − 0.300 = 0.010 mm against the 0.09 mm rule. Altium's DRC flagged it in the 14:29 run ("0.01mm < 0.09mm"), and it was still there in the 16:28 board that went to fab.

If it shorted at fab, RX_LOS reads stuck low, which means "signal present", whatever the receiver sees. Data still passes, so a data test won't catch it.

**On mk2 boards now:** power a board with no module in the cage. RX_LOS (J1 pin 8) should sit at 3.3 V through R5. 0 V means it's shorted.

**mk3:** move the track or the via at least 0.08 mm apart; more if there's room. Run DRC and expect zero clearance hits other than the known waivers.

### Item 6: the board's L1/L2 part isn't the one in the schematic

- **Schematic and mk2 BOM:** Murata DFE252012P-1R0M=P2, 1 µH, 3.2 A, 42 mΩ, footprint FP-DFE252012C-IPC_B. mk2 was built with this part.
- **Board:** footprint WE-RFI_1008 (pads 0.9 × 2.2 mm at 2.1 mm centres), part field 744762368A. That's a Würth WE-RFI **6.8 µH, 165 mA, 2.8 Ω max** inductor. The part was changed in the schematic and never pushed to the board.

It hasn't bitten yet, because mk2's BOM was written by hand from the schematic. A JLC BOM generated from the board would order the Würth part. A 1 W module, the top of SFF-8431's lowest power level, draws about 300 mA from 3.3 V, so roughly 150 mA per rail. That's right at the Würth part's 165 mA rating, and 2.8 Ω drops 0.42 V at that current.

The capacitor values on the board are stale too. C1 and C4 both say CC1206KRX7R8BB104, the 0.1 µF part. The schematic has C1 as a 10 µF part (CC1206KKX7R8BB106) and C4 as a 1 µF part (12065C105KAT2A).

**mk3:** push the schematic to the board (Altium: *Design » Update PCB Document*; KiCad: *Update PCB from Schematic*) and check that L1/L2 come across as the Murata part. Choose the footprint on purpose. mk2 fitted the Murata part on the Würth land pattern, but check the pads against Murata's recommended land before keeping it. Before uploading, check that the generated BOM says DFE252012P / C882955 for L1/L2 and 1 µF for C4.

### Item 7: TX_DIS via 0.173 mm from the left edge

The via at (25.808, 77.343) has a 0.711 mm hole and a 1.27 mm pad on all four copper layers. The pad edge is 0.173 mm from the x = 25.000 edge; the hole edge is 0.452 mm in. With JLC's ±0.2 mm routing tolerance, the router can clip the pad ring. It can't reach the hole.

**mk3:** move the via at least 0.13 mm right (x ≥ 25.935), so the pad clears the 0.3 mm copper-to-edge rule, if the routing around it allows. Or use a smaller pad.

## Sources

- [LD29150 datasheet](https://www.st.com/resource/en/datasheet/ld29150.pdf), Fig. 18 (also `Docs/DPAK-3.3.pdf`)
- [Würth 60312202111562 datasheet](<../Docs/(SMA)Wurth_Elektronik-60312202111562-datasheetpdf.pdf>): PCB hole 1.39 ± 0.03 mm at 4.67 ± 0.05 mm from the PCB end
- SFP module reference circuit: `Docs/SFP-M2-T.pdf`, page 6
- [JLCPCB capabilities](https://jlcpcb.com/capabilities/pcb-capabilities): CNC routing ±0.2 mm regular, ±0.1 mm precision
- [TAJA106K016RNJ at JLCPCB](https://jlcpcb.com/partdetail/KyoceraAVX-TAJA106K016RNJ/C7171)
- Würth 744762368A (WE-RFI 1008, 6.8 µH ±5 %, 165 mA, 2.8 Ω max): distributor listing at [RS](https://uk.rs-online.com/web/p/surface-mount-inductors/8007797); confirm against Würth's datasheet
- Altium DRC report, Aug 28 14:29 run: the RX_LOS clearance hit (item 5)
