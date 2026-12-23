#include "track_cache.h"
#include "floppy_drive.h"
#include <string.h>
#include "pico/stdlib.h"

static floppy_geom_t geom = { .cylinders = 80, .heads = 2, .sectors_per_track = 18 };
static track_slot_t  cache_pool[TRACK_CACHE_SLOTS];

static inline uint32_t now_ms(void) {
    return to_ms_since_boot(get_absolute_time());
}

// =========================================================================
// Hardware Abstraction Layer (Wired to floppy_drive + pio_flux + mfm_codec)
// =========================================================================
static bool hw_read_physical_track(uint8_t cyl, uint8_t head, uint8_t *track_buf) {
    mfm_data_rate_t rate = (geom.sectors_per_track >= 15) ? MFM_RATE_HD_500K : MFM_RATE_DD_250K;
    return floppy_drive_read_track(cyl, head, rate, geom.sectors_per_track, track_buf, NULL);
}

static bool hw_write_physical_track(uint8_t cyl, uint8_t head, const uint8_t *track_buf) {
    mfm_data_rate_t rate = (geom.sectors_per_track >= 15) ? MFM_RATE_HD_500K : MFM_RATE_DD_250K;
    return floppy_drive_write_track(cyl, head, rate, geom.sectors_per_track, track_buf);
}

// =========================================================================
// Geometry & LBA <-> CHS Translation
// =========================================================================
void track_cache_init(uint16_t cylinders, uint8_t heads, uint8_t sectors_per_track) {
    #include "hardware/regs/addressmap.h"
    // pico-sdk exposes __psram_size (or pico_get_psram_size() in SDK 2.x)

    #define SRAM_CACHE_SLOTS   8     // 72 KB in internal RP2350 SRAM
    #define PSRAM_CACHE_SLOTS  160   // 1.44 MB (80 cyl * 2 heads) in external QSPI PSRAM

    static track_slot_t sram_pool[SRAM_CACHE_SLOTS];
    static track_slot_t __attribute__((section(".psram"))) psram_pool[PSRAM_CACHE_SLOTS];

    static track_slot_t *active_pool = sram_pool;
    static int active_slot_count     = SRAM_CACHE_SLOTS;

    // Inside track_cache_init():
    // If PSRAM is detected (size >= 2 MB), switch active_pool = psram_pool and active_slot_count = 160;
    // otherwise keep active_pool = sram_pool and active_slot_count = 8.

    geom.cylinders         = cylinders;
    geom.heads             = heads;
    geom.sectors_per_track = sectors_per_track;
    track_cache_invalidate_all();
}

void track_cache_invalidate_all(void) {
    for (int i = 0; i < TRACK_CACHE_SLOTS; i++) {
        cache_pool[i].valid = false;
        cache_pool[i].dirty = false;
    }
}

uint32_t floppy_total_sectors(void) {
    return (uint32_t)geom.cylinders * geom.heads * geom.sectors_per_track;
}

bool lba_to_chs(uint32_t lba, chs_addr_t *out_chs) {
    if (!out_chs || lba >= floppy_total_sectors()) {
        return false;
    }
    uint32_t spt            = geom.sectors_per_track;
    uint32_t tracks_per_cyl = geom.heads;

    uint32_t temp   = lba / spt;
    out_chs->sector = (uint8_t)((lba % spt) + 1);       // 1-based physical sector
    out_chs->head   = (uint8_t)(temp % tracks_per_cyl); // 0 or 1
    out_chs->cyl    = (uint8_t)(temp / tracks_per_cyl); // 0 .. cylinders-1
    return true;
}

uint32_t chs_to_lba(const chs_addr_t *chs) {
    return (((uint32_t)chs->cyl * geom.heads) + chs->head) * geom.sectors_per_track
           + (chs->sector - 1);
}

// =========================================================================
// Internal LRU Cache Lookup & Allocation
// =========================================================================
static track_slot_t *get_or_load_track(uint8_t cyl, uint8_t head) {
    uint32_t t = now_ms();

    // 1. Check for cache hit
    for (int i = 0; i < TRACK_CACHE_SLOTS; i++) {
        if (cache_pool[i].valid && cache_pool[i].cyl == cyl && cache_pool[i].head == head) {
            cache_pool[i].last_access_ms = t;
            return &cache_pool[i];
        }
    }

    // 2. Find an empty slot, or evict the Least Recently Used (LRU) slot
    int victim = -1;
    uint32_t oldest_time = UINT32_MAX;

    for (int i = 0; i < TRACK_CACHE_SLOTS; i++) {
        if (!cache_pool[i].valid) {
            victim = i;
            break;
        }
        if (cache_pool[i].last_access_ms < oldest_time) {
            oldest_time = cache_pool[i].last_access_ms;
            victim = i;
        }
    }

    track_slot_t *slot = &cache_pool[victim];

    // 3. Write back victim track if dirty before reusing slot
    if (slot->valid && slot->dirty) {
        if (!hw_write_physical_track(slot->cyl, slot->head, slot->data)) {
            return NULL; // Write error
        }
        slot->dirty = false;
    }

    // 4. Load requested track from floppy into cache slot
    if (!hw_read_physical_track(cyl, head, slot->data)) {
        slot->valid = false;
        return NULL;
    }

    slot->valid          = true;
    slot->dirty          = false;
    slot->cyl            = cyl;
    slot->head           = head;
    slot->last_access_ms = t;
    return slot;
}

// =========================================================================
// Public Read / Write / Flush API for TinyUSB MSC
// =========================================================================
int32_t track_cache_read(uint32_t lba, uint32_t offset, void *buffer, uint32_t bufsize) {
    uint8_t *dst       = (uint8_t *)buffer;
    uint32_t remaining = bufsize;
    uint32_t cur_byte  = lba * SECTOR_SIZE_BYTES + offset;

    while (remaining > 0) {
        uint32_t cur_lba    = cur_byte / SECTOR_SIZE_BYTES;
        uint32_t sec_offset = cur_byte % SECTOR_SIZE_BYTES;

        chs_addr_t chs;
        if (!lba_to_chs(cur_lba, &chs)) {
            return -1; // Out of range
        }

        track_slot_t *slot = get_or_load_track(chs.cyl, chs.head);
        if (!slot) {
            return -1; // Media read failure
        }

        uint32_t track_byte_offset = (chs.sector - 1) * SECTOR_SIZE_BYTES + sec_offset;
        uint32_t chunk = SECTOR_SIZE_BYTES - sec_offset;
        if (chunk > remaining) chunk = remaining;

        memcpy(dst, &slot->data[track_byte_offset], chunk);

        dst       += chunk;
        cur_byte  += chunk;
        remaining -= chunk;
    }

    return (int32_t)bufsize;
}

int32_t track_cache_write(uint32_t lba, uint32_t offset, const uint8_t *buffer, uint32_t bufsize) {
    const uint8_t *src = buffer;
    uint32_t remaining = bufsize;
    uint32_t cur_byte  = lba * SECTOR_SIZE_BYTES + offset;
    uint32_t t         = now_ms();

    while (remaining > 0) {
        uint32_t cur_lba    = cur_byte / SECTOR_SIZE_BYTES;
        uint32_t sec_offset = cur_byte % SECTOR_SIZE_BYTES;

        chs_addr_t chs;
        if (!lba_to_chs(cur_lba, &chs)) {
            return -1;
        }

        track_slot_t *slot = get_or_load_track(chs.cyl, chs.head);
        if (!slot) {
            return -1;
        }

        uint32_t track_byte_offset = (chs.sector - 1) * SECTOR_SIZE_BYTES + sec_offset;
        uint32_t chunk = SECTOR_SIZE_BYTES - sec_offset;
        if (chunk > remaining) chunk = remaining;

        memcpy(&slot->data[track_byte_offset], src, chunk);
        slot->dirty         = true;
        slot->last_dirty_ms = t;

        src       += chunk;
        cur_byte  += chunk;
        remaining -= chunk;
    }

    return (int32_t)bufsize;
}

void track_cache_task(void) {
    uint32_t t = now_ms();
    for (int i = 0; i < TRACK_CACHE_SLOTS; i++) {
        if (cache_pool[i].valid && cache_pool[i].dirty) {
            if ((t - cache_pool[i].last_dirty_ms) >= FLUSH_DELAY_MS) {
                if (hw_write_physical_track(cache_pool[i].cyl, cache_pool[i].head, cache_pool[i].data)) {
                    cache_pool[i].dirty = false;
                }
            }
        }
    }
}

bool track_cache_flush_all(void) {
    bool ok = true;
    for (int i = 0; i < TRACK_CACHE_SLOTS; i++) {
        if (cache_pool[i].valid && cache_pool[i].dirty) {
            if (hw_write_physical_track(cache_pool[i].cyl, cache_pool[i].head, cache_pool[i].data)) {
                cache_pool[i].dirty = false;
            } else {
                ok = false;
            }
        }
    }
    return ok;
}
