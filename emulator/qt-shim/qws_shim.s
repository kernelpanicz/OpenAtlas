@ Minimal ARM shim so libQtGuiE.so.4 (device Qt/Embedded name) can be
@ satisfied by Debian's libQtGui.so.4.  The only missing symbol is
@ QWidget::qwsEvent(QWSEvent*).
.syntax unified
.arm
.text
.align 2
.global _ZN7QWidget8qwsEventEP8QWSEvent
.type _ZN7QWidget8qwsEventEP8QWSEvent, %function
_ZN7QWidget8qwsEventEP8QWSEvent:
    mov r0, #0
    bx lr
.size _ZN7QWidget8qwsEventEP8QWSEvent, .-_ZN7QWidget8qwsEventEP8QWSEvent
