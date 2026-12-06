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
  * @内  容  USB无线手柄函数文件
  *
  ******************************************************************************
  * @说  明
  * 
  ******************************************************************************
  */

/* Define to prevent recursive inclusion -------------------------------------*/
#ifndef __AX_GAMEPAD_H
#define __AX_GAMEPAD_H

/* Includes ------------------------------------------------------------------*/
#include "stm32f4xx.h"
#include <stdint.h>

#include "usbh_hid.h"
#include "usbh_hid_gamepad.h"

//手柄产品PID、VID
#define GAMEPAD_VID 0x045E
#define GAMEPAD_PID 0x028E

/* Both inputs stay enabled. Valid Bluetooth reports take priority over USB. */
#define GAMEPAD_SOURCE_NONE 0
#define GAMEPAD_SOURCE_USB  1
#define GAMEPAD_SOURCE_BT   2
/* X-Protocol documents signed axes but not polarity. Android HID normally
 * reports Y positive down; set to 0 if your module reports positive up. */
#ifndef GAMEPAD_BT_Y_POSITIVE_DOWN
#define GAMEPAD_BT_Y_POSITIVE_DOWN 1
#endif


//手柄按键定义
#define  GP_KEY1_UP         0x01    //方向 上按键
#define  GP_KEY1_DOWN       0x02    //方向 下按键 
#define  GP_KEY1_LEFT       0x04    //方向 右按键
#define  GP_KEY1_RIGHT      0x08    //方向 左按键
#define  GP_KEY1_START      0x10    //START 按键
#define  GP_KEY1_SELECT     0x20    //SELECT 按键
#define  GP_KEY1_LJOY       0x40    //左摇杆 按键
#define  GP_KEY1_RJOY       0x80    //右摇杆 按键 

#define  GP_KEY2_L1         0x01    //L1 按键
#define  GP_KEY2_R1         0x02    //L2 按键
#define  GP_KEY2_MODE       0x04    //MODE 按键
#define  GP_KEY2_A          0x10    //功能 A按键
#define  GP_KEY2_B          0x20    //功能 B按键
#define  GP_KEY2_X          0x40    //功能 X按键
#define  GP_KEY2_Y          0x80    //功能 Y按键

//手柄键值数据结构体	 
typedef struct
{
  uint8_t K1;         

  uint8_t K2;         
	
   int8_t LX;      /* 左边摇杆  0x00 = 左    0xff = 右   */

   int8_t LY;      /* 左边摇杆  0x00 = 上    0xff = 下   */	

   int8_t RX;      /* 右边摇杆  0x00 = 左    0xff = 右   */

   int8_t RY;      /* 右边摇杆  0x00 = 上    0xff = 下   */

  uint8_t LT;      /* 左边油门  0 = 抬起    0xff = 按下   */

  uint8_t RT;      /* 右边油门  0 = 抬起    0xff = 按下   */
	
}GAMEPAD_Type_t;


// 接口函数
void GAMEPAD_InsertCallback(void);   //手柄插入回调函数
void GAMEPAD_PullOutCallback(void);  //手柄插入回调函数
void GAMEPAD_Decode(USBH_HandleTypeDef *phost,uint8_t* buffer,uint8_t datalen);  //手柄数据解析

//通用游戏手柄接口
extern GAMEPAD_Type_t GamePad;


#define GAMEPAD_MODE_DRIVE 0
#define GAMEPAD_MODE_HEAD_DRIVE 1
#define GAMEPAD_LINEAR_MAX 60  /* manual straight-line target, mm/s */
#define GAMEPAD_TURN_MAX 60    /* manual differential component, mm/s */
#define GAMEPAD_MANUAL_WHEEL_MAX 120 /* cap mixed manual wheel targets, mm/s */
#define GAMEPAD_PITCH_MAX 20    /* manual head pitch around neutral, degrees */
#define GAMEPAD_YAW_MAX 60
#define GAMEPAD_WHEEL_MAX 240  /* hardware/protocol range and PWM scaling */
#define GAMEPAD_DRIVE_DEADBAND 10
/* MODE 1 uses one stick for motion and steering.  A wider horizontal
 * deadband makes pushing the stick straight forward produce equal targets. */
#define GAMEPAD_HEAD_DRIVE_DEADBAND 14
#define GAMEPAD_HEAD_STRAIGHT_DEADBAND 28

typedef struct {
    uint8_t mode;
    uint8_t source; /* NONE, legacy USB, or X3S/G6S Bluetooth serial (same module protocol). */
    uint8_t connected; /* Input is fresh; BT source/mode survive idle timeout. */
    uint8_t mode_changed; /* One report pulse; cancel external actions here. */
    int16_t left_mm_s;  /* Positive means chassis forward, before wiring signs. */
    int16_t right_mm_s;
    int8_t pitch_deg;   /* Negative means head up. */
    int8_t yaw_deg;     /* Positive means head left. */
} GamepadControlOutput;

/* Diagnostic history survives control resets; cleared only at power-up.
 * key bytes are raw X-Protocol data, NOT the normalized USB button masks. */
typedef struct {
    uint8_t seen;
    uint8_t keys[3];
    uint8_t last_keys[3]; /* Last nonzero button report, retained after release. */
    uint16_t select_edges;
    uint16_t timeouts;
} GamepadBtDiagnostics;
extern GamepadBtDiagnostics GamepadBtDebug;
extern GamepadControlOutput GamepadControl;
void GamepadControl_Reset(void);
/* Main manual-control entry: reads GamePad and controls motors and servos. */
void GAMEPAD_Control(void);
/* Call task in main loop, never in a UART ISR. now_ms is a monotonic clock. */
void GAMEPAD_Task(uint32_t now_ms);
void GAMEPAD_BT_FeedByte(uint8_t byte, uint32_t received_ms);
void GAMEPAD_BT_ResetParser(void);
void GAMEPAD_BT_Disconnect(void);
void GAMEPAD_BT_Init(void);
void GAMEPAD_BT_Process(void);


#endif 

/******************* (C) 版权 2026 XTARK **************************************/
