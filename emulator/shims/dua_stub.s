@ Minimal libdua.so.1 stub for the DUA DSP interface used by IPSpeaker.
.arm
.syntax unified
.macro STUB name
.text
.global \name
.type \name, %function
\name:
    mov r0, #0
    bx lr
.size \name, .-\name
.endm

STUB duasync_init
STUB p_duascsync_UnitAllocateReq
STUB p_duascsync_UnitSetReq
STUB p_duasync_ConnDeleteReq
STUB p_duasync_UnitAllocateReq
STUB p_duasync_UnitConnectReq
STUB p_duasync_UnitDisconnectReq
STUB p_duasync_UnitFreeReq
STUB p_duasync_UnitGetReq
STUB p_duasync_UnitSetReq
