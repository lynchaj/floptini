**Yes. For a USB-to-Shugart FDC that is still paper, Pico 2 is my top recommendation.** It matches the original idea (a cheap module that plugs into the buffer board), it can actually do IBM 1.44 HD, and you do **not** need a custom footprint: two 1×20 2.54 mm sockets (or pin headers) on the HAT is the standard Pico carrier.

It will **not** run Debian. It is a USB gadget. Decode IBM MFM on the host (Python/C). That is the right split.

The datasheet you attached actually **strengthens** the longevity argument versus a random WeAct board: Raspberry Pi **guarantees Pico 2 availability until at least January 2040**. That is a published product promise, not an AliExpress listing.

---

## Why Pico 2 beats the other brains for *this* product

| | Pico 2 (RP2350) | WeAct G431CB | Pi Zero 2W | 80-pin F1 |
|---|---|---|---|---|
| HD RDATA/WDATA | **PIO** (3 blocks, 12 SMs) | HRTIM/TIM, pin-mux work | Linux jitter | Old timers |
| RAM for a track | **520 KB** | 32 KB (must stream) | 512 MB, wrong OS | tens of KB |
| USB gadget | **On the module** (micro-B) | Type-C on WeAct | OTG + 5 V fights | You wire it |
| GPIO | 26 user, 3.3 V | ~38, 3.3 V | 40-pin HAT, still not an FDC | Excess |
| Plug-in | **2×20 0.1″** | Measure that WeAct rev | 40-pin | Custom |
| Availability | **Pico 2 to Jan 2040** | Chip yes, PCB maybe | Board SKUs die | Painful |
| Prior art | Adafruit Floppy / similar PIO FDCs | Greaseweazle is F1/F7 | None that ships HD | Greaseweazle v1 |
| Price | &lt; $10, official ~$5 | Cheap | More, hotter 7805 | Cheap clones |

G431 remains a good **STM32** choice if you already live in Cube/HAL. For a new Floptini that is a **USB peripheral**, Pico 2 is the better default.

---

## What you get (from *this* datasheet)

- RP2350A, dual M33 (or Hazard3) @ 150 MHz, **4 MB** flash, **520 KB** SRAM  
- **USB 1.1 device or host** on the micro-B  
- **26 GPIO**, IO **fixed 3.3 V**  
- GPIO **0–22** digital-only; **26–28** digital or ADC  
- On-board: GPIO23 = SMPS PS, GPIO24 = VBUS sense, GPIO25 = LED, GPIO29 = VSYS/3 — **not for floppy**  
- Buck-boost: VSYS **1.8–5.5 V** → 3.3 V. **3V3 pin: keep extra load &lt; 300 mA**  
- VBUS → Schottky → VSYS (same dual-supply story as before, simpler than Pi JP1)  
- Fast 40 nm edges — series R on RDATA/WDATA still matters  
- UF2 bootloader (BOOTSEL), 3-pin SWD  
- 51×21 mm, USB overhangs the top, 4 mounting holes  

520 KB means you **can** buffer a revolution of timestamps on-chip if you want. You still should **also** be able to stream over USB (Greaseweazle model). Decode stays on the PC.

---

## Architecture to freeze

```
PC ──USB── Pico 2 (micro-B gadget, PIO FDC, UF2)
              │  two 1×20 sockets
              ▼
     Buffer HAT: 74LS06/HCT06 control, LVC1G14 /RDATA,
                 AHCT1G14 /WDATA, 34-pin Shugart,
                 drive on its own +5/+12 brick
```

HAT TTL can run from Pico **3V3** (LVC) plus **VBUS 5 V** for LS VCC and 1 kΩ pull-ups (~50–80 mA). Total well under 300 mA on 3V3 and well under USB 500 mA. **Do not power the minidrive from the Pico.**

Debian/Wi-Fi/SSH move to the **PC** (or a Pi sitting next to it, not on the 34-pin).

---

## Socket / mechanical

- Two 1×20 female headers, 2.54 mm, **17.78 mm** between rows (datasheet: 21 mm overall, 0.1″ grid).  
- USB at the **end that hangs off the HAT** so the micro-B is usable with the Pico plugged in.  
- Leave **RUN** (pin 30) and **BOOTSEL** accessible (pad or button on HAT optional; Pico already has BOOTSEL).  
- SWD 3-pin at the opposite end: break out to a 3-pin header if you want a Debug Probe without unplugging.  
- Optional later: solder Pico as SMT using castellations; v1 sockets are the right call.  
- Do **not** block the four 2.1 mm mounting holes if the HAT is large enough.

Pico with pre-soldered headers (SC1632) drops into sockets. Bare Pico (SC1631) if you solder male headers yourself.

---

## Power (do this once, correctly)

**Simplest (recommended for v1):** USB is the only logic supply.

- Pico micro-B → VBUS → (on-Pico Schottky) → VSYS → 3.3 V  
- HAT 3.3 V (LVC, Pico-side pull-downs) from Pico **3V3**  
- HAT 5 V (LS06 VCC, RN to 5 V) from Pico **VBUS** (pin 40), **not** from VSYS  

If USB is the **only** 5 V source you may short VBUS–VSYS on the Pico to drop the Schottky (datasheet allows this). If you ever add a barrel jack, **do not** short them.

**If you keep a 9 V wart / 7805 on the HAT:**

- Feed **VSYS** through a Schottky (or P-FET as in datasheet Fig. 8/9).  
- Never back-feed a PC USB port.  
- This is simpler than Pi JP1 (no GPIO 5 V rail on a Zero), but it is still two supplies. Silk: USB **or** barrel, not both, unless diode-ORed into VSYS.

**Never:**

- 5 V on any Pico GPIO  
- Drive motor from 3V3/VBUS  
- Hot-plug 34-pin with drive PSU on and Pico off without thinking about LS06 inputs (pull-downs still required)

GPIO26–28 have a **reverse diode to 3.3 V**. If the Pico is unpowered, a voltage on those pins leaks into IOVDD. Put **RDATA/WDATA/INDEX/WGATE on GPIO 0–22**. Use 26–28 only for harmless extras (or not at all).

---

## GPIO: enough, assign the fast pins first

You need ~16–18 Shugart lines. You have GPIO **0–22** (23 pins) plus 26–28 if you must. Spare is real; 80 pins was never the requirement.

**Lock these before copper** (PIO can use almost any GPIO; still pick digital-only, short traces, not next to USB):

| Function | Suggested GP | Why |
|---|---|---|
| `/RDATA` | **GP2** | PIO in, not UART, not ADC |
| `/WDATA` | **GP3** | PIO out |
| `/INDEX` | **GP4** | PIO / IRQ |
| `/WGATE` | **GP5** | GPIO, idle so LS06 keeps `/WGATE` high |
| `/STEP` | **GP6** | PIO or PWM |
| `/DIR` | **GP7** | GPIO |
| `/MTRON` | **GP8** | GPIO |
| `/DS0` `/DS1` `/DS2` | GP9–11 | GPIO |
| `/SIDE1` | GP12 | GPIO |
| `/HDL`/`DENSEL` | GP13 | GPIO |
| `/TRK00` | GP14 | GPIO in |
| `/WPT` | GP15 | GPIO in |
| `/RDY`/`DSKCHG` | GP16 | GPIO in |
| LED (HAT) | GP17 | extra; Pico LED is GP25 internal |
| UART debug | **GP0/GP1** | keep free for `stdio_usb` or a 3.3 V serial |
| Spare / `/DS3` / `/INUSE` | GP18–22 | |

Leave GP26–28 unused or for analog later. Do not use GP23–25/29.

PIO: one SM timestamps RDATA (wait-pin, push 32-bit timestamps), one SM plays WDATA (+ precomp), optional SM for STEP. RP2350 has **12** SMs; you will not run out.

Host USB: TinyUSB bulk (flux) + CDC (console). UF2 for field updates.

---

## Buffer board (unchanged electrically)

The 74xx work **transfers**. Pico does not make LS06 or LVC optional.

- Control: LS06/HCT06 OC, 1 kΩ to **5 V**, **4.7–10 kΩ pull-downs on Pico→LS06** (unprogrammed GPIO / reset).  
- `/WGATE` fail-safe: idle GPIO + pull-down + cable pull-up.  
- `/RDATA`: 74LVC1G14 @ **3.3 V**, 33–47 Ω, Y → GP2.  
- `/WDATA`: 74**AHCT**1G14 @ **5 V**, 33–47 Ω, **no 5 V RN on that net**.  
- Status: OC to 3.3 V into GP14–16.  
- 34-pin signals only; drive brick separate; common GND.

Drop everything Pi-specific: 40-pin BCM numbering, JP1 to header pins 2/4, GPIO7/8 `/OE`, 7805 feeding a Zero.

---

## Firmware / host (realistic)

| On Pico | On PC |
|---|---|
| PIO capture `/RDATA` from INDEX to INDEX | PLL + MFM + IBM IDAM/DAM/CRC |
| PIO playback `/WDATA` + HD precomp | Build track image, CRC |
| GPIO: DS, MTRON, DIR, STEP, WGATE | UI, `.img` / files |
| TinyUSB | Python (or reuse Greaseweazle-like protocol) |

v1 firmware can still be “spin, seek, print INDEX period, dump edge times over CDC.” HD decode is host software. Look at **Adafruit Floppy** (RP2040 PIO) before writing PIO from scratch.

MicroPython is fine for **mechanics**. PIO HD capture wants **C SDK**.

---

## Other considerations (short)

1. **40 nm edges + ribbon = EMI.** GND every other pin on the Pico is there for a reason; stitch HAT GND under RDATA/WDATA. Keep those two traces short to the LVC/AHCT.  
2. **USB-IF:** full-speed device, 27 Ω already on Pico. Don’t add another PHY.  
3. **BOOTSEL** with HAT powered from USB: unplug, hold BOOTSEL, plug in. Optional HAT button to TP6/BOOTSEL if the Pico button is buried.  
4. **Pico 2 vs Pico 2 W:** stick to **Pico 2** (no Wi-Fi). You don’t need CYW43439 on an FDC.  
5. **Pico 1 (RP2040):** still works (Adafruit did). Pico 2 is the better *new* design (RAM, 3rd PIO, 2040 letter). A Pico 1 will plug into the same sockets if firmware is careful.  
6. **Do not** use USB **host** mode unless you add 5 V on VBUS as the datasheet warns. You want **device**.  
7. **Level shifters stay.** RP2350 is not 5 V tolerant on these GPIOs.  
8. **Software invert** still: LS06/LVC/AHCT invert; document “GPIO 1 = Shugart 0.”  
9. **Open source schematic** of Pico 2 is CC-ish “use with Pi products”; your HAT is your own.  
10. **High-risk disclaimer** in the datasheet is legal boilerplate; a floppy HAT is not a weapons system. Ignore for this use.

---

## Direct answers

- **Top recommendation?** **Yes**, Pico 2 on 1×20 sockets, USB gadget, buffer HAT as already reviewed.  
- **Debian?** No, and you should not want it on the FDC.  
- **Custom footprint?** No.  
- **STM32?** Keep G431/G474 as a *mental* backup, not the first copper.  
- **Pi Zero 2W?** Drop it as the floppy CPU.

If you want a next paper step, I can draw a **Pico 2 physical pin (1–40) ↔ GP ↔ Shugart** table with socket left/right and USB-end orientation so the KiCad connector is unambiguous.