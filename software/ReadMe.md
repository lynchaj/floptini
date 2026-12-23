# floptini software folder

This folder is for floptini software such as PC driver, Raspberry Pi Pico 2 (RP2350) firmware, etc.

The goal of the floptini project is to use entirely free and open source software to produce free and 
open source floptini software and firmware.

The primary tools for software development are:

Raspberry Pi Pico C/C++ SDK (v2.0+) with TinyUSB and PIO assembly, built either via the VS Code Raspberry Pi Pico extension or directly from the Debian 13 command line.



The top-level strategy of the software development:
1. immediate goal of building a menu driven application to verify floptini functionality with the Pico, HAT, and floppy drive
2. mid-term goal of creating Pico firmware to provide floppy and disk primitives like a floppy disk controller (i.e. NEC765)
3. long-term goal of creating a desktop PC application to use the firmware to provide functionality
	- exercise basic disk functions like seek a track, home, check write protect, read/write a track, format disk, etc.
	- imaging of disks
	- sector level manipulation of data and metadata
4. stretch goal of creating desktop PC driver to allow mounting of disks like regular mass storage devices to exchange data

Below are the command line instructions to build your Debian Linux 13 amd64 environment for the floptini software



Here is a complete, step-by-step replication guide covering every Debian Linux package, SDK repository, build tool, permission rule, and verification command needed to build and flash the floptini RP2350 bring-up firmware.

Floptini RP2350 Firmware Build & Bring-Up Setup (Debian Linux)


1. System Packages (apt)

Install the ARM cross-compiler toolchain, CMake build system, USB libraries (for picotool), Git, and minicom for the USB serial console:
bash
sudo apt update \
sudo apt install -y \
    build-essential \
    cmake \
    git \
    pkg-config \
    gcc-arm-none-eabi \
    libnewlib-arm-none-eabi \
    libstdc++-arm-none-eabi-newlib \
    libusb-1.0-0-dev \
    minicom

• What each piece does:
	• gcc-arm-none-eabi, libnewlib-arm-none-eabi, libstdc++-arm-none-eabi-newlib: Cross-compiles C/C++ code for the RP2350 Arm Cortex-M33 cores.
	• cmake, build-essential, pkg-config: Configures and builds both the Pico firmware and host utilities.
	• libusb-1.0-0-dev: Required by picotool to communicate with the Pico 2 over USB.
	• minicom: Serial terminal used to interact with the bring-up menu over USB CDC (/dev/ttyACM0).

2. Raspberry Pi Pico C/C++ SDK (pico-sdk)

Clone the official pico-sdk (v2.0.0 or later is required for RP2350 / pico2 support) and initialize its submodules—specifically tinyusb (for USB serial/mass storage) and mbedtls (required by picotool for RP2350 binary signing):
bash
cd ~
git clone -b master https://github.com
cd ~/pico-sdk
git submodule update --init

Export PICO_SDK_PATH permanently in ~/.bashrc so CMake always locates the SDK:
bash
echo 'export PICO_SDK_PATH=~/pico-sdk' >> ~/.bashrc
source ~/.bashrc

3. Build & Install picotool

picotool inspects .uf2/.elf binaries offline and flashes/reboots the Pico 2 over USB without needing to unplug the cable:
bash
cd ~
git clone https://github.com
cd ~/picotool
mkdir -p build && cd build
cmake ..
make -j$(nproc)
sudo make install

Note: Running sudo make install installs both /usr/local/bin/picotool and the CMake helper scripts that pico-sdk expects during .uf2 generation.

4. Linux Permissions (udev Rules & Serial Group)

Configure non-root USB access for flashing (picotool) and serial terminal communication (minicom):
	1. Install udev rules for BOOTSEL / picotool access:bash
sudo cp ~/picotool/udev/60-picotool.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules && sudo udevadm trigger
Use code with caution.
(If 60-picotool.rules is not present in your clone, copy 99-picotool.rules from the same udev/ directory.)

	2. Add your user to the dialout group for /dev/ttyACM0 access:bash
sudo usermod -aG dialout $USER
Use code with caution.
(Log out and log back in once for the new group membership to take effect.)

5. Building & Verifying the Bring-Up Firmware

Each firmware subproject directory (such as Software/bringup/) requires three files before running CMake:
• CMakeLists.txt (configured with set(PICO_BOARD pico2) and pico_enable_stdio_usb(... 1))
• main.c
• pico_sdk_import.cmake (copied from $PICO_SDK_PATH/external/pico_sdk_import.cmake)

	1. Compile the .uf2 binary:bash
cd ~/Projects/floptini/Software/bringup
mkdir -p build && cd build
cmake ..
make -j$(nproc)

	2. Verify the build offline (no Pico 2 required):bash
picotool info floptini_bringup.uf2

Expected output confirms target chip: RP2350, family ID 'rp2350-arm-s', and features: USB stdin / stdout.

	3. Flash to Pico 2 and open the bring-up menu:
Hold BOOTSEL while plugging in the Pico 2, then run:bash
picotool load -f floptini_bringup.uf2
picotool reboot
minicom -b 115200 -o -D /dev/ttyACM0

6. Common Troubleshooting Checklist

• Unknown CMake command "pico_sdk_init" or missing pico_sdk_import.cmake: Ensure pico_sdk_import.cmake is copied into the same folder as CMakeLists.txt, delete everything inside build/ (rm -rf build/*), and re-run cmake .. from inside build/.
• CMake fails finding mbedtls when building picotool: Run cd $PICO_SDK_PATH && git submodule update --init lib/mbedtls.
• No accessible RP-series devices in BOOTSEL mode were found: Confirm the Pico 2 was plugged in while holding the BOOTSEL button and verify /etc/udev/rules.d/60-picotool.rules is installed.
• minicom: cannot open /dev/ttyACM0: Permission denied: Confirm groups includes dialout and log out/in if recently added.


