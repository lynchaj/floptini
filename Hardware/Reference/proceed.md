## Now: fix this HAT (KiCad ECO, Pi Zero 2W still on it)

Do these before copper. They are independent of Pico 2.

**Fab-stoppers**
1. `/WGATE` = GPIO16 into **one** LS06 only. Untie from any `/OE`.
2. GPIO24 = `/DS1` only. Cut U5 6Y (the `/DS3-RDY` short).
3. GPIO27 = `/DS3-RDY`. Q1 **or** LS06, not both.

**Power**
4. JP1: `VCC` → shunt → `VCC_PI` → **J3 pins 2 and 4 only**. 7805 still feeds LS + RN1/RN2.
5. 100 µF low-ESR on `VCC` after the 7805, near J3.
6. Heatsink on the 7805 (9 V unregulated).
7. Silk: JP1 ON = barrel powers Pi, no USB VBUS; drive +5/+12 is **not** on this board.

**Buffers**
8. LS540 U2/U6 → 74LS06 (control). Drop GPIO7/GPIO8 `/OE`.
9. 4.7–10 kΩ **pull-downs** on every Pi→LS06 net (GPIO 4/5/6 default pull-**up** — the 4.7 kΩ must win).
10. Status (INDEX, TRK00, WPT, RDY): OC to **3.3 V**, not 5 V.
11. `/RDATA`: 74LVC1G14 @ **3.3 V**, 33–47 Ω on A, Y → GPIO18.
12. `/WDATA`: 74**AHCT**1G14 @ **5 V**, 33–47 Ω, **remove the 5 V pull-up on that net**. Do not use LVC @ 3.3 V there.
13. 0.1 µF at each LS06 and at LVC/AHCT VCC.

**Docs on the silk / README**
14. Invert table: GPIO 1 = Shugart 0.
15. Power order: HAT on → ribbon → drive PSU. Off reverse.
16. SOT-23-5 pinout for the 1G14s.

**v1 software (Debian is still fine on this rev)**  
`gpiod`: DS, MTRON, DIR, STEP, TRK00, INDEX, WPT. Do not try HD MFM on this board.

## Later: convert to Pico 2

Keep: 34-pin, LS06 control + pull-downs, LVC RDATA, AHCT WDATA, WGATE fail-safe, separate drive brick.

Throw away: 40-pin Pi-Port, JP1 to header 2/4, 7805-as-Pi-PSU (or keep a small 5 V rail from USB-C/VBUS), BCM numbering, GPIO7/8 `/OE`, Debian on the HAT.

Replace with: two 1×20 2.54 mm sockets, USB gadget on the Pico, PIO on `/RDATA`/`/WDATA`/`/INDEX`.

You do not need a Pico footprint on **this** spin unless you want an unpopulated 2×20 for later. One job per board is cleaner.

When the HAT netlist is updated, a regenerated pin table from KiCad is more useful than another prose review. I can check a new schematic/PDF against this ECO list whenever you have it.