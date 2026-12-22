Here is a compact design-change list against the current KiCad (LS540 U2/U6, LS07 U5, GPIO16 = U6 `/OE` **and** `/WGATE`, GPIO24 shorted to `/DS1` and U5 `/DS3-RDY`).

---

## Agreed changes (do these)

### Power
| Change | Detail |
|---|---|
| **JP1** on 5 V into the Pi only | Break `VCC` → **J3 pins 2 and 4** only. New net `VCC_PI`. 7805 still feeds LS chips + RN1/RN2. Shunt **ON** = barrel powers Pi (no USB VBUS). Shunt **OFF** = USB powers Pi; barrel still required for the HAT. Do **not** lift the Pi off the header. |
| **100 µF** low-ESR on `VCC` | After the 7805, near J3. Keep existing 10 µF + 0.1 µF. |
| **Heatsink on U1 (7805)** | 9 V **unregulated** 2 A often sits at 11–13 V at Pi load → ~2–4 W in the TO-220. |
| Drive PSU separate | Unchanged. 34-pin is signals only. Common GND via the ribbon. |

### GPIO / bus
| Change | Detail |
|---|---|
| **GPIO27 = `/DS3-RDY`** | Keep the 2N3904 OC (Q1) **or** one LS06 gate — **one** driver, not both. |
| **GPIO24 = `/DS1` only** | Cut the U5 6Y short onto GPIO24. That collision is a fab-stopper. |
| **RDATA → 74LVC1G14 @ 3.3 V** | Input from 5 V `/RDATA`, **33–47 Ω** in series to pin A. Y → GPIO18. VCC = `VDD`. 0.1 µF at the chip. **No** 1 kΩ on Y. |
| **WDATA → fast gate + 33–47 Ω** | See warning below — **do not** copy the RDATA part blindly. |
| **Control: 74LS06**, drop U2/U6 `/OE` | GPIO7 and GPIO8 **unused** (or freed). No bank enable. |

### `/WGATE`
U6 A2 is no longer tied to `/OE`. `/WGATE` is one LS06 inverter, 1 kΩ to 5 V on the Shugart side. GPIO16 drives that LS06 **only**.

---

## Stop: WDATA is not the same chip as RDATA

**RDATA:** 74LVC1G14, **VCC = 3.3 V**, 5 V-tolerant **input**. Correct.

**WDATA:** Pi **output** (3.3 V) into a **5 V** OC bus with 1 kΩ to `VCC`. If you put a 74LVC1G14 at 3.3 V on that net:

- HIGH = 3.3 V CMOS fighting a **5 V** pull-up  
- LVC output diodes can **back-feed 5 V into the Pi 3.3 V rail**

Pick **one**:

1. **Preferred:** 74**AHCT**1G14 (or DIP 74HCT14 one gate), **VCC = 5 V**. Pi 3.3 V is a legal AHCT/HCT input. Output is a real 5 V totem-pole. **Remove RN1/RN2 from `/WDATA`** (or that bit of the network). 33–47 Ω in series to the connector.  
2. **Stay OC:** one 74LS06 gate + **330–470 Ω** to 5 V on `/WDATA` only (not 1 kΩ). Slower rise; OK for DD, weak for HD.  
3. **LVC @ 3.3 V only if** `/WDATA` has **no 5 V pull-up** and the drive accepts a 3.3 V HIGH (TTL VIH = 2.0 V, usually yes). Still a 5 V-tolerance risk if the drive pulls the line up.

Same SOT-23-5 pain as RDATA; AHCT1G14 is the same footprint.

---

## Other recommended changes (not yet in your list)

These are the ones I would still put on rev 1.

### 1. LS06 input pull-downs (required if you drop `/OE`)
With no GPIO7/GPIO8 mute, an unprogrammed Pi (GPIOs = **inputs**) + floating LS06 inputs will randomly assert `/STEP`, `/MTRON`, `/WGATE`.

- **4.7–10 kΩ pull-down to GND** on every Pi→LS06 net (`/DS0–2`, `/MTRON`, `/DIR`, `/STEP`, `/SIDE1`, `/HDL-DS`, `/WGATE`, and WDATA if it stays LS06).  
- LS06 **inverts**: GPIO **low** → OC off → 1 kΩ holds Shugart line **high** (idle). That is the opposite of today’s “GPIO high, `/OE` high, chip off” story. Document it.

BCM pad pulls: GPIO 0–8 pull-**up**, 9–27 pull-**down**. Several of your control pins are GPIO 4/5/6/7 — those default **high**, which would **assert** LS06 outputs at reset. **External pull-downs must win** (4.7 kΩ vs ~50 kΩ pad). Or move those signals onto GPIO 9–27.

### 2. `/WGATE` extra fail-safe
Besides the pull-down on GPIO16: keep the 1 kΩ to 5 V on the cable. Optional 10 kΩ from `/WGATE` to 5 V right at J4 so a missing RN still cannot write. Power-on default must be write-protected before Linux starts.

### 3. Decoupling
0.1 µF **on the DIP socket** of each 74LS06 (and the LVC/AHCT VCC pins). Six caps on the sheet are not automatically next to the chips.

### 4. Silk / README (cheap, saves a Pi)
- Barrel **center-positive**, 9 V unregulated, **heatsink required**.  
- `JP1 ON = HAT powers Pi — do not USB-power` / `OFF = USB powers Pi, barrel still for HAT`.  
- `Drive +5/+12 is NOT on this board`.  
- 34-pin **pin 1** vs drive (straight vs twist).  
- Power order: **HAT on → plug ribbon → drive PSU on**. Off in reverse (pull-ups can back-feed `VCC`).

### 5. Optional but useful
- GND test point / 2-pin between HAT GND and drive PSU GND.  
- SOT-23-5 **and** a 2.54 mm 5-pin footprint so a DIP adapter can be used for RDATA/WDATA.  
- 22–33 Ω at LVC Y if the GPIO18 trace rings (RDATA).  
- Leave GPIO14/15 (UART), GPIO9/11 (SPI), GPIO0/1 (HAT ID) alone. GPIO7/8 are now spare; do not reuse them as `/OE`.  
- Measure the 9 V wart **open-circuit and with Pi booted**. If 7805 Vin > ~11 V under load, heatsink is not optional.

### 6. Still later (do not block fab)
Debian 13 + `gpiod` is right for select/motor/step/TRK00/INDEX. **Userspace will not do 2 µs MFM.** GPIO10 (WDATA), GPIO18 (RDATA), GPIO12 (STEP) are still the right DMA pins. Flux-grade work is DMA, RT, or an RP2040 — not more 74LS.

---

## GPIO map after the change (from the PCB, not the ODS)

| BCM | Function | Direction | Buffer |
|---|---|---|---|
| 4, 5, 6, … | `/DS0` `/MTRON` `/DIR` etc. (as now) | Pi → drive | LS06, 1 kΩ to 5 V |
| **7, 8** | **unused** | — | — |
| 10 | `/WDATA` | Pi → drive | **AHCT1G14 @ 5 V** (preferred) + 33–47 Ω |
| 12 | `/STEP` | Pi → drive | LS06 |
| 16 | `/WGATE` only | Pi → drive | LS06 + pull-down on GPIO |
| 18 | `/RDATA` | drive → Pi | **LVC1G14 @ 3.3 V** + 33–47 Ω on A |
| 19 | LED | Pi → Q2 | existing |
| **24** | `/DS1` **only** | Pi → drive | LS06 |
| **27** | `/DS3-RDY` | OC to pin 6 | Q1 **or** LS06, not both |
| 13/17/20/21/22/23/25/26 | remaining control/status | as assigned | LS06 out or LS06/LS07 in → 1 kΩ to 3.3 V |

Receive status (`/INDEX`, `/TRK00`, `/WPT`, `/RDY-DC`): LS06 (or leftover LS07) OC to **3.3 V** (RN3), not 5 V.

Software invert: **GPIO 1 = Shugart 0** on every LS06 path. Same for LVC1G14/AHCT1G14 (they invert too).

---

## What I would not change

- Separate wall wart for HAT+Pi vs drive brick  
- 34-pin signals only  
- Pi Zero 2 W + Debian 13 for v1 mechanics  
- 1N5819 reverse diode (load is well under 1 A)  
- Activity LED on GPIO19  

**Fab-stoppers still in the current schematic if you only do “search-replace LS540→LS06”:** GPIO24 dual drive, WGATE/`/OE` short, LVC on WDATA with 5 V pull-up, no LS06 input pull-downs, JP1 not splitting `VCC_PI`. Fix those five and rev 1 can exercise a minidrive and has a credible path to DD read/write later.

