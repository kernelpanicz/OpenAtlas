@ Minimal libcoma.so.1 stub for hardware/DSP helper functions used by IPSpeaker.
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

STUB COMA_Service_CreateEndpoint
STUB COMA_Service_DeleteEndpoint
STUB COMA_Service_RegisterCallback
STUB COMA_Service_SendMsg
STUB wiAddMcastMac
STUB wiDevSN
STUB wiGPIODirection
STUB wiGPIOGet
STUB wiGPIOSet
STUB wiInit_RTP
STUB wiInit_RTP_Exit
STUB wiLCDBacklightLevel
STUB wiLEDSet
STUB wiLoopback_Exit
STUB wiLoopback_Mode
STUB wiMerge_RTP_Stream
STUB wiPlayback_Set_RTP_Levels
STUB wiPowerSource
STUB wiRtp_Get_Playback_Report
STUB wiRtp_Get_Playback_Stats
STUB wiSPI_DataTransfer
STUB wiSet_Aplay_Output
STUB wiSet_Aplay_Output_Exit
STUB wiSet_Input_Levels
STUB wiSet_Main_SPK_Output_Gain
STUB wiSet_Output_Levels
STUB wiStart_RTP_Capture_Stream
STUB wiStart_RTP_Playback_Stream
STUB wiStop_RTP_Capture_Stream
STUB wiStop_RTP_Playback_Stream
STUB wiVLANNone
