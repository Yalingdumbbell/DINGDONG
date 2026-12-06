#ifndef REMOTE_LIGHT_H
#define REMOTE_LIGHT_H
#include <stdint.h>

/* S6 signal is PB9 on the H60 manual page 18. Data after the physical
 * strip length is ignored. Raise this limit for strips longer than 64. */
#define REMOTE_LIGHT_LED_COUNT 64U
void RemoteLight_Init(void);
void RemoteLight_Set(uint8_t red, uint8_t green, uint8_t blue);
void RemoteLight_Task(void);
#endif
