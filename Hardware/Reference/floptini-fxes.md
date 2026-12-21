\# Floptini — Electrical Design Review and Implementation Notes



\*\*Project:\*\* USB-to-Shugart minidrive floppy interface (Raspberry Pi Zero 2W HAT)  

\*\*Repository (stated):\*\* https://github.com/lynchaj/floptini  

\*\*Review date:\*\* 21 December 2026  

\*\*Design tools:\*\* KiCad 10  

\*\*Reviewed sources:\*\* `floptini.zip` (KiCad schematic/PCB, pin-out ODS, SA400L OEM manual, README). The GitHub repo was not retrievable as a populated public tree during review; the zip is the design of record unless a later schematic exists on GitHub.



This document is a \*\*distilled, implementation-oriented capture\*\* of a long design-review conversation. It is \*\*not\*\* a verbatim chat log. It is written so you can implement rev 1 without re-reading the thread. Where the spreadsheet and the schematic disagree, \*\*the PCB/schematic nets are treated as truth\*\*.



\---



\## 1. Purpose and scope of this review



You asked for a review of electrical assumptions and whether the approach can perform its intended function. The board is early-stage; many details are TBD. The first software step is Debian Linux 13 on the Pi Zero 2W with a userspace application to exercise the drive (drive select, motor, head motion, TRK00, INDEX, WPT). Later goals: FM and/or MFM sector read/write, decode, and error checking.



\*\*Review verdict in one paragraph\*\*



Pi Zero 2W + TTL HAT is an \*\*appropriate first board\*\* for mechanical bring-up (select, motor, step, TRK00, INDEX, WPT). The 34-pin is signals-only; the drive has its own PSU; the HAT + Pi are powered from a 9 V unregulated 2 A wall adapter through a 7805. That power split is correct. The current schematic \*\*cannot write\*\* (`/WGATE` is electrically stuck inactive) and has a \*\*GPIO24 dual-drive short\*\*. Linux userspace will \*\*not\*\* meet 1–2 µs MFM bit-cell timing; that is a later DMA / RT / coprocessor problem, not a reason to block rev 1. Agreed chip-family direction: 74LS06 open-collector for slow control (dropping bank `/OE` on GPIO7/GPIO8), 74LVC1G14 @ 3.3 V for `/RDATA`, and a \*\*different\*\* 5 V-friendly fast gate for `/WDATA` (not a 3.3 V LVC fighting 5 V pull-ups).



\---



\## 2. Intended function (as stated)



\### 2.1 Hardware role



\- Raspberry Pi Zero 2W plugs into a custom circuit board (40-pin header, HAT-like).

\- The board presents a 34-pin Shugart-style IDC to a physical minidrive.

\- \*\*HAT + Pi\*\* powered by an \*\*external wall adapter\*\*.

\- \*\*Floppy drive\*\* powered by a \*\*separate supply\*\*. The 34-pin carries \*\*control and data signals only\*\*. There is no intent to feed +5 V or +12 V to the drive from this board.



\### 2.2 Software role (v1, then later)



| Phase | OS / app | Functions |

|---|---|---|

| v1 | Debian 13 (Trixie), userspace (`libgpiod` / Python `gpiod` is enough) | Drive select, motor on, DIR/STEP, read TRK00, INDEX, WPT, READY/DSKCHG |

| Later | Same Pi; DMA or extra MCU likely required | FM/MFM sector read/write, decode, CRC/ECC |



USB: the Zero’s OTG data port is available as a gadget later (`dwc2` / `libcomposite`). v1 can be headless Wi-Fi/SSH. Do not USB-power the Pi while the 7805 also feeds GPIO 5 V (see JP1).



\### 2.3 Drive type (still to lock)



The zip includes the \*\*SA400L OEM manual\*\* (5.25" Shugart minifloppy: \*\*+12 V motor + +5 V logic\*\* on a \*\*separate 4-pin\*\*, not the 34-pin). IBM PC 5.25"/3.5" pin names differ (`/DENSEL` pin 2, `/DSKCHG` pin 34, MOTEA/MOTEB, etc.). The ODS already lists dual names. \*\*Pick a dialect for rev 1\*\* (true SA400L vs PC 3.5" vs jumpered both). The interface board does not care electrically as long as you do not expect drive power on J4.



\---



\## 3. What was in the zip (design of record)



| File | Role |

|---|---|

| `floptini.kicad\_sch` / `floptini-sch.pdf` | Schematic |

| `floptini.kicad\_pcb` / `floptini-pcb.pdf` | PCB |

| `floptini.kicad\_pro`, `.kicad\_prl` | KiCad project |

| `rpi-2-shugart-pin-out.ods` | Intended GPIO ↔ Shugart map (disagrees with schematic in places) |

| `SA400L OEM Manual.pdf` | Target minifloppy mechanics/power |

| `ReadMe.md` | Hardware-folder note only (\~350 bytes): files changing often; 3D model credit. \*\*No BOM, no software, no architecture write-up.\*\* |

| `Pi-Port.kicad\_mod` / `.kicad\_sym` | Custom 40-pin Pi connector |

| `floptini.png`, `raspberry-pi-zero-5.png` | 3D / photo |



GitHub `https://github.com/lynchaj/floptini` was not populated/publicly retrievable during review. If GitHub now has a \*\*newer schematic\*\*, treat that as truth and re-diff this document.



\---



\## 4. Current schematic (as drawn — before agreed changes)



This is what the KiCad schematic actually implements today.



\### 4.1 Major parts



| Ref | Part | Function |

|---|---|---|

| J1 | Barrel jack | Wall adapter in |

| D1 | 1N5819 Schottky | Reverse-polarity protection |

| U1 | LM7805CT TO-220 | 5 V (`VCC`) for HAT \*\*and\*\* Pi header pins 2 and 4 |

| C3, C7 | 10 µF polarized | Bulk (too light for a Pi; add 100 µF) |

| C4, C5, C6, C9, C10, C11 | 0.1 µF | Decoupling (place next to each LS VCC pin) |

| J3 | 40-pin Pi-Port | Raspberry Pi Zero 2W |

| J4 | 2×17 odd/even | 34-pin floppy |

| U2 | 74LS540 | Inverting 3-state octal, \*\*host → drive\*\* control |

| U6 | 74LS540 | Inverting 3-state octal, mixed (includes WDATA, SIDE1, intended WGATE) |

| U5 | 74LS07 | Hex OC non-inverting; 5 V → 3.3 V receive path |

| RN1, RN2 | 1 kΩ × 8 to `VCC` (5 V) | Shugart bus pull-ups (host-driven / OC nets) |

| RN3 | 1 kΩ × 8 to `VDD` (3.3 V) | Pi-side pull-ups on LS07 OC outputs |

| Q1 | 2N3904 | GPIO27 → OC on `/DS3-RDY` (pin 6) |

| Q2 | 2N3904 | GPIO19 → activity LED |

| D2, D4 | LEDs | Status (with 470 Ω R4, R6) |

| R7, R10 | 10 kΩ | Base resistors (Q1/Q2 area) |



`VDD` (3.3 V) comes \*\*from the Pi\*\* (J3 pin 1). `VCC` (5 V) is generated on the HAT and is \*\*hard-wired\*\* to J3 pins 2 and 4.



\### 4.2 Buffering concept (current)



\- \*\*Host → drive (control):\*\* 74LS540 U2, inverting, 3-state. `/OE` = \*\*GPIO7\*\*. GPIO high ⇒ Shugart line low (because of invert). 1 kΩ pull-ups to 5 V.

\- \*\*Host → drive (data/side/WGATE):\*\* same idea on U6.

\- \*\*Drive → host (INDEX, TRK00, WPT, RDATA, RDY):\*\* floppy 5 V → LS540 invert → 74LS07 open-collector → GPIO with 1 kΩ to \*\*3.3 V\*\* (RN3). Pi GPIOs never see 5 V on those nets. \*\*This clamp is correct.\*\*

\- \*\*Pin 6 `/DS3`/`READY` extra driver:\*\* GPIO27 → 10 kΩ → 2N3904 OC onto the bus.



Boot default with LS540 `/OE` pulled inactive is conceptually safe: bus sits high-Z + pull-ups. \*\*U6 is not safe for writes\*\* (see bugs).



\### 4.3 Intended GPIO map (from `rpi-2-shugart-pin-out.ods`)



Shugart even pins; odd 1–33 = GND.



| Shugart pin | Signal (dual names) | Dir (from Pi) | Header pin | BCM GPIO | Rationale in ODS |

|---|---|---|---|---|---|

| 2 | `/DENSEL` or `/HEAD\_LOAD` | Out | 7 | GPIO 4 | Density or head-load |

| 4 | `/INUSE` or `/HEAD\_LOAD` | Out | 11 | GPIO 17 | Activity / head-load |

| 6 | `/DS3` or `/READY` | Out/In | 13 | \*\*GPIO 27\*\* | DS4 (Shugart) or Ready |

| 8 | `/INDEX` | In | 15 | GPIO 22 | Index hole, interrupt |

| 10 | `/DS0` or `/MOTEA` | Out | 16 | GPIO 23 | Drive select 1 / Motor A |

| 12 | `/DS1` or `/DRVSB` | Out | 18 | \*\*GPIO 24\*\* | Drive select 2 / DRVSB |

| 14 | `/DS2` or `/DRVSA` | Out | 22 | GPIO 25 | Drive select 3 / DRVSA |

| 16 | `/MTRON` or `/MOTEB` | Out | 29 | GPIO 5 | Motor |

| 18 | `/DIR` | Out | 31 | GPIO 6 | Stepper direction |

| 20 | `/STEP` | Out | 32 | GPIO 12 | PWM0 — jitter-free step |

| 22 | `/WDATA` | Out | 19 | GPIO 10 | SPI0 MOSI / DMA write flux |

| 24 | `/WGATE` | Out | 36 | GPIO 16 | Write gate (must idle inactive) |

| 26 | `/TRK00` | In | 37 | GPIO 26 | Track 0 sensor |

| 28 | `/WPT` | In | 38 | GPIO 20 | Write protect |

| 30 | `/RDATA` | In | 12 | GPIO 18 | PCM CLK / DMA read flux |

| 32 | `/SIDE1` (`/HDSEL`) | Out | 40 | GPIO 21 | Head select |

| 34 | `/RDY` or `/DSKCHG` | In | 33 | GPIO 13 | Ready / disk change |



Net names on the schematic include: `GPIO-4` … `GPIO-27`, `\~{DIR}`, `\~{DS0}`, `\~{DS1}`, `\~{DS2}`, `\~{DS3-RDY}`, `\~{HDL-DS}`, `\~{INDEX}`, `\~{INU-HDL}`, `\~{MTRON}`, `\~{RDATA}`, `\~{RDY-DC}`, `\~{SIDE1}`, `\~{STEP}`, `\~{TRK00}`, `\~{WDATA}`, `\~{WGATE}`, `\~{WPT}`.



\*\*ODS ≠ schematic\*\* in several places (WGATE vs U6 `/OE`, GPIO24 vs U5 6Y). Always netlist from KiCad, not the ODS.



\### 4.4 Pins still free on the 40-pin (current board)



Used: GPIO 4, 5, 6, 7, 10, 12, 13, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27.



Unconnected (good to leave alone unless you have a reason):



| Header | BCM | Notes |

|---|---|---|

| 3 | GPIO 2 | I2C1 SDA + 1.8 kΩ on Pi |

| 5 | GPIO 3 | I2C1 SCL + 1.8 kΩ on Pi |

| 8 | GPIO 14 | UART0 TX — keep for console |

| 10 | GPIO 15 | UART0 RX |

| 21 | GPIO 9 | SPI0 MISO — keep for later |

| 23 | GPIO 11 | SPI0 SCLK |

| 24 | GPIO 8 | SPI0 CE0 — \*\*was recommended for U6 `/OE` when keeping LS540\*\* |

| 27, 28 | GPIO 0, 1 | HAT ID EEPROM — leave |



BCM2710 default pad pulls (before Linux): \*\*GPIO 0–8 pull-up\*\*, \*\*GPIO 9–27 pull-down\*\*. This matters once you drop `/OE` and use LS06 (see §8 and §11.1).



\---



\## 5. Approach verdict (electrical)



| Assumption | Verdict |

|---|---|

| Pi 3.3 V GPIO can drive 74LS inputs | \*\*Yes.\*\* LS VIH = 2.0 V. Noise margin thinner than HCT, but works. HCT/AHCT is nicer if you redesign. |

| 5 V bus must not hit Pi pins | \*\*Yes on the receive path\*\* (LS07 OC + 1 kΩ to 3.3 V). Keep this rule for any new receive path (LVC @ 3.3 V is even better). |

| 1 kΩ pull-ups on Shugart bus | \*\*OK for one drive, short cable.\*\* Drive OC can sink 5 mA. Heavy if you daisy-chain. |

| LS07 OC + 1 kΩ to 3.3 V as level shift | \*\*Valid classic trick\*\* for INDEX/TRK00/WPT. Rise \~50 ns+. \*\*Marginal for RDATA flux.\*\* |

| GPIO12 PWM STEP, GPIO10 SPI MOSI WDATA, GPIO18 PCM RDATA | \*\*Good DMA pin choices.\*\* Keep them. |

| 74LS540 totem-pole onto an OC Shugart bus | \*\*Works for one drive, not spec-correct.\*\* HIGH is \~3.4 V fighting 1 kΩ to 5 V. Prefer OC (LS06) for control. |

| SA400L on this cable | \*\*Signals yes, power no.\*\* +12 V / +5 V must come from the drive brick. |

| Powering Pi from 7805 via GPIO 2/4 | \*\*Valid HAT pattern if that is the only 5 V source.\*\* USB VBUS on the Zero is the same rail → \*\*JP1 required.\*\* |

| Debian 13 userspace for motor/seek/sensors | \*\*Yes.\*\* |

| Debian 13 userspace for 2 µs MFM cells | \*\*No.\*\* Jitter is tens–hundreds of µs. DMA, PREEMPT\_RT, kernel helper, or RP2040 later. |



\*\*BCM\*\* in this document means \*\*Broadcom\*\* (the SoC vendor) and \*\*BCM GPIO numbering\*\* (GPIO 0–27 as used by the kernel / `libgpiod`), not physical header pin numbers.



\---



\## 6. Blocking schematic bugs (fix before fab)



\### 6.1 `/WGATE` can never go active (writes impossible)



\*\*On U6 (74LS540):\*\* `/OE1`, `/OE2`, \*\*and A2\*\* (the WGATE input) are all tied to \*\*GPIO16\*\*.



\- Enable the chip (GPIO16 = 0) → A2 is 0 → inverted Y2 `/WGATE` is \*\*high\*\* (inactive).

\- Disable the chip (GPIO16 = 1) → outputs high-Z → 1 kΩ pull-up still holds `/WGATE` \*\*high\*\*.



There is \*\*no GPIO state\*\* that drives `/WGATE` low. v1 mechanics-only can live with this; any write test cannot.



\*\*Fix (agreed direction with LS06):\*\* give `/WGATE` its own LS06 inverter driven \*\*only\*\* by GPIO16. Do not tie it to any `/OE`. 1 kΩ to 5 V on the cable. GPIO16 pulled \*\*down\*\* so at reset the LS06 input is low → OC off → `/WGATE` high (inactive). LS06 \*\*inverts\*\*: GPIO \*\*high\*\* = `/WGATE` low = write enabled. Document that.



Earlier LS540-preserving recommendation (superseded if you go all-LS06): move U6 `/OE1`/`/OE2` to \*\*GPIO8\*\* (header 24), leave GPIO16 as WGATE only. GPIO8 is in the BCM pull-\*\*up\*\* group (same as GPIO7 / U2 `/OE`), so both octals power up disabled. That path is obsolete if you drop 3-state chips.



\### 6.2 GPIO24 is driven from two chips (short)



\- Spreadsheet: GPIO24 = `/DS1` (U2 path).

\- Schematic also ties GPIO24 to \*\*U5 6Y\*\* (LS07) from `/DS3-RDY`.



That is a fight whenever both chips are enabled. \*\*GPIO27\*\* remains the ODS assignment for `/DS3-RDY` and Q1 still uses GPIO27.



\*\*Fix (agreed):\*\* GPIO24 = `/DS1` \*\*only\*\*. GPIO27 = `/DS3-RDY`. One driver on pin 6 (Q1 \*\*or\*\* one LS06 gate, \*\*not both\*\*).



\### 6.3 Spreadsheet vs schematic



Treat \*\*PCB nets\*\* as truth. Re-export a pin table from KiCad after edits. Examples of drift already seen: GPIO16 used as U6 `/OE` \*\*and\*\* WGATE; receive path slower/inverted vs “RDATA on GPIO18” intent.



\### 6.4 U6 used as split in/out chip



Electrically legal (A-side in, Y-side out) but one `/OE` kills \*\*all\*\* eight outputs. You cannot float WDATA/SIDE1 independently of the receive path. Going to per-gate LS06 removes this issue.



\---



\## 7. Power architecture (agreed)



\### 7.1 Split (keep this)



```

Wall adapter 9 VDC unregulated 2 A

&#x20;   → J1 barrel

&#x20;   → D1 1N5819

&#x20;   → U1 7805

&#x20;   → VCC (5 V)  →  74LSxx, RN1, RN2, LEDs, etc.     \[always on when barrel is live]

&#x20;        │

&#x20;       JP1  2-pin shunt   ← ADD THIS

&#x20;        │

&#x20;     VCC\_PI  →  J3 pin 2 and J3 pin 4 only          \[Pi 5 V rail]



Floppy drive  →  its own +5 V / +12 V brick

34-pin J4     →  signals + GND only

```



3.3 V (`VDD`) always comes from the Pi. Do \*\*not\*\* jumper `VDD` or GND.



\### 7.2 JP1 — prevent dual 5 V sources



On a Zero 2W the \*\*same 5 V net\*\* is:



| Source | Path |

|---|---|

| Barrel → 7805 → J3 pins 2/4 | Intended |

| Pi \*\*PWR\*\* micro-USB | Parallel 5 V |

| Pi \*\*USB data/OTG\*\* VBUS | Parallel 5 V |



Two supplies fight. The 7805 can also \*\*back-feed 5 V into a PC USB port\*\*.



\*\*KiCad change (HAT only — no Pi mods):\*\*



1\. Create net `VCC\_PI`.

2\. Move \*\*only\*\* J3 pads 2 and 4 from `VCC` to `VCC\_PI`.

3\. Add `JP1`, 1×2 2.54 mm header (shunt ≥ 1 A). Pin 1 = `VCC`, pin 2 = `VCC\_PI`.

4\. Place next to J3 pins 2/4; fat-enough trace (Pi can draw \~0.3–0.6 A).

5\. Silk, e.g.:

&#x20;  - `JP1 HAT→Pi 5V`

&#x20;  - `ON = barrel powers Pi (do not USB-power)`

&#x20;  - `OFF = USB powers Pi (barrel still required for HAT)`



\*\*You do not unplug the Pi from the 40-pin.\*\* You only break the 5 V stitch. Ground, 3.3 V, and all GPIOs stay mated.



| Goal | JP1 | Barrel | Pi USB |

|---|---|---|---|

| Normal: Debian, Wi-Fi/SSH, exercise drive | \*\*ON\*\* | Yes | Unplugged, or \*\*data-only\*\* cable (VBUS open) |

| USB gadget / serial from a PC | \*\*OFF\*\* | Yes (HAT logic still needs 5 V) | Normal cable; PC powers the Pi |

| \*\*Never\*\* | ON | Yes | Normal cable to a PC |



If you want gadget \*\*and\*\* JP1 ON: use a USB data-only cable / VBUS blocker.



Do \*\*not\*\* put JP1 in the 7805 output before the LS chips. Opening that kills the interface whenever you USB-power the Pi.



\### 7.3 9 V unregulated 2 A — current is fine; voltage and heat are not



A cheap “9 VDC 2 A unregulated” brick is usually specified \*\*at 2 A\*\*. At Pi load (\~0.5 A) output is often \*\*11–14 V\*\*. No-load can be higher.



After D1 (\~0.3–0.4 V) the 7805 still sees that. Zero 2W + Wi-Fi + TTL is typically \*\*0.35–0.6 A on 5 V\*\*, not 2 A.



Approximate U1 dissipation `(Vin − 5) × I`:



| Voltage at 7805 input | 0.4 A typical | 0.6 A busy Wi-Fi |

|---|---|---|

| 9 V (rated, heavy load) | 1.6 W | 2.4 W |

| 11 V (common at 0.5 A) | 2.4 W | 3.6 W |

| 13 V (light load / cheap wart) | 3.2 W | 4.8 W |



Bare TO-220 7805 in free air is unhappy above \~1.5–2 W. \*\*Heatsink U1\*\* (or a 7805-pin-compatible buck). 9 V \*regulated\* would run cooler.



Other power notes:



\- \*\*1N5819 is 1 A.\*\* Fine for this load. The 2 A adapter is not the limit.

\- Measure the wart \*\*open-circuit and with Pi booted\*\*. If 7805 Vin > \~11 V under load, heatsink is not optional.

\- Unregulated ripple: 7805 PSRR + \*\*100 µF on `VCC` after the 7805\*\* (near J3) is adequate. Keep the existing 10 µF + 0.1 µF.

\- Silk \*\*center-positive\*\* (or actual jack polarity). D1 already covers reverse.

\- Optional later: replace 7805 with a small switcher if thermals annoy you.



\### 7.4 Drive PSU (separate, as intended)



\- SA400/SA400L: \*\*+12 V \~0.9–1.2 A + +5 V \~0.5 A\*\* on the 4-pin.  

\- 3.5" 720K/1.44: usually \*\*+5 V only\*\*.  

\- \*\*Common GND is mandatory.\*\* The 34-pin odd pins are GND and will bond the two bricks \*\*once the ribbon is plugged in\*\*. Do not hot-plug the 34-pin with both supplies on if you can avoid it. Optional: 2-pin GND test point between HAT GND and drive PSU GND.

\- \*\*Power order:\*\* HAT first, then ribbon, then drive PSU. \*\*Off in reverse.\*\* Host 1 kΩ pull-ups (RN1/RN2) go to `VCC`; a live drive + dead HAT can leak 5 V into an unpowered 7805/Pi rail.



\### 7.5 USB gadget vs power (later)



Use the Zero \*\*USB data\*\* micro-B as gadget. Do not also feed VBUS if JP1 is ON. `g\_ether` or ACM is enough until you choose mass-storage, Greaseweazle-like flux, or UFI USB floppy.



\---



\## 8. 74LS540 → 74LS06 (agreed for most control)



\### 8.1 Why change



| 74LS540 | 74LS06 |

|---|---|

| Inverting, 3-state, \*\*totem-pole\*\* | Inverting \*\*open-collector\*\* (40 mA, 30 V) |

| `/OE` can mute a whole bank (GPIO7, GPIO8) | \*\*No `/OE`\*\* — each gate always live |

| HIGH \~3.4 V into a 5 V OC bus | HIGH = open; 1 kΩ to 5 V makes HIGH — \*\*Shugart-correct\*\* |

| Fast falling \*\*and\*\* rising | Fast fall; \*\*slow rise\*\* (RC with pull-up) |



\*\*You gain:\*\* true wired-OR, idle-high if GPIOs sit so OC is off, safer `/WGATE` at reset, drop U2/U6 3-state enable pins.



\*\*You lose:\*\* GPIO7 and GPIO8 as bank enables. An unprogrammed Pi (GPIOs = inputs) + \*\*floating LS06 inputs\*\* will randomly assert `/STEP` / `/MTRON` / `/WGATE`. You \*\*must\*\* add input pull-downs (see §11.1).



\*\*You do not gain:\*\* FM/MFM timing margin. 74LS tPD (\~10–20 ns) is negligible next to Linux jitter and 1 kΩ OC rise times.



\### 8.2 Timing reality (why LS06 is not a speed upgrade)



| Layer | Timescale |

|---|---|

| DD MFM bit cell | 2 µs (flux 2 µs / 4 µs) |

| HD MFM bit cell | 1 µs |

| Drive RDATA pulse | often \~200–1000 ns |

| 74LS tPD | \~10–20 ns (irrelevant) |

| 1 kΩ OC + cable C | \*\*50–200 ns rise\*\* — \*\*this\*\* eats pulse width |

| Linux userspace | tens–hundreds of µs — cannot bit-bang MFM |

| Pi DMA on GPIO18/10/12 | \~0.1–1 µs, jittery — possible for \*digital\* FM/MFM; weak for raw flux |



Open-collector \*\*falling\*\* edges are fast. \*\*Rising\*\* edges: `τ ≈ R × C`. 1 kΩ × \~80–150 pF → τ ≈ 80–150 ns, 10–90% rise \~0.2–0.3 µs — a large fraction of an HD cell.



\- \*\*Control / INDEX / TRK00 / WPT:\*\* 1 kΩ OC is fine.  

\- \*\*WDATA:\*\* LS06 + 1 kΩ \*\*degrades\*\* write pulses vs LS540 totem-pole. If WDATA stays OC, use \*\*330–470 Ω\*\* on that net only. Preferred: totem-pole \*\*AHCT @ 5 V\*\*.  

\- \*\*RDATA:\*\* do \*\*not\*\* use LS06 as the Pi-facing data path. Use \*\*74LVC1G14 @ 3.3 V\*\*.



\### 8.3 Gate budget (2× LS06 out + 1× LS06 in)



Pi → drive (inverting OC): `/DS0`, `/DS1`, `/DS2`, `/MTRON`, `/DIR`, `/STEP`, `/SIDE1`, `/WGATE`, `/HDL-DS` (and `/WDATA` only if you keep it OC) → about \*\*9–10\*\* signals. Two 74LS06 = \*\*12\*\* gates.



Drive → Pi: `/INDEX`, `/TRK00`, `/WPT`, `/RDY-DC`, maybe `/DS3-RDY` listen → \*\*4–6\*\*. One 74LS06 = \*\*6\*\*. Tight but fits. RDATA is \*\*not\*\* in this chip.



You can drop U2, U6, and most of U5.



\*\*Software invert stays:\*\* LS06 inverts, same as LS540. \*\*GPIO 1 = Shugart 0.\*\*



\*\*Idle polarity after the swap (important):\*\* LS06 input \*\*low\*\* → OC off → 1 kΩ holds Shugart \*\*high\*\* (inactive). That is the \*\*opposite\*\* of today’s “GPIO high + `/OE` high = chip off” story. Document it in firmware comments.



\### 8.4 Alternatives that were discussed (not the agreed path)



\- \*\*Keep LS540/HCT240\*\* if GPIO7/GPIO8 mute is more important than OC spec. Smallest change; not true OC.

\- \*\*74LS38 NAND OC\*\* with GPIO7 as a common enable input: true OC \*\*and\*\* a deadman mute. More parts, extra trace per signal.

\- \*\*74HCT06\*\* instead of LS06: still TTL-level inputs (3.3 V GPIO OK), faster, often a better DIP choice than LS if you can get them.



Agreed path: \*\*LS06 for most control, drop GPIO7/GPIO8 enables\*\*, special handling for RDATA and WDATA.



\---



\## 9. RDATA and WDATA (speed path)



\### 9.1 RDATA — 74LVC1G14 @ 3.3 V (agreed)



There is no DIP Schmitt that is 5 V-tolerant on the input \*\*and\*\* 3.3 V on the output. That is why LVC exists. One SOT-23-5 is the hobbyist compromise.



```

Shugart /RDATA (5 V, OC, 1 kΩ to 5 V on the bus)

&#x20;   →  33–47 Ω series

&#x20;   →  74LVC1G14 pin A

VCC = VDD (Pi 3.3 V), 0.1 µF at pin 5

GND = GND

Y → GPIO18   (no pull-up on Y; it is totem-pole 3.3 V)

```



\- Schmitt input is wanted: ribbon RDATA rings; a 2N7000 will chatter, LVC1G14 will not.

\- Invert matches LS06: GPIO high means `/RDATA` was low.

\- Optional 22–33 Ω at Y if GPIO18 rings.

\- Confirm pinout for the \*\*vendor you buy\*\* (typical SOT-23-5 74LVC1G14: 1=NC, 2=GND, 3=A, 4=Y, 5=VCC — \*\*verify datasheet\*\*).

\- Do \*\*not\*\* use SC-70 / SOT-353. Stay SOT-23-5.

\- Hobbyist-friendly option: also land a 2.54 mm 5-pin header / SOT-23-5-to-DIP adapter footprint so someone can plug a breakout.

\- Hex \*\*74LVC14A SOIC-14 @ 3.3 V\*\* is an alternative if you prefer one SOIC over a tiny SOT-23 and want extra Schmitt inverters for INDEX/TRK00/etc.



Hand-solder recipe for the README: tack pin 2 (GND) first, flux, drag the rest, 0.5 mm solder, phone-camera zoom to inspect.



\### 9.2 WDATA is \*\*not\*\* the same chip (critical)



\*\*RDATA:\*\* Pi is listening. LVC VCC=3.3 V, 5 V-tolerant \*\*input\*\*. Correct.



\*\*WDATA:\*\* Pi is \*\*driving\*\*. 3.3 V GPIO → need a \*\*5 V\*\* bus.



If you put 74LVC1G14 @ 3.3 V on `/WDATA` \*\*with RN1/RN2 1 kΩ to 5 V\*\*:



\- HIGH = 3.3 V CMOS fighting a \*\*5 V\*\* pull-up.

\- LVC output ESD diodes can \*\*back-feed 5 V into the Pi 3.3 V rail\*\*.



\*\*Pick one (preferred first):\*\*



1\. \*\*Preferred:\*\* 74\*\*AHCT\*\*1G14 (or one gate of DIP 74HCT14), \*\*VCC = 5 V\*\*. Pi 3.3 V is a legal AHCT/HCT input. Output is a real 5 V totem-pole. \*\*Remove the 1 kΩ pull-up from `/WDATA`\*\*. 33–47 Ω series to J4. Same SOT-23-5 pain as RDATA if you use 1G14.

2\. \*\*Stay OC:\*\* one 74LS06 gate + \*\*330–470 Ω to 5 V on `/WDATA` only\*\* (not 1 kΩ). Slower rise; OK for DD, weak for HD.

3\. \*\*LVC @ 3.3 V only if\*\* `/WDATA` has \*\*no 5 V pull-up\*\* and the drive accepts a 3.3 V HIGH (TTL VIH = 2.0 V, usually yes). Still a 5 V-tolerance risk if the drive pulls the line up.



\*\*Do not copy “RDATA and WDATA both 74LVC1G14 @ 3.3 V” onto the schematic without removing 5 V pull-ups and accepting back-feed risk.\*\* The conversation agreed “74LVC1G14s” in a summary sentence; the electrical follow-up \*\*overrides\*\* that for WDATA.



\### 9.3 Discrete transistors (considered, not recommended for RDATA)



\*\*2N3904 inverter\*\* (same as LED / Q1): 5 V in, 3.3 V out, inverting, isolates if Rb is present. Saturated storage time \*\*ts \~200 ns max\*\* stretches HD pulses. \*\*OK for INDEX/TRK00/WPT. Not for RDATA\*\* if HD or flux is in the plan. Baker clamp helps; still a BJT.



\*\*TO-92 MOSFET (2N7000 / BS170):\*\* gate to RDATA (5 V OK, Vgs(max)\~20 V), source GND, drain to GPIO18 + 1 kΩ to 3.3 V. No storage time. Typical edges \*\*\~20–80 ns\*\* with 1 kΩ drain R. Good enough for \*\*digital DD\*\*. Marginal HD. Poor flux timestamps. No Schmitt (chatter). Add 100–330 Ω series gate, optional 100 kΩ G–S so an unplugged cable does not float.



| Path | Typical edge | DD digital | HD digital | Flux | Schmitt |

|---|---|---|---|---|---|

| 74LVC1G14 @ 3.3 V | \~4 ns | Yes | Yes | Best of these | Yes |

| 2N7000 inverter | \~20–80 ns | Yes | Marginal | Poor | No |

| 2N3904 saturated | \~50 ns in, \*\*\~200 ns out\*\* | Crude DD | No | No | No |

| LS540 + LS07 + 1 kΩ | two LS + slow OC rise | Crude | No | No | No |



Decision: \*\*RDATA = 74LVC1G14\*\*, not a transistor. Construction: SOT-23-5 is harder than DIP-14 but still reasonable with flux and a fine tip.



\---



\## 10. GPIO7 / GPIO8 bank enable (explicitly dropped)



A 74LS06 has \*\*no `/OE`\*\*. GPIO7 (was U2 `/OE`) and GPIO8 (proposed U6 `/OE`) \*\*no longer mute a whole bank\*\*.



Those pins were doing two jobs:



1\. \*\*Electrical:\*\* 3-state the LS540s so the bus sits on pull-ups.  

2\. \*\*Safety:\*\* crashed / unprogrammed / resetting Pi cannot glitch `/STEP`, `/MTRON`, `/WGATE`.



LS06 keeps (1) via OC + pull-up. (2) must be replaced by \*\*defined DC levels on every LS06 input\*\* while the Pi is in reset (GPIOs = inputs). That is the pull-down network in §11.1.



GPIO7 and GPIO8 become \*\*spare\*\*. Do not reuse them as `/OE`. Prefer leaving UART (14/15), SPI (9/11), I2C (2/3), HAT ID (0/1) unused.



If you later miss the deadman mute: 74LS38 NAND-OC with GPIO7 as common enable, or an extra AND of GPIO7 into `/WGATE` only.



\---



\## 11. Other recommended changes (not all in the original “agreed” bullet list)



\### 11.1 LS06 input pull-downs — \*\*required\*\* if you drop `/OE`



4.7–10 kΩ \*\*to GND\*\* on every Pi → LS06 net:



`/DS0`, `/DS1`, `/DS2`, `/MTRON`, `/DIR`, `/STEP`, `/SIDE1`, `/HDL-DS` / `/DENSEL`, `/INU-HDL`, `/WGATE`, and WDATA if it stays LS06.



BCM pad \~50 kΩ: \*\*GPIO 0–8 default pull-up\*\*, 9–27 pull-down. Several control pins are GPIO 4/5/6 (and formerly 7) — those default \*\*high\*\*, which would \*\*assert\*\* LS06 outputs at reset (input high → OC on → Shugart line \*\*low\*\*). \*\*External pull-downs must win\*\* (4.7 kΩ). Alternatively move those signals onto GPIO 9–27 so the pad pull already helps.



\### 11.2 Extra `/WGATE` fail-safe



\- Pull-down on GPIO16 (LS06 input).  

\- 1 kΩ to 5 V on the cable (`/WGATE` net).  

\- Optional extra 10 kΩ from `/WGATE` to 5 V at J4 so a missing RN still cannot write.  

\- Power-on default: write-protected before Linux starts.



\### 11.3 Decoupling



0.1 µF \*\*at the DIP socket\*\* of each 74LS06, and at LVC/AHCT VCC pins. The six 0.1 µF already on the sheet are not automatically next to the chips.



\### 11.4 Silkscreen / README (cheap, saves a Pi)



\- Barrel \*\*center-positive\*\*, 9 V unregulated, \*\*heatsink required\*\*.  

\- `JP1 ON = HAT powers Pi — do not USB-power` / `OFF = USB powers Pi, barrel still for HAT`.  

\- `Drive +5/+12 is NOT on this board`.  

\- 34-pin \*\*pin 1\*\* vs drive (straight cable vs PC twist).  

\- Power order: \*\*HAT on → plug ribbon → drive PSU on\*\*. Off in reverse.  

\- Logic invert table (GPIO vs Shugart).  

\- SOT-23-5 pinout and solder notes.  

\- LS06 input idle = GPIO low = bus high.



\### 11.5 Optional



\- GND bond post between HAT GND and drive PSU GND.  

\- Dual footprint SOT-23-5 + 2.54 mm header for RDATA (and WDATA if AHCT1G14).  

\- 22–33 Ω at LVC Y (RDATA).  

\- Measure 9 V wart OC and loaded.  

\- 74HCT06 instead of LS06 if available (still DIP).



\### 11.6 Do not block fab on



Debian 13 + `gpiod` for select/motor/step/sensors. \*\*Userspace will not do 2 µs MFM.\*\* Keep GPIO10 (WDATA), GPIO18 (RDATA), GPIO12 (STEP) for later DMA. Flux-grade work is DMA, RT kernel, or RP2040 coprocessor — not more 74LS.



\---



\## 12. GPIO map after agreed changes



Software invert on every inverting gate: \*\*GPIO logical 1 ⇒ Shugart line 0\*\*.



| BCM | Header | Function | Direction | Buffer / notes |

|---|---|---|---|---|

| 4 | 7 | `/DENSEL` or `/HEAD\_LOAD` (`\~{HDL-DS}`) | Pi → drive | LS06, 1 kΩ to 5 V, \*\*4.7–10 kΩ PD on GPIO\*\* |

| 5 | 29 | `/MTRON` | Pi → drive | LS06 + PD (GPIO5 is pull-up group — PD \*\*must\*\* win) |

| 6 | 31 | `/DIR` | Pi → drive | LS06 + PD (same) |

| \*\*7\*\* | 26 | \*\*unused\*\* (was U2 `/OE`) | — | — |

| \*\*8\*\* | 24 | \*\*unused\*\* (was proposed U6 `/OE`) | — | — |

| 10 | 19 | `/WDATA` | Pi → drive | \*\*AHCT1G14 @ 5 V\*\* + 33–47 Ω; \*\*no 5 V RN on this net\*\*. Alt: LS06 + 330–470 Ω |

| 12 | 32 | `/STEP` | Pi → drive | LS06 + PD; PWM0 for later |

| 13 | 33 | `/RDY` or `/DSKCHG` | drive → Pi | LS06 (or leftover LS07) OC to \*\*3.3 V\*\* (RN3) |

| 16 | 36 | `/WGATE` \*\*only\*\* | Pi → drive | LS06 + GPIO PD + 1 kΩ to 5 V on cable |

| 17 | 11 | `/INUSE` or `/HEAD\_LOAD` | Pi → drive | LS06 + PD |

| 18 | 12 | `/RDATA` | drive → Pi | \*\*LVC1G14 @ 3.3 V\*\* + 33–47 Ω on A |

| 19 | 35 | Activity LED | Pi → Q2 | existing 2N3904 |

| 20 | 38 | `/WPT` | drive → Pi | LS06/LS07 OC to 3.3 V |

| 21 | 40 | `/SIDE1` | Pi → drive | LS06 + PD |

| 22 | 15 | `/INDEX` | drive → Pi | LS06/LS07 OC to 3.3 V; good interrupt pin |

| 23 | 16 | `/DS0` | Pi → drive | LS06 + PD |

| \*\*24\*\* | 18 | `/DS1` \*\*only\*\* | Pi → drive | LS06 + PD; \*\*cut U5 6Y short\*\* |

| 25 | 22 | `/DS2` | Pi → drive | LS06 + PD |

| 26 | 37 | `/TRK00` | drive → Pi | LS06/LS07 OC to 3.3 V |

| \*\*27\*\* | 13 | `/DS3-RDY` | OC to pin 6 | Q1 \*\*or\*\* LS06, \*\*not both\*\* |



Receive status (`/INDEX`, `/TRK00`, `/WPT`, `/RDY-DC`): OC outputs pulled to \*\*3.3 V\*\*, not 5 V.



Leave GPIO 0, 1, 2, 3, 9, 11, 14, 15 alone.



\---



\## 13. Logic invert cheat sheet (firmware)



LS06, LVC1G14, and AHCT1G14 are \*\*all inverting\*\*.



| Pi GPIO | LS06 / LVC / AHCT input | Shugart line |

|---|---|---|

| 0 (idle, with PD) | 0 | High (inactive) — OC off or totem-pole high after invert… \*\*wait: totem-pole invert is different\*\* |



\*\*Open-collector LS06 (control, WGATE):\*\*



\- GPIO \*\*0\*\* → LS06 out \*\*open\*\* → pull-up → Shugart \*\*HIGH\*\* (inactive).  

\- GPIO \*\*1\*\* → LS06 out \*\*low\*\* → Shugart \*\*LOW\*\* (active).



\*\*LVC1G14 RDATA (drive → Pi):\*\*



\- `/RDATA` \*\*low\*\* (pulse) → Y \*\*high\*\* → GPIO reads \*\*1\*\*.  

\- `/RDATA` \*\*high\*\* (idle) → Y \*\*low\*\* → GPIO reads \*\*0\*\*.



\*\*AHCT1G14 WDATA (Pi → drive), totem-pole, no pull-up:\*\*



\- GPIO \*\*0\*\* → Y \*\*high\*\* → `/WDATA` \*\*HIGH\*\* (no flux pulse).  

\- GPIO \*\*1\*\* → Y \*\*low\*\* → `/WDATA` \*\*LOW\*\* (write pulse).



Same software convention: \*\*assert = GPIO 1 = Shugart 0\*\*.



\---



\## 14. Agreed change list (checklist for KiCad)



Use this as the rev-1 ECO list.



\### Power



\- \[ ] JP1 2-pin shunt: `VCC` → `VCC\_PI` → \*\*J3 pins 2 and 4 only\*\*

\- \[ ] 100 µF low-ESR on `VCC` after 7805, near J3

\- \[ ] Heatsink footprint / note on U1 (7805); 9 V unregulated

\- \[ ] Keep D1 1N5819; silk jack polarity

\- \[ ] Silk: drive PSU separate; JP1 usage; power order

\- \[ ] (Optional) GND bond posts



\### Bugs



\- \[ ] `/WGATE` no longer tied to any `/OE`; GPIO16 drives one LS06 only

\- \[ ] GPIO24 = `/DS1` only; remove U5 6Y connection to GPIO24

\- \[ ] GPIO27 = `/DS3-RDY`; Q1 \*\*or\*\* LS06, not both

\- \[ ] Reconcile ODS vs schematic; regenerate pin table from nets



\### Buffers



\- \[ ] Replace U2/U6 74LS540 with 74LS06 (two chips for Pi→drive control)

\- \[ ] One 74LS06 (or leftover 74LS07) for status: INDEX, TRK00, WPT, RDY → 3.3 V OC

\- \[ ] Drop GPIO7 and GPIO8 `/OE` functions

\- \[ ] 4.7–10 kΩ pull-downs on all Pi→LS06 inputs

\- \[ ] 0.1 µF at each LS06 VCC

\- \[ ] `/RDATA`: 74LVC1G14 VCC=3.3 V, 33–47 Ω in series to A, Y→GPIO18, 0.1 µF

\- \[ ] `/WDATA`: \*\*AHCT1G14 VCC=5 V\*\* (preferred) + 33–47 Ω; \*\*remove 5 V pull-up on that net\*\*  

&#x20;     \*\*or\*\* LS06 + 330–470 Ω to 5 V on that net only — \*\*not\*\* LVC @ 3.3 V with 5 V RN



\### Documentation



\- \[ ] Invert table in README

\- \[ ] SOT-23-5 pinout + solder notes + optional DIP adapter

\- \[ ] “Do not USB-power when JP1 ON”

\- \[ ] SA400L +12 V / +5 V not on this board



\---



\## 15. Fab-stoppers if you only “search-replace LS540 → LS06”



Doing a naive chip swap \*\*without\*\* the rest will leave:



1\. GPIO24 dual-driven  

2\. WGATE/`/OE` still shorted if you do not split U6 A2  

3\. LVC on WDATA with 5 V pull-up (3.3 V rail back-feed)  

4\. No LS06 input pull-downs (random STEP/WGATE at reset)  

5\. JP1 not splitting `VCC\_PI` (USB vs 7805 fight)



Fix those five and rev 1 can exercise a minidrive and has a credible path to DD read/write later.



\---



\## 16. What not to change



\- Separate wall wart for HAT+Pi vs drive brick  

\- 34-pin signals only  

\- Pi Zero 2W + Debian 13 for v1 mechanics  

\- 1N5819 (load well under 1 A)  

\- Activity LED on GPIO19  

\- DMA-capable pins for STEP / WDATA / RDATA  

\- 5 V never directly into BCM2710 pads on receive path  



\---



\## 17. Software notes (v1)



Appropriate stack: Raspberry Pi OS / Debian 13, `gpiod`, maybe Python. No PREEMPT\_RT required for motor/seek/sensors.



Suggested first test sequence (after pull-downs and invert table are in hardware):



1\. Confirm JP1 ON, barrel only, no USB VBUS.  

2\. All control GPIOs start \*\*0\*\* (Shugart idle high).  

3\. Assert `/DS0` (GPIO23 = 1).  

4\. Assert `/MTRON` (GPIO5 = 1). Wait spin-up (\~500 ms; SA400L can be slower).  

5\. Read `/INDEX` (GPIO22): period should be \~200 ms for 300 RPM or \~167 ms for 360 RPM.  

6\. Read `/TRK00` (GPIO26). If not at 00, set `/DIR` for restore, pulse `/STEP` (GPIO12) at a few ms (SA400L step rate is slow — check manual, often 20–30 ms/step class, not 3 ms PC HD).  

7\. Read `/WPT`.  

8\. Do \*\*not\*\* assert GPIO16 (`/WGATE`) until writes are designed.



For later MFM: bit-bang from userspace will fail. Plan DMA paced from GPIO10/18 or an RP2040 for flux. Greaseweazle / Fluxengine / Adafruit Floppy are the architectural models if you add a coprocessor.



USB gadget (`dwc2`, ACM or mass-storage of a `.img`) is independent of the floppy timing problem.



\---



\## 18. Open items (still missing for a complete tape-out review)



Answer these in the repo README when known:



1\. \*\*Barrel-jack voltage confirmed?\*\* 9 V unregulated 2 A is the plan; measure actual Vin at the 7805 under load.  

2\. \*\*Drive family on rev 1:\*\* SA400L 5.25" (+12 V) vs 3.5" 5 V-only vs jumpered both?  

3\. \*\*USB role:\*\* gadget to a PC, headless Wi-Fi, or both? (JP1 policy.)  

4\. \*\*Must rev 1 write?\*\* Hardware can be write-capable if WGATE/WDATA are fixed; software writes can wait.  

5\. \*\*One drive or daisy-chain?\*\* LS06 OC is the right host for daisy-chain; LS540 was not.  

6\. \*\*Cable:\*\* straight 34-pin vs PC twist; silk pin 1.  

7\. \*\*GitHub vs zip:\*\* if GitHub has a newer schematic, re-diff this document.



\---



\## 19. Conversation index (what was asked, in order)



This is a topic index, not a transcript.



1\. Request to review USB–Shugart HAT on Pi Zero 2W; zip provided; Debian 13; mechanics first, FM/MFM later; KiCad 10.  

2\. GitHub URL given; zip = partial clone; power plan: wall adapter for HAT+Pi, separate drive PSU.  

3\. `/WGATE` bug; which remaining GPIO for U6 `/OE`? (Answer then: GPIO8; \*\*superseded\*\* by dropping `/OE` with LS06.)  

4\. What does \*\*BCM\*\* mean? Broadcom / BCM GPIO numbering.  

5\. How to add a jumper so USB cannot fight the 7805; HAT-only change; jumper in VCC to Pi pins 2/4 — \*\*yes\*\*.  

6\. 2 A 9 VDC unregulated wall adapter; 100 µF yes; drive not powered from the board.  

7\. Eventually read/write; is LS06 better than LS540 for timing? \*\*OC yes, timing no;\*\* RDATA/WDATA need special paths.  

8\. LS06 loses GPIO7/GPIO8 enable. Discussed keep-3-state vs NAND-OC vs pull-downs. Agreed: drop enables, add pull-downs.  

9\. 2N3904 or TO-92 MOSFET on RDATA instead of 74LVC1G14? MOSFET maybe DD; BJT too slow; LVC still preferred.  

10\. SMD OK if needed; keep construction easy; SOT-23-5 acceptable inconvenience.  

11\. User summary of changes; additional recommendations (WDATA ≠ LVC@3.3V, pull-downs, WGATE fail-safe, silk, GPIO24, etc.).  

12\. How to capture the transcript; select-all is unreadable → \*\*this markdown document.\*\*



\---



\## 20. Bottom line



The architecture (Pi as USB/Linux brain, TTL as 5 V Shugart buffer, 3.3 V receive clamp so the BCM2710 never sees 5 V, separate drive brick) \*\*can do the intended first job\*\* and can be evolved to DD digital read/write if:



\- JP1 isolates Pi 5 V from USB,  

\- 7805 is heatsunk and 100 µF is on `VCC`,  

\- `/WGATE` is a dedicated LS06,  

\- GPIO24 is not dual-driven,  

\- control is OC LS06 with \*\*input pull-downs\*\*,  

\- `/RDATA` is 74LVC1G14 @ 3.3 V,  

\- `/WDATA` is AHCT @ 5 V (or OC with a stiff pull-up), \*\*not\*\* LVC @ 3.3 V on a 5 V RN.



Do not expect Debian userspace to clock MFM. Do not power the minidrive from this board. Do not USB-power the Pi with JP1 ON.



\---



\*End of design review. Implement against the KiCad netlist after the ECO list in §14, then regenerate the pin-out table from the PCB.\*

