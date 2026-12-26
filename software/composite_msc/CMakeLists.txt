cmake_minimum_required(VERSION 3.13)

include(pico_sdk_import.cmake)

project(floptini_composite_msc C CXX ASM)
set(CMAKE_C_STANDARD 11)
set(CMAKE_CXX_STANDARD 17)

set(PICO_BOARD pico2)
set(PICO_PLATFORM rp2350-arm-s)

pico_sdk_init()

add_executable(floptini_composite_msc
    main.c
    usb_descriptors.c
    track_cache.c
    mfm_codec.c
    pio_flux.c
    floppy_drive.c
)

pico_generate_pio_header(floptini_composite_msc ${CMAKE_CURRENT_LIST_DIR}/flux_io.pio)

target_include_directories(floptini_composite_msc PRIVATE
    ${CMAKE_CURRENT_LIST_DIR}
)

target_compile_definitions(floptini_composite_msc PRIVATE
    PICO_RP2350_PSRAM_CS_PIN=47
)

target_link_libraries(floptini_composite_msc
    pico_stdlib
    hardware_pio
    hardware_dma
    tinyusb_device
    tinyusb_board
)

# Disable default pico_stdio_usb (custom CDC+MSC descriptors handle USB)
pico_enable_stdio_usb(floptini_composite_msc 0)
pico_enable_stdio_uart(floptini_composite_msc 0)

pico_add_extra_outputs(floptini_composite_msc)
