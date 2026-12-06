#ifndef H60_RGB_H
#define H60_RGB_H

#include <stddef.h>
#include <stdint.h>

#define H60_CMD_SET_RGB 0x18u

/* Queue an update for every pixel on the S6 strip. Return 0 if accepted. */
typedef int (*H60RgbFill)(uint8_t red, uint8_t green, uint8_t blue);

typedef struct {
    H60RgbFill fill;
    uint32_t last_command_ms;
    uint8_t red, green, blue;
    uint8_t valid;
} H60Rgb;

void h60_rgb_init(H60Rgb *rgb, H60RgbFill fill, uint32_t now_ms);
/* Returns a protocol status byte: 0 success, 1 invalid payload, 2 output busy. */
uint8_t h60_rgb_set(H60Rgb *rgb, const uint8_t *payload, size_t size, uint32_t now_ms);
void h60_rgb_tick(H60Rgb *rgb, uint32_t now_ms);

#endif
