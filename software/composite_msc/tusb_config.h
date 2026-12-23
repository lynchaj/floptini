#ifndef _TUSB_CONFIG_H_
#define _TUSB_CONFIG_H_

#ifdef __cplusplus
extern "C" {
#endif

// RHPort0 in Device mode at Full-Speed (12 Mbps)
#define CFG_TUSB_RHPORT0_MODE       (OPT_MODE_DEVICE | OPT_MODE_FULL_SPEED)
#define CFG_TUSB_OS                 OPT_OS_PICO

#ifndef CFG_TUSB_MEM_SECTION
#define CFG_TUSB_MEM_SECTION
#endif

#ifndef CFG_TUSB_MEM_ALIGN
#define CFG_TUSB_MEM_ALIGN          __attribute__ ((aligned(4)))
#endif

// Endpoint 0 size
#define CFG_TUD_ENDPOINT0_SIZE      64

// Enable Composite CDC (1 port) + MSC (1 logical unit)
#define CFG_TUD_CDC                 1
#define CFG_TUD_MSC                 1
#define CFG_TUD_HID                 0
#define CFG_TUD_MIDI                0
#define CFG_TUD_VENDOR              0

// CDC FIFO buffer sizes
#define CFG_TUD_CDC_RX_BUFSIZE      256
#define CFG_TUD_CDC_TX_BUFSIZE      256
#define CFG_TUD_CDC_EP_BUFSIZE      64

// MSC Bulk transfer buffer size (matches 512-byte floppy sector)
#define CFG_TUD_MSC_EP_BUFSIZE      512

#ifdef __cplusplus
}
#endif

#endif /* _TUSB_CONFIG_H_ */
