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

