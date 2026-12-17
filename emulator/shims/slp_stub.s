@ Minimal libslp.so.1 stub so IPSpeaker can start without an SLP daemon.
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

STUB SLPOpen
STUB SLPClose
STUB SLPFindSrvs
