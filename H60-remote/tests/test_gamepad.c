#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "ax_gamepad.h"
#include "main.h"
#include "dingdong_host.h"

static uint32_t now;
static unsigned output_calls, stops;
static unsigned host_requests;
static uint8_t host_active;
void Host_ResetManual(void)
{
    host_active = 0;
    Robot_ControlMotorServo(0, 0, 0, 0, 0, 1);
}
void Host_GamepadRequest(void) { ++host_requests; }
uint8_t Host_GamepadAllowed(uint8_t active)
{
    if (active) host_active = 0;
    return !host_active;
}
uint32_t Robot_GetMillis(void) { return now; }
void Robot_ControlMotorServo(int16_t l, int16_t r, int8_t p, int8_t y,
                             uint8_t mask, uint8_t stop)
{
    (void)l; (void)r; (void)p; (void)y; (void)mask;
    ++output_calls;
    if (stop) ++stops;
}
static void checksum(uint8_t *p, unsigned n)
{
    unsigned i;
    p[n-1] = 0;
    for (i=0; i<n-1; ++i) p[n-1] += p[i];
}
static void feed(const uint8_t *p, unsigned n)
{
    unsigned i;
    for (i=0; i<n; ++i) GAMEPAD_BT_FeedByte(p[i], now);
}
static void bt(uint8_t *p) { checksum(p,15); feed(p,15); }
static void reset(void)
{
    GamepadControl_Reset(); GAMEPAD_BT_ResetParser();
    output_calls = stops = 0;
}
int main(void)
{
    uint8_t usb[20] = {0,20};
    uint8_t frame[15] = {0xAA,0x55,15,0xA0,1};
    uint8_t status[7] = {0xAA,0x55,7,0xA0,0,0x55};
    unsigned before, i, j;
    int16_t left, right;
    uint8_t hats[9] = {0,1,9,8,10,2,6,4,5};
    reset();
    /* Literal shared X3S/G6S module frames, built from manual pp.9-10.
     * These are protocol fixtures, not captures from physical controllers.
     * Check literal checksums without using the test frame builder. */
    {
        const uint8_t neutral[] = {
            0xAA,0x55,0x0F,0xA0,0x01,0,0,0,0,0,0,0,0,0,0xAF
        };
        const uint8_t select[] = {
            0xAA,0x55,0x0F,0xA0,0x01,0,0,0,0,0,0,4,0,0,0xB3
        };
        const uint8_t disconnect[] = {0xAA,0x55,7,0xA0,0,0xFF,0xA5};
        feed(neutral, sizeof(neutral));
        assert(GamepadControl.source == GAMEPAD_SOURCE_BT);
        assert(GamepadControl.left_mm_s == 0 && GamepadControl.right_mm_s == 0);
        feed(select, sizeof(select));
        assert(GamepadControl.mode == GAMEPAD_MODE_HEAD_DRIVE);
        feed(disconnect, sizeof(disconnect));
        assert(!GamepadControl.connected);
        /* Rebinding from one model to the other needs no parser setting. */
        feed(neutral, sizeof(neutral));
        assert(GamepadControl.source == GAMEPAD_SOURCE_BT);
        assert(GamepadControl.mode == GAMEPAD_MODE_DRIVE);
    }
    reset();
    /* Diagnostic history catches a brief SELECT followed by silence. */
    memset(&GamepadBtDebug, 0, sizeof(GamepadBtDebug));
    frame[11] = 4; bt(frame);
    assert(GamepadBtDebug.select_edges == 1);
    assert(GamepadBtDebug.last_keys[2] == 4);
    bt(frame); assert(GamepadBtDebug.select_edges == 1);
    frame[11] = 0; bt(frame);
    assert(GamepadBtDebug.keys[2] == 0 && GamepadBtDebug.last_keys[2] == 4);
    now += 500; GAMEPAD_Task(now);
    assert(GamepadBtDebug.timeouts == 1 && GamepadBtDebug.select_edges == 1);
    assert(!GamepadControl.connected && GamepadControl.mode == 1);
    assert(GamepadControl.source == GAMEPAD_SOURCE_BT);
    assert(GamepadControl.left_mm_s == 0 && GamepadControl.right_mm_s == 0);
    GAMEPAD_Task(now); assert(GamepadBtDebug.timeouts == 1);
    frame[6] = (uint8_t)-127; bt(frame);
    assert(GamepadControl.mode == 1 && GamepadControl.pitch_deg == -19);
    /* A held SELECT across a timeout must not toggle a second time. */
    frame[11] = 4; bt(frame); assert(GamepadControl.mode == 0);
    before = GamepadBtDebug.select_edges;
    now += 500; GAMEPAD_Task(now); bt(frame);
    assert(GamepadControl.mode == 0 && GamepadBtDebug.select_edges == before);
    frame[11] = 0; bt(frame); frame[11] = 4; bt(frame);
    assert(GamepadControl.mode == 1);
    /* USB may take over after BT timeout; source change resets mode. */
    now += 500; GAMEPAD_Task(now); GAMEPAD_Decode(0, usb, 20);
    assert(GamepadControl.source == GAMEPAD_SOURCE_USB && GamepadControl.mode == 0);
    frame[6] = frame[11] = 0;
    reset();
    /* Legacy USB forward and steering remain unchanged. */
    usb[13] = 127;
    GAMEPAD_Decode(0,usb,20);
    assert(GamepadControl.source == GAMEPAD_SOURCE_USB);
    assert(GamepadControl.left_mm_s == 59 && GamepadControl.right_mm_s == 59);
    left = GamepadControl.left_mm_s; right = GamepadControl.right_mm_s;
    frame[8] = (uint8_t)-127;
    bt(frame);
    assert(GamepadControl.source == GAMEPAD_SOURCE_BT);
    assert(GamepadControl.left_mm_s == left && GamepadControl.right_mm_s == right);
    /* USB reports and USB hotplug cannot overwrite Bluetooth commands. */
    before = output_calls;
    usb[13] = (uint8_t)-127;
    GAMEPAD_Decode(0,usb,20); GAMEPAD_InsertCallback(); GAMEPAD_PullOutCallback();
    assert(output_calls == before);
    /* SELECT edge behaviour, neutral switch stop, and gentle pitch limits. */
    frame[8] = 0; frame[11] = 4; bt(frame);
    assert(GamepadControl.mode == GAMEPAD_MODE_HEAD_DRIVE && GamepadControl.mode_changed);
    before = stops; bt(frame);
    assert(GamepadControl.mode == GAMEPAD_MODE_HEAD_DRIVE && !GamepadControl.mode_changed);
    assert(stops == before);
    frame[11] = 0; frame[5] = 127; frame[6] = (uint8_t)-127; bt(frame);
    assert(GamepadControl.pitch_deg == -19 && GamepadControl.yaw_deg == -60);
    /* D-pad, all mapped buttons and RT/LT order. */
    for (i=0; i<9; ++i) {
        frame[9]=(uint8_t)i; frame[10]=0xDB; frame[11]=0x68;
        frame[12]=73; frame[13]=201; bt(frame);
        assert(GamePad.K1 == (uint8_t)(hats[i] | 0xD0));
        assert(GamePad.K2 == 0xF3 && GamePad.RT == 73 && GamePad.LT == 201);
    }
    /* Invalid length/checksum/type/id/hat never updates control. */
    before=output_calls; frame[14]^=1; feed(frame,15); assert(output_calls==before);
    frame[9]=9; bt(frame); assert(output_calls==before);
    frame[9]=0; frame[3]=0xA1; bt(frame); assert(output_calls==before);
    frame[3]=0xA0; frame[4]=2; bt(frame); assert(output_calls==before);
    frame[4]=1;
    for (i=0;i<256;++i) {
        uint8_t bad[]={0xAA,0x55,(uint8_t)i};
        GAMEPAD_BT_ResetParser(); feed(bad,3);
    }
    /* Resynchronize after noise, overlapping AA, truncated and corrupt frames. */
    GAMEPAD_BT_ResetParser(); GAMEPAD_BT_FeedByte(0xAA,now); bt(frame);
    assert(output_calls > before);
    for (i=1;i<15;++i) {
        GAMEPAD_BT_ResetParser(); feed(frame,i); before=output_calls;
        bt(frame); bt(frame); assert(output_calls>before);
    }
    /* Disconnect stops active BT; connect notification never drives. */
    status[5]=0xFF; checksum(status,7); feed(status,7);
    assert(!GamepadControl.connected && GamepadControl.source==0);
    before=output_calls; status[5]=0x55; checksum(status,7); feed(status,7);
    assert(output_calls==before && !GamepadControl.connected);
    /* Fallback after 500 ms, preserving USB SELECT semantics. */
    bt(frame); now+=499; GAMEPAD_Task(now); assert(GamepadControl.connected);
    now++; GAMEPAD_Task(now); assert(!GamepadControl.connected);
    usb[2]=GP_KEY1_SELECT; GAMEPAD_Decode(0,usb,20);
    assert(GamepadControl.source==GAMEPAD_SOURCE_USB && GamepadControl.mode==1);
    before=stops; GAMEPAD_Decode(0,usb,20); assert(stops==before);
    status[5]=0xFF; checksum(status,7); feed(status,7);
    assert(GamepadControl.source==GAMEPAD_SOURCE_USB);
    /* Tick wrap and all signed byte values; sanitizers check parser bounds. */
    now=0xFFFFFF00U; bt(frame); now+=500; GAMEPAD_Task(now);
    assert(!GamepadControl.connected);
    for (i=0;i<256;++i) {
        frame[5]=frame[6]=frame[7]=frame[8]=(uint8_t)i; bt(frame);
        assert(GamepadControl.left_mm_s>=-120 && GamepadControl.left_mm_s<=120);
        assert(GamepadControl.right_mm_s>=-120 && GamepadControl.right_mm_s<=120);
        assert(GamepadControl.pitch_deg>=-20 && GamepadControl.pitch_deg<=20);
    }
    reset();
    for (i=0;i<1000;++i) {
        for (j=0;j<19;++j) GAMEPAD_BT_FeedByte((uint8_t)(i*31+j*17),now);
        now+=100; before=output_calls; bt(frame); assert(output_calls>before);
    }
    /* Neutral USB and BT reports cannot replace host wheel targets. */
    reset(); memset(usb, 0, sizeof(usb)); usb[1] = 20;
    GAMEPAD_Decode(0, usb, 20);
    host_active = 1; before = output_calls;
    GAMEPAD_Decode(0, usb, 20);
    assert(host_active && output_calls == before);
    usb[13] = 60; GAMEPAD_Decode(0, usb, 20);
    assert(!host_active && output_calls > before);
    reset(); memset(frame, 0, sizeof(frame));
    frame[0]=0xAA; frame[1]=0x55; frame[2]=15; frame[3]=0xA0; frame[4]=1;
    bt(frame); host_active = 1; before = output_calls;
    bt(frame); assert(host_active && output_calls == before);
    now += 500; GAMEPAD_Task(now);
    assert(host_active && output_calls == before);
    /* A held START requests only once; simultaneous movement never requests. */
    reset(); GAMEPAD_Decode(0, usb, 20); usb[13] = 0;
    GAMEPAD_Decode(0, usb, 20); before = host_requests;
    usb[2] = GP_KEY1_START; GAMEPAD_Decode(0, usb, 20);
    GAMEPAD_Decode(0, usb, 20); assert(host_requests == before + 1);
    usb[2] = 0; GAMEPAD_Decode(0, usb, 20);
    usb[2] = GP_KEY1_START; usb[13] = 60; GAMEPAD_Decode(0, usb, 20);
    assert(host_requests == before + 1);
    puts("PASS: USB/BT mapping, gentle manual limits, START, host arbitration, timeout and parser recovery");
    return 0;
}
