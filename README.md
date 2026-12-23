# floptini
Open Source USB to Floppy Drive Controller for Retrobrewcomputers &amp; hobbyists

Help Wanted: PC and Raspberry Pi Pico 2 (RP2350) software writers to write code for prototype USB to FDC module.  

Note: there is only minimal, notional software for this project right now so if you plan to help with software expect to start at the beginning.  Raspberry Pi Pico 2 (RP2350) experience would be beneficial

My intent is for this to be an ad-hoc team project with members having various specialities like software, firmware, hardware, disk formats, etc.

If you want to join up then you can post in the discussions on this repo or contact me on retrobrewcomputers.org

There is a thread on retrobrewcomputers.org forum discussing the topic of USB to FDC devices

https://www.retrobrewcomputers.org/forum/index.php?t=msg&th=212&start=0&

Later thread on generic USB to 3.5" floppy replacement circuits

https://www.retrobrewcomputers.org/forum/index.php?t=msg&th=824&start=0&

Initial hardware is designed and ready to go to PCB manufacturing.  

Assuming others join the project for writing software I will order some prototype PCBs and distribute.

If you see the hardware design needs changes or things which would make it more usable please post in discussions.

# FAQ

Why using mostly through-hole components with only a few exceptions?  Fair question.  I choose through-hole mostly for the prototype hardware phase.  Assuming development matures and software is written then hardware can be easily updated to SMD.  All the current components are available in SMD versions.  SMD could potentially could reduce PCB size dramatically but until we are sure the hardware is functioning 100% it is much easier to update PCB with through-hole components than SMD

How much do the PCBs cost?  No cost for people willing to write software.  Assuming sufficient interest to proceed with the project I will order PCBs and ship one to you for your build.  The board construction is simple enough most any hobbyist should be able to build it and the parts are commonly available.  If for some reason you cannot build your own please contact me to make arrangements for a pre-built board.

Note: the initial project was designed using the current version of KiCAD 10 so using the project requires some conversion to newer KiCAD standards and formats.  Not a showstopper but some work required.

Note: this project as been revived recently (Dec 2026) and I hope it continues.  If you are interested in adopting Floptini and doing your own build and test, please do and post your results.  There is a long standing retrocomputer community need for a general purpose USB to floppy interface (Shugart Minidisk Floppy 34-pin) rather than those cheap USB to 3.5" floppy drives that are only good for 1.44MB formatted IBM HD disks.  Floppy disks forever!
