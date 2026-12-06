#include "h60_rgb.h"

#define COMMAND_TIMEOUT_MS 2000u

static int apply(H60Rgb *rgb, uint8_t red, uint8_t green, uint8_t blue)
{
    if (rgb->valid && rgb->red == red && rgb->green == green && rgb->blue == blue) {
        return 0;
    }
    if (rgb->fill(red, green, blue) != 0) {
        return -1;
    }
    rgb->red = red;
    rgb->green = green;
    rgb->blue = blue;
    rgb->valid = 1;
    return 0;
}

void h60_rgb_init(H60Rgb *rgb, H60RgbFill fill, uint32_t now_ms)
{
    *rgb = (H60Rgb){.fill = fill, .last_command_ms = now_ms};
    (void)apply(rgb, 255u, 192u, 80u);
}

uint8_t h60_rgb_set(H60Rgb *rgb, const uint8_t *payload, size_t size, uint32_t now_ms)
{
    if (payload == NULL || size != 3u) {
        return 1u;
    }
    if (apply(rgb, payload[0], payload[1], payload[2]) != 0) {
        return 2u;
    }
    rgb->last_command_ms = now_ms;
    return 0u;
}

void h60_rgb_tick(H60Rgb *rgb, uint32_t now_ms)
{
    if ((uint32_t)(now_ms - rgb->last_command_ms) >= COMMAND_TIMEOUT_MS) {
        (void)apply(rgb, 255u, 192u, 80u);
    }
}
