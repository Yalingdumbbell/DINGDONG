/**			                                                    
		   ____                    _____ _______ _____       XTARK@塔克创新
		  / __ \                  / ____|__   __|  __ \ 
		 | |  | |_ __   ___ _ __ | |       | |  | |__) |
		 | |  | | '_ \ / _ \ '_ \| |       | |  |  _  / 
		 | |__| | |_) |  __/ | | | |____   | |  | | \ \ 
		  \____/| .__/ \___|_| |_|\_____|  |_|  |_|  \_\
				| |                                     
				|_|                OpenCTR   机器人控制器
									 
  ****************************************************************************** 
  *           
  * 版权所有： XTARK@塔克创新  版权所有，盗版必究
  * 公司网站： www.xtark.cn   www.tarkbot.com
  * 淘宝店铺： https://xtark.taobao.com  
  * 塔克微信： 塔克创新（关注公众号，获取最新更新资讯）
  *      
  ******************************************************************************
  * @作  者  塔克创新团队（XTARK）
  * @内  容  USB手柄函数文件
  *
  ******************************************************************************
  * @说  明
  * 
  ******************************************************************************
  */

#include "ax_gamepad.h"
#include "usbh_hid.h"
#include "main.h"
#include "dingdong_host.h"
#include <string.h>
#include <stdio.h>


//手柄摇杆键值结构体
GAMEPAD_Type_t GamePad;
GamepadBtDiagnostics GamepadBtDebug;
static uint32_t gamepad_last_report_ms;

/* Called only from the foreground USB/UART processing paths. */
void GAMEPAD_Task(uint32_t now_ms)
{
    if (GamepadControl.connected &&
        (uint32_t)(now_ms - gamepad_last_report_ms) >= ROBOT_REPORT_TIMEOUT_MS) {
        if (GamepadControl.source == GAMEPAD_SOURCE_BT) {
            ++GamepadBtDebug.timeouts;
            /* Some modules report only changes. Silence stops output, but
             * must not erase the selected mode, calibrated center or SELECT
             * edge state. Explicit disconnect/source changes still reset. */
            memset(&GamePad, 0, sizeof(GamePad));
            GamepadControl.connected = 0;
            GamepadControl.mode_changed = 0;
            GamepadControl.left_mm_s = GamepadControl.right_mm_s = 0;
            GamepadControl.pitch_deg = GamepadControl.yaw_deg = 0;
            /* BT silence must not overwrite valid X5 commands. */
            if (Host_GamepadAllowed(0))
                Robot_ControlMotorServo(0, 0, 0, 0, 0, 1);
        } else {
            GamepadControl_Reset();
        }
    }
}

static void GamepadAcceptSource(uint8_t source, uint32_t now_ms)
{
    if (GamepadControl.source != source)
        GamepadControl_Reset();
    GamepadControl.source = source;
    gamepad_last_report_ms = now_ms;
}


/**
  * @简  述  手柄设备插入函数
  * @参  数  无
  * @返回值  无
  */
void GAMEPAD_InsertCallback(void)
{
    if (GamepadControl.source != GAMEPAD_SOURCE_BT)
        GamepadControl_Reset();
	//添加插入手柄动作


	//printf("插入USB \r\n");
}


/**
  * @简  述  手柄设备拔出
  * @参  数  无
  * @返回值  无
  */
void GAMEPAD_PullOutCallback(void)
{
    if (GamepadControl.source != GAMEPAD_SOURCE_BT)
        GamepadControl_Reset();
	//添加拔出手柄动作


	//printf("拔出USB \r\n");
}


/**
  * @简  述  游戏手柄数据解码
  * @参  数  无
  * @返回值  无
  */
/* XInput Y is positive up; PS2 Y is positive down. Saturate -128. */
static uint8_t GamepadAxisToPs2(int8_t value, uint8_t invert)
{
    int axis = invert ? 128 - (int)value : 128 + (int)value;
    if (axis > 255) axis = 255;
    return (uint8_t)axis;
}

void GAMEPAD_Decode(USBH_HandleTypeDef *phost,uint8_t* buffer,uint8_t datalen)
{
    uint32_t now_ms = Robot_GetMillis();
    (void)phost;
    /* Only the 20-byte input report contains stick/button state. */
    if (buffer == NULL || datalen < 20 || buffer[0] != 0 || buffer[1] != 20)
        return;
	//
    GAMEPAD_Task(now_ms);
    if (GamepadControl.source == GAMEPAD_SOURCE_BT && GamepadControl.connected) return;
    GamepadAcceptSource(GAMEPAD_SOURCE_USB, now_ms);
	GamePad.K1 = buffer[2];
	GamePad.K2 = buffer[3];	
	GamePad.LT = buffer[4];
	GamePad.RT = buffer[5];	
	GamePad.LX = (int8_t)buffer[7];
	GamePad.LY = (int8_t)buffer[9];
	GamePad.RX = (int8_t)buffer[11];
	GamePad.RY = (int8_t)buffer[13];
    GAMEPAD_Control();
    /* No blocking printf in the USB report path. */
}



/******************* (C) 版权 2026 XTARK **************************************/

/* PS2 control semantics, adapted to USB input. */
GamepadControlOutput GamepadControl;
static uint8_t last_select;
static uint8_t last_start, start_ready;
static uint8_t center_x = 128, center_y = 128;

static int16_t clamp(int value, int limit)
{
    if (value > limit) return (int16_t)limit;
    if (value < -limit) return (int16_t)-limit;
    return (int16_t)value;
}

static int16_t axis_speed(uint8_t axis, uint8_t center, int deadband, int max)
{
    int delta = (int)center - axis;
    if (delta >= -deadband && delta <= deadband) return 0;
    return clamp(delta * max / 128, max);
}

static int8_t axis_degree(uint8_t axis, int max)
{
    int delta = (int)axis - 128;
    if (delta >= -8 && delta <= 8) return 0;
    return (int8_t)(delta * max / (delta < 0 ? 128 : 127));
}

void GamepadControl_Reset(void)
{
    memset(&GamePad, 0, sizeof(GamePad));
    memset(&GamepadControl, 0, sizeof(GamepadControl));
    last_select = last_start = start_ready = 0;
    center_x = center_y = 128;
    Host_ResetManual();
}

/**
 * Wireless USB gamepad control function.
 *
 * Mode 0: left stick X steers; right stick Y drives forward/backward.
 * Mode 1: left stick controls S1/S2 head servos; right stick drives.
 * SELECT switches modes. The switching report stops motors and centers servos.
 */
void GAMEPAD_Control(void)
{
    uint8_t lx = GamepadAxisToPs2(GamePad.LX, 0);
    uint8_t ly = GamepadAxisToPs2(GamePad.LY, 1);
    uint8_t rx = GamepadAxisToPs2(GamePad.RX, 0);
    uint8_t ry = GamepadAxisToPs2(GamePad.RY, 1);
    uint8_t select_pressed = (GamePad.K1 & GP_KEY1_SELECT) != 0;
    uint8_t start_pressed = (GamePad.K1 & GP_KEY1_START) != 0;
    uint8_t other_active;
    int linear, turn;
    uint8_t servo_enable_mask = 0;

    GamepadControl.connected = 1;
    GamepadControl.mode_changed = 0;

    other_active = (GamePad.K1 & (uint8_t)~GP_KEY1_START) || GamePad.K2 ||
        GamePad.LT > 16 || GamePad.RT > 16 ||
        GamePad.LX > 16 || GamePad.LX < -16 ||
        GamePad.LY > 16 || GamePad.LY < -16 ||
        GamePad.RX > 16 || GamePad.RX < -16 ||
        GamePad.RY > 16 || GamePad.RY < -16;
    /* Only a fresh START press alone requests X5 ownership. */
    if (!start_pressed) start_ready = 1;
    if (start_pressed && !last_start && start_ready && !other_active)
        Host_GamepadRequest();
    last_start = start_pressed;
    if (!Host_GamepadAllowed(other_active)) return;

    /* Rising-edge detection prevents one long press switching repeatedly. */
    if (select_pressed && !last_select) {
        if (GamepadControl.source == GAMEPAD_SOURCE_BT)
            ++GamepadBtDebug.select_edges;
        GamepadControl.mode ^= 1;
        GamepadControl.mode_changed = 1;
        GamepadControl.left_mm_s = GamepadControl.right_mm_s = 0;
        GamepadControl.pitch_deg = GamepadControl.yaw_deg = 0;
        if (GamepadControl.mode == GAMEPAD_MODE_HEAD_DRIVE) {
            center_x = rx;
            center_y = ry;
        }
        last_select = select_pressed;
        Robot_ControlMotorServo(0, 0, 0, 0, 0, 1);
        return;
    }
    last_select = select_pressed;

    if (GamepadControl.mode == GAMEPAD_MODE_HEAD_DRIVE) {
        /* Left stick: gentle S1 pitch and configurable S2 yaw. */
        GamepadControl.pitch_deg = axis_degree(ly, GAMEPAD_PITCH_MAX);
        GamepadControl.yaw_deg = -axis_degree(lx, GAMEPAD_YAW_MAX);
        /* Arm each servo only after its stick first requests movement. */
        if (GamepadControl.pitch_deg != 0)
            servo_enable_mask |= ROBOT_SERVO_PITCH_UPDATE;
        if (GamepadControl.yaw_deg != 0)
            servo_enable_mask |= ROBOT_SERVO_YAW_UPDATE;
        /* Right stick: differential drive, using calibrated neutral point. */
        linear = axis_speed(ry, center_y,
                            GAMEPAD_HEAD_DRIVE_DEADBAND,
                            GAMEPAD_LINEAR_MAX);
        /* Straight corridor: ignore the small horizontal movement that is
         * unavoidable while pushing the same stick forward or backward. */
        if (((int)rx - center_x) >= -GAMEPAD_HEAD_STRAIGHT_DEADBAND &&
            ((int)rx - center_x) <=  GAMEPAD_HEAD_STRAIGHT_DEADBAND) {
            turn = 0;
        } else {
            turn = axis_speed(rx, center_x,
                              GAMEPAD_HEAD_STRAIGHT_DEADBAND,
                              GAMEPAD_TURN_MAX);
        }
        if (linear < 0) turn = -turn;
    } else {
        /* Default drive mode: left X steers, right Y drives. */
        GamepadControl.pitch_deg = GamepadControl.yaw_deg = 0;
        linear = axis_speed(ry, 128, GAMEPAD_DRIVE_DEADBAND,
                            GAMEPAD_LINEAR_MAX);
        turn = axis_speed(lx, 128, GAMEPAD_DRIVE_DEADBAND,
                          GAMEPAD_TURN_MAX);
    }

    /* Differential-drive mixing. Positive wheel speed means forward. */
    GamepadControl.left_mm_s = clamp(linear - turn, GAMEPAD_MANUAL_WHEEL_MAX);
    GamepadControl.right_mm_s = clamp(linear + turn, GAMEPAD_MANUAL_WHEEL_MAX);

    /* Actual output: MA/MB wheel targets and S1/S2 servo angles. */
    Robot_ControlMotorServo(GamepadControl.left_mm_s,
                            GamepadControl.right_mm_s,
                            GamepadControl.pitch_deg,
                            GamepadControl.yaw_deg,
                            servo_enable_mask, 0);
}

/* SOB1/SBTCOM1 X-Protocol: AA 55 len A0 type payload checksum.
 * The checksum is the low byte of the sum of ALL preceding frame bytes.
 * Shared by X3S and G6S: the module normalizes both controllers and sends
 * no model identifier. No model selection or separate parser is needed.
 * See module manual V1.0, pp.8-10. These are not raw Bluetooth HID reports.
 */
static uint8_t bt_frame[15];
static uint8_t bt_used;
static uint32_t bt_byte_ms;

void GAMEPAD_BT_ResetParser(void)
{
    bt_used = 0;
}

void GAMEPAD_BT_Disconnect(void)
{
    if (GamepadControl.source == GAMEPAD_SOURCE_BT)
        GamepadControl_Reset();
}

static int8_t GamepadBtY(uint8_t raw)
{
    int value = raw < 128 ? (int)raw : (int)raw - 256;
#if GAMEPAD_BT_Y_POSITIVE_DOWN
    value = -value;
#endif
    if (value > 127) value = 127;
    if (value < -128) value = -128;
    return (int8_t)value;
}

static void GamepadBtFrame(uint32_t received_ms)
{
    static const uint8_t hat[9] = {
        0, GP_KEY1_UP, GP_KEY1_UP | GP_KEY1_RIGHT, GP_KEY1_RIGHT,
        GP_KEY1_DOWN | GP_KEY1_RIGHT, GP_KEY1_DOWN,
        GP_KEY1_DOWN | GP_KEY1_LEFT, GP_KEY1_LEFT,
        GP_KEY1_UP | GP_KEY1_LEFT
    };
    uint8_t b2, b3;
    if (bt_frame[3] != 0xA0) return;
    if (bt_frame[2] == 7 && bt_frame[4] == 0) {
        /* A connect notification is not an input report and must not move
         * the robot or keep a stale movement command alive. */
        if (bt_frame[5] == 0xFF || bt_frame[5] == 0x55)
            GAMEPAD_BT_Disconnect();
        return;
    }
    if (bt_frame[2] != 15 || bt_frame[4] != 1 || bt_frame[9] > 8)
        return;
    GamepadAcceptSource(GAMEPAD_SOURCE_BT, received_ms);
    GamepadBtDebug.seen = 1;
    memcpy(GamepadBtDebug.keys, &bt_frame[9], 3);
    if (bt_frame[9] || bt_frame[10] || bt_frame[11])
        memcpy(GamepadBtDebug.last_keys, &bt_frame[9], 3);
    b2 = bt_frame[10];
    b3 = bt_frame[11];
    GamePad.LX = (int8_t)bt_frame[5];
    GamePad.LY = GamepadBtY(bt_frame[6]);
    GamePad.RX = (int8_t)bt_frame[7];
    GamePad.RY = GamepadBtY(bt_frame[8]);
    GamePad.K1 = hat[bt_frame[9]];
    if (b3 & 0x04) GamePad.K1 |= GP_KEY1_SELECT;
    if (b3 & 0x08) GamePad.K1 |= GP_KEY1_START;
    if (b3 & 0x20) GamePad.K1 |= GP_KEY1_LJOY;
    if (b3 & 0x40) GamePad.K1 |= GP_KEY1_RJOY;
    GamePad.K2 = 0;
    if (b2 & 0x01) GamePad.K2 |= GP_KEY2_A;
    if (b2 & 0x02) GamePad.K2 |= GP_KEY2_B;
    if (b2 & 0x08) GamePad.K2 |= GP_KEY2_X;
    if (b2 & 0x10) GamePad.K2 |= GP_KEY2_Y;
    if (b2 & 0x40) GamePad.K2 |= GP_KEY2_L1;
    if (b2 & 0x80) GamePad.K2 |= GP_KEY2_R1;
    GamePad.RT = bt_frame[12];
    GamePad.LT = bt_frame[13];
    GAMEPAD_Control();
}

void GAMEPAD_BT_FeedByte(uint8_t byte, uint32_t received_ms)
{
    uint8_t i, sum, length;
    /* Discard interrupted frames; USB delays cannot turn old bytes into
     * fresh control because UART bytes carry their actual receive time. */
    if ((uint32_t)(received_ms - bt_byte_ms) >= 100U) bt_used = 0;
    bt_byte_ms = received_ms;
    bt_frame[bt_used++] = byte;
    while (bt_used) {
        if (bt_frame[0] != 0xAA) goto discard_first;
        if (bt_used < 2) return;
        if (bt_frame[1] != 0x55) goto discard_first;
        if (bt_used < 3) return;
        length = bt_frame[2];
        if (length != 7 && length != 15) goto discard_first;
        if (bt_used < length) return;
        sum = 0;
        for (i = 0; i < length - 1; ++i) sum += bt_frame[i];
        if (sum != bt_frame[length - 1]) goto discard_first;
        GamepadBtFrame(received_ms);
        bt_used -= length;
        memmove(bt_frame, bt_frame + length, bt_used);
        continue;
    discard_first:
        --bt_used;
        memmove(bt_frame, bt_frame + 1, bt_used);
    }
}
