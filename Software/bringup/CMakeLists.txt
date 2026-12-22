cmake_minimum_required(VERSION 3.13)

set(PICO_BOARD pico2)
include(pico_sdk_import.cmake)

project(floptini_bringup C CXX ASM)
set(CMAKE_C_STANDARD 11)
set(CMAKE_CXX_STANDARD 17)

pico_sdk_init()

add_executable(floptini_bringup
    main.c
)

target_link_libraries(floptini_bringup
    pico_stdlib
)

# Route printf/getchar over USB CDC instead of hardware UART
pico_enable_stdio_usb(floptini_bringup 1)
pico_enable_stdio_uart(floptini_bringup 0)

pico_add_extra_outputs(floptini_bringup)
