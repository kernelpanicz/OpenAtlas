#!/bin/bash
mount -o remount,rw /
export PATH=/usr/local/bin:/usr/bin:/bin:/usr/local/sbin:/usr/sbin:/sbin
export LD_LIBRARY_PATH=$LD_LIBRARY_PATH:/usr/local/lib
/usr/local/sbin/lldpd &
/usr/local/sbin/lldpcli configure med power pd source pse priority high value 30000
/usr/local/sbin/lldpcli configure dot3 power pd supported enabled paircontrol powerpairs spare class class-4 type 2 source pse priority high requested 25500 allocated 13000
