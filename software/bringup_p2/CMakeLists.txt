cmake_minimum_required(VERSION 3.13)

set(PICO_BOARD pico2)
set(PICO_PLATFORM rp2350-arm-s)
include(pico_sdk_import.cmake)

project(floptini_bringup_p2 C CXX ASM)
set(CMAKE_C_STANDARD 11)
set(CMAKE_CXX_STANDARD 17)

pico_sdk_init()

add_executable(floptini_bringup_p2
    main.c
    p2_flux.c
    p2_tests.c
    ${CMAKE_CURRENT_LIST_DIR}/../common/floptini_hw.c
)

pico_generate_pio_header(floptini_bringup_p2
    ${CMAKE_CURRENT_LIST_DIR}/floptini_flux.pio
)

target_include_directories(floptini_bringup_p2 PRIVATE
    ${CMAKE_CURRENT_LIST_DIR}
    ${CMAKE_CURRENT_LIST_DIR}/../common
)

target_link_libraries(floptini_bringup_p2
    pico_stdlib
    hardware_pio
    hardware_clocks
)

# Route printf/getchar over USB CDC instead of hardware UART
pico_enable_stdio_usb(floptini_bringup_p2 1)
pico_enable_stdio_uart(floptini_bringup_p2 0)

pico_add_extra_outputs(floptini_bringup_p2)

