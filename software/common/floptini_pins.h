#ifndef FLOPTINI_PINS_H
#define FLOPTINI_PINS_H

// =========================================================================
// PIN DEFINITIONS (Verified against floptini.kicad_sch)
// =========================================================================
// Outputs to Shugart Bus (Pass through inverting 74LS06 / 74AHCT1G14:
// GP = 0 -> Shugart bus pulled HIGH (= INACTIVE)
// GP = 1 -> Shugart bus driven LOW  (= ACTIVE)
#define PIN_WDATA     3   // ~WDATA       (J4 Pin 22)
#define PIN_WGATE     5   // ~WGATE       (J4 Pin 24)
#define PIN_STEP      6   // ~STEP        (J4 Pin 20)
#define PIN_DIR       7   // ~DIR         (J4 Pin 18: 0=Out toward Track 0, 1=In)
#define PIN_MOTEA     8   // ~MTRON       (J4 Pin 16)
#define PIN_DRVSEL0   9   // ~DS0         (J4 Pin 10)
#define PIN_DRVSEL1   10  // ~DS1         (J4 Pin 12)
#define PIN_DRVSEL2   11  // ~DS2         (J4 Pin 14)
#define PIN_SIDE1     12  // ~SIDE1       (J4 Pin 32: 0=Side 0, 1=Side 1)
#define PIN_DENSITY   13  // ~HDL-DS      (J4 Pin 2:  1=HD 1.44MB)
#define PIN_LED       17  // FDC Activity LED D4 (Active-HIGH via U2F)
#define PIN_INU_HDL   18  // ~INU-HDL     (J4 Pin 4)
#define PIN_DS3_OUT   19  // ~DS3-RDY Out (J4 Pin 6)

// Inputs from Shugart Bus (Inverted by U3 74LS06 / U4 74LVC1G14:
// GP = 0 -> Shugart bus is HIGH (= INACTIVE)
// GP = 1 -> Shugart bus is LOW  (= ACTIVE)
#define PIN_RDATA     2   // ~RDATA       (J4 Pin 30)
#define PIN_INDEX     4   // ~INDEX       (J4 Pin 8)
#define PIN_TRK00     14  // ~TRK00       (J4 Pin 26)
#define PIN_WPT       15  // ~WPT         (J4 Pin 28)
#define PIN_DSKCHG    16  // ~RDY-DC      (J4 Pin 34)
#define PIN_DS3_IN    20  // ~DS3-RDY In  (J4 Pin 6)

#define INVERTING_DRIVER 1
#define INVERTING_INPUT  1

#endif // FLOPTINI_PINS_H
