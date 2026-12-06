#ifndef DINGDONG_HOST_H
#define DINGDONG_HOST_H
#include "stm32f4xx.h"

void Host_Init(void);
void Host_Task(void);
void Host_ResetManual(void);
/* A fresh START press requests host control for at most two seconds. */
void Host_GamepadRequest(void);
/* Called only for valid gamepad reports. Active input always takes control. */
uint8_t Host_GamepadAllowed(uint8_t active);
/* Called from the existing 50 ms motor timer on command timeout. */
void Host_OnTimeout(void);
uint32_t Robot_Millis(void);
void Robot_ReadSpeed(int16_t *left, int16_t *right);
#endif
