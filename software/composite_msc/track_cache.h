#ifndef FLOPTINI_TRACK_CACHE_H
#define FLOPTINI_TRACK_CACHE_H

#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>

#define SECTOR_SIZE_BYTES       512
#define MAX_SECTORS_PER_TRACK   18    // 1.44 MB HD max (9 for 720 KB DD)
#define TRACK_CACHE_SLOTS       8    // 16 * 9 KB = 144 KB of RP2350 SRAM
#define FLUSH_DELAY_MS          500   // Coalesce burst FAT writes for 500 ms

typedef struct {
    uint16_t cylinders;         // e.g., 80 (or 40 for 360 KB 5.25")
    uint8_t  heads;             // e.g., 2 (double-sided)
    uint8_t  sectors_per_track; // e.g., 18 (1.44 MB), 9 (720 KB), 15 (1.2 MB)
} floppy_geom_t;

typedef struct {
    uint8_t  cyl;               // 0 .. cylinders - 1
    uint8_t  head;              // 0 .. heads - 1
    uint8_t  sector;            // 1 .. sectors_per_track (1-based on floppy!)
} chs_addr_t;

typedef struct {
    bool     valid;
    bool     dirty;
    uint8_t  cyl;
    uint8_t  head;
    uint32_t last_access_ms;
    uint32_t last_dirty_ms;
    uint8_t  data[MAX_SECTORS_PER_TRACK * SECTOR_SIZE_BYTES];
} track_slot_t;

// Initialize geometry and invalidate all cache slots (call on boot & disk swap)
void track_cache_init(uint16_t cylinders, uint8_t heads, uint8_t sectors_per_track);
void track_cache_invalidate_all(void);

// Convert 0-based LBA <-> Physical CHS (1-based sector)
bool lba_to_chs(uint32_t lba, chs_addr_t *out_chs);
uint32_t chs_to_lba(const chs_addr_t *chs);
uint32_t floppy_total_sectors(void);

// Read/write arbitrary byte slices (called by TinyUSB MSC callbacks)
int32_t track_cache_read(uint32_t lba, uint32_t offset, void *buffer, uint32_t bufsize);
int32_t track_cache_write(uint32_t lba, uint32_t offset, const uint8_t *buffer, uint32_t bufsize);

// Periodic background task (flushes dirty tracks after FLUSH_DELAY_MS)
void track_cache_task(void);
bool track_cache_flush_all(void);

#endif // FLOPTINI_TRACK_CACHE_H
