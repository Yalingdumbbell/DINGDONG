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
  * @作  者  Musk Han@XTARK
  * @内  容  USB手柄测试
  * 
  ******************************************************************************
  * @说  明
  *
  * 1.USB gamepad drives MA/MB and head S1/S2; settings in main.h.
  * 2.程序目前暂不支持热插拔，使用前，请先插好手柄USB接收器
  * 3.程序不支持兼容模式复杂的山寨手柄
  * 4.推荐使用塔克手柄，无需复杂操作，即插即用
  *
  * @硬  件
  *
  * USB DM  - PA11
  * USB DP  - PA12
  *
  ******************************************************************************
  */

#include "stm32f4xx.h"
#include <stdio.h>
#include <math.h>   

#include "ax_sys.h"    //系统设置
#include "ax_delay.h"  //软件延时
#include "ax_led.h"    //LED灯控制
#include "ax_beep.h"   //蜂鸣器控制
#include "ax_uart1.h"  //调试串口


#include "ax_gamepad.h"   //USB手柄
#include "usb_host.h"
#include "main.h"
#include "ax_oled.h"
#include "dingdong_host.h"
#include "remote_light.h"

static void Robot_DebugOLEDTask(void);


/**
  * @简  述  程序主函数
  * @参  数  无
  * @返回值  无
  */
int main(void)
{
	
	//设置中断优先级分组
	NVIC_PriorityGroupConfig(NVIC_PriorityGroup_2);    

	//软件延时初始化
	AX_DELAY_Init(); 	

	//调试串口初始化
	AX_UART1_Init(115200); //调试串口
	printf("  \r\n"); //输出空格，CPUBUG
	
	AX_Delayms(2000);

	//OLED调试界面：显示USB、摇杆、电机闭环和舵机状态
	AX_OLED_Init();
	AX_OLED_DispStr(0, 0, (uint8_t *)"GAMEPAD DEBUG       ", 0);
	AX_OLED_DispStr(0, 1, (uint8_t *)"WAIT USB/BT REPORT  ", 0);
	
	//USB手柄初始化
	Robot_HardwareInit();
	GamepadControl_Reset();
	GAMEPAD_BT_Init();
	RemoteLight_Init();
	Host_Init();
	USB_HOST_Init();
	
	while (1)
	{	
        // USB updates commands; TIM6 executes the motor speed loop.
        GAMEPAD_Task(Robot_GetMillis());
        GAMEPAD_BT_Process();
		USB_HOST_Process();
        GAMEPAD_BT_Process();
		Host_Task();
        RemoteLight_Task();
		Robot_DebugOLEDTask();
	}
}





/******************* (C) 版权 2026 XTARK *******************************/


/* Hardware output for the ported two-wheel robot, kept in the existing main.c.
 * TIM6 runs the 20 Hz speed loop independently of USB enumeration/delays.
 * PWM and encoder setup follows the local H60 drivers and manual pin table.
 */
static volatile uint32_t robot_tick_ms;

uint32_t Robot_GetMillis(void)
{
    return robot_tick_ms;
}

uint32_t Robot_Millis(void) { return Robot_GetMillis(); }

static volatile uint32_t robot_report_ms;
static volatile int16_t robot_left_target, robot_right_target;
static volatile uint8_t robot_online;
static uint8_t robot_ready;
static uint8_t robot_servo_active;
static volatile int32_t robot_encoder_count[2];
static uint16_t robot_last_a, robot_last_b;
static volatile int16_t robot_speed_left, robot_speed_right;
static volatile int16_t robot_pwm_left, robot_pwm_right;
void Robot_ReadEncoderDiagnostics(uint8_t command, int16_t *left, int16_t *right)
{
    uint32_t mask = __get_PRIMASK();
    uint16_t flags = 0;
    __disable_irq();
    *left = *right = 0;
    switch (command) {
    case 0x30: /* Diagnostic protocol signature/version, not a speed. */
        *left = 0x4447; *right = 1;
        break;
    case 0x31: /* Hardware counters remain readable while motors are idle. */
        *left = (int16_t)(uint16_t)TIM_GetCounter(TIM2);
        *right = (int16_t)(uint16_t)TIM_GetCounter(TIM3);
        break;
    case 0x32:
        *left = (int16_t)(GPIO_ReadInputDataBit(GPIOA, GPIO_Pin_15) |
                         (GPIO_ReadInputDataBit(GPIOB, GPIO_Pin_3) << 1) |
                         (GPIO_ReadInputDataBit(GPIOB, GPIO_Pin_4) << 2) |
                         (GPIO_ReadInputDataBit(GPIOB, GPIO_Pin_5) << 3));
        if (TIM2->CR1 & TIM_CR1_CEN) flags |= 1U;
        if (TIM3->CR1 & TIM_CR1_CEN) flags |= 2U;
        if ((TIM2->SMCR & TIM_SMCR_SMS) == 3U) flags |= 4U;
        if ((TIM3->SMCR & TIM_SMCR_SMS) == 3U) flags |= 8U;
        if ((TIM2->CCMR1 & (TIM_CCMR1_CC1S | TIM_CCMR1_CC2S)) ==
            (TIM_CCMR1_CC1S_0 | TIM_CCMR1_CC2S_0)) flags |= 16U;
        if ((TIM3->CCMR1 & (TIM_CCMR1_CC1S | TIM_CCMR1_CC2S)) ==
            (TIM_CCMR1_CC1S_0 | TIM_CCMR1_CC2S_0)) flags |= 32U;
        if (((GPIOA->MODER >> 30) & 3U) == 2U &&
            ((GPIOA->AFR[1] >> 28) & 15U) == GPIO_AF_TIM2) flags |= 64U;
        if (((GPIOB->MODER >> 6) & 3U) == 2U &&
            ((GPIOB->AFR[0] >> 12) & 15U) == GPIO_AF_TIM2) flags |= 128U;
        if (((GPIOB->MODER >> 8) & 3U) == 2U &&
            ((GPIOB->AFR[0] >> 16) & 15U) == GPIO_AF_TIM3) flags |= 256U;
        if (((GPIOB->MODER >> 10) & 3U) == 2U &&
            ((GPIOB->AFR[0] >> 20) & 15U) == GPIO_AF_TIM3) flags |= 512U;
        *right = (int16_t)flags;
        break;
    case 0x33:
        *left = robot_left_target; *right = robot_right_target;
        break;
    case 0x34:
        *left = robot_pwm_left; *right = robot_pwm_right;
        break;
    case 0x35:
        *left = (int16_t)(uint16_t)robot_tick_ms;
        *right = (int16_t)(uint16_t)(robot_tick_ms >> 16);
        break;
    }
    __set_PRIMASK(mask);
}

void Robot_ReadSpeed(int16_t *left, int16_t *right)
{
    uint32_t mask = __get_PRIMASK();
    __disable_irq();
    *left = robot_speed_left;
    *right = robot_speed_right;
    __set_PRIMASK(mask);
}
static float robot_speed_sum_error[2];
static int16_t robot_previous_target[2];
static uint32_t robot_encoder_last_ms[2];
static uint8_t robot_encoder_seen[2];

static int16_t Robot_Limit(int32_t value, int16_t limit)
{
    if (value > limit) return limit;
    if (value < -limit) return -limit;
    return (int16_t)value;
}

static void Robot_MotorPWM(int16_t left, int16_t right)
{
    int32_t a = Robot_Limit(left, ROBOT_PWM_LIMIT) * ROBOT_LEFT_MOTOR_SIGN;
    int32_t b = Robot_Limit(right, ROBOT_PWM_LIMIT) * ROBOT_RIGHT_MOTOR_SIGN;
    a = a * ROBOT_MOTOR_PERIOD / ROBOT_PWM_LIMIT;
    b = b * ROBOT_MOTOR_PERIOD / ROBOT_PWM_LIMIT;
    /* AT8236: both inputs high brake; differential duty drives each motor. */
    TIM_SetCompare1(TIM1, a >= 0 ? ROBOT_MOTOR_PERIOD : ROBOT_MOTOR_PERIOD + a);
    TIM_SetCompare2(TIM1, a >= 0 ? ROBOT_MOTOR_PERIOD - a : ROBOT_MOTOR_PERIOD);
    TIM_SetCompare3(TIM1, b >= 0 ? ROBOT_MOTOR_PERIOD : ROBOT_MOTOR_PERIOD + b);
    TIM_SetCompare4(TIM1, b >= 0 ? ROBOT_MOTOR_PERIOD - b : ROBOT_MOTOR_PERIOD);
}

static void Robot_Stop(void)
{
    robot_left_target = robot_right_target = 0;
    robot_speed_sum_error[0] = robot_speed_sum_error[1] = 0.0f;
    robot_previous_target[0] = robot_previous_target[1] = 0;
    robot_encoder_seen[0] = robot_encoder_seen[1] = 0;
    robot_speed_left = robot_speed_right = 0;
    robot_pwm_left = robot_pwm_right = 0;
    Robot_MotorPWM(0, 0);
    TIM_SetCompare1(TIM8, ROBOT_PITCH_CENTER_US);
    TIM_SetCompare2(TIM8, ROBOT_YAW_CENTER_US);
}

static uint8_t Robot_FeedbackReady(uint8_t wheel, int16_t target,
                                   int16_t measured)
{
    int16_t previous = robot_previous_target[wheel];
    if (target == 0) {
        robot_previous_target[wheel] = 0;
        robot_encoder_seen[wheel] = 0;
        robot_speed_sum_error[wheel] = 0.0f;
        return 1;
    }
    if (previous == 0 || (target > 0) != (previous > 0)) {
        robot_encoder_seen[wheel] = 0;
        robot_speed_sum_error[wheel] = 0.0f;
    }
    robot_previous_target[wheel] = target;
    if ((target > 0 && measured > 0) ||
        (target < 0 && measured < 0)) {
        robot_encoder_seen[wheel] = 1;
        robot_encoder_last_ms[wheel] = robot_tick_ms;
    }
    return robot_encoder_seen[wheel] &&
           (uint32_t)(robot_tick_ms - robot_encoder_last_ms[wheel]) <=
               ROBOT_ENCODER_TIMEOUT_MS;
}

static int16_t Robot_SpeedPWM(uint8_t wheel, int16_t target, int16_t measured)
{
    float error, sum, correction, output;
    int16_t base;
    if (target == 0) return 0;
    base = (int16_t)((int32_t)target *
                     ROBOT_MANUAL_PWM_MAX / GAMEPAD_WHEEL_MAX);
    error = (float)target - measured;
    sum = robot_speed_sum_error[wheel] + error;
    if (sum > ROBOT_SPEED_CORRECTION_MAX / ROBOT_SPEED_KI)
        sum = ROBOT_SPEED_CORRECTION_MAX / ROBOT_SPEED_KI;
    if (sum < -ROBOT_SPEED_CORRECTION_MAX / ROBOT_SPEED_KI)
        sum = -ROBOT_SPEED_CORRECTION_MAX / ROBOT_SPEED_KI;
    correction = ROBOT_SPEED_KP * error + ROBOT_SPEED_KI * sum;
    output = base + correction;
    /* Stop accumulating while correction or output is saturated. */
    if (!((error > 0.0f && (correction >= ROBOT_SPEED_CORRECTION_MAX ||
                            output >= ROBOT_MANUAL_PWM_MAX)) ||
          (error < 0.0f && (correction <= -ROBOT_SPEED_CORRECTION_MAX ||
                            output <= -ROBOT_MANUAL_PWM_MAX)))) {
        robot_speed_sum_error[wheel] = sum;
    } else {
        correction = ROBOT_SPEED_KP * error +
                     ROBOT_SPEED_KI * robot_speed_sum_error[wheel];
    }
    if (correction > ROBOT_SPEED_CORRECTION_MAX)
        correction = ROBOT_SPEED_CORRECTION_MAX;
    if (correction < -ROBOT_SPEED_CORRECTION_MAX)
        correction = -ROBOT_SPEED_CORRECTION_MAX;
    output = base + correction;
    if ((target > 0 && output < 0.0f) ||
        (target < 0 && output > 0.0f)) return 0;
    return Robot_Limit((int32_t)output, ROBOT_MANUAL_PWM_MAX);
}

void Robot_ControlMotorServo(int16_t left_mm_s, int16_t right_mm_s,
                             int8_t pitch_deg, int8_t yaw_deg,
                             uint8_t servo_enable_mask, uint8_t stop)
{
    uint32_t primask;
    if (!robot_ready) return;
    primask = __get_PRIMASK();
    __disable_irq();
    robot_report_ms = robot_tick_ms;
    robot_online = !stop;
    if (stop) {
        Robot_Stop();
    } else {
        robot_left_target = Robot_Limit(left_mm_s, GAMEPAD_WHEEL_MAX);
        robot_right_target = Robot_Limit(right_mm_s, GAMEPAD_WHEEL_MAX);
        if (!robot_left_target && !robot_right_target) {
            robot_speed_sum_error[0] = robot_speed_sum_error[1] = 0.0f;
            robot_previous_target[0] = robot_previous_target[1] = 0;
            robot_encoder_seen[0] = robot_encoder_seen[1] = 0;
            Robot_MotorPWM(0, 0);
        }
        TIM_SetCompare1(TIM8, ROBOT_PITCH_CENTER_US +
            Robot_Limit(pitch_deg, 30) * ROBOT_PITCH_SIGN *
            ROBOT_SERVO_US_PER_90_DEG / 90);
        TIM_SetCompare2(TIM8, ROBOT_YAW_CENTER_US +
            Robot_Limit(yaw_deg, 60) * ROBOT_YAW_SIGN *
            ROBOT_SERVO_US_PER_90_DEG / 90);
        if (servo_enable_mask & (uint8_t)~robot_servo_active) {
            /* Transfer the requested positions before enabling output. */
            TIM_GenerateEvent(TIM8, TIM_EventSource_Update);
            if ((servo_enable_mask & ROBOT_SERVO_PITCH_UPDATE) &&
                !(robot_servo_active & ROBOT_SERVO_PITCH_UPDATE)) {
                TIM_CCxCmd(TIM8, TIM_Channel_1, TIM_CCx_Enable);
                robot_servo_active |= ROBOT_SERVO_PITCH_UPDATE;
            }
            if ((servo_enable_mask & ROBOT_SERVO_YAW_UPDATE) &&
                !(robot_servo_active & ROBOT_SERVO_YAW_UPDATE)) {
                TIM_CCxCmd(TIM8, TIM_Channel_2, TIM_CCx_Enable);
                robot_servo_active |= ROBOT_SERVO_YAW_UPDATE;
            }
        }
    }
    __set_PRIMASK(primask);
}

void Robot_ControlTick(void)
{
    uint16_t a, b;
    int16_t delta_a, delta_b;
    int16_t speed_a, speed_b;
    int16_t pwm_a, pwm_b;
    uint8_t feedback_a, feedback_b;
    const float scale = 3.14159265f * ROBOT_WHEEL_DIAMETER_MM *
                        (1000.0f / ROBOT_SAMPLE_MS) / ROBOT_ENCODER_COUNTS_REV;
    robot_tick_ms += ROBOT_SAMPLE_MS;
    a = (uint16_t)TIM_GetCounter(TIM2);
    b = (uint16_t)TIM_GetCounter(TIM3);
    /* Signed 16-bit subtraction handles timer wrap in either direction. */
    delta_a = (int16_t)(a - robot_last_a);
    delta_b = (int16_t)(b - robot_last_b);
    robot_encoder_count[0] += delta_a;
    robot_encoder_count[1] += delta_b;
    robot_last_a = a;
    robot_last_b = b;
    if (!robot_online ||
        (uint32_t)(robot_tick_ms - robot_report_ms) >= ROBOT_REPORT_TIMEOUT_MS) {
        robot_online = 0;
        Host_OnTimeout();
        Robot_Stop();
        return;
    }
    speed_a = Robot_Limit((int32_t)(delta_a * scale * ROBOT_LEFT_ENCODER_SIGN), 32767);
    speed_b = Robot_Limit((int32_t)(delta_b * scale * ROBOT_RIGHT_ENCODER_SIGN), 32767);
    /* Check both wheels every tick, even when the first is not ready. */
    feedback_a = Robot_FeedbackReady(0, robot_left_target, speed_a);
    feedback_b = Robot_FeedbackReady(1, robot_right_target, speed_b);
    /* Keep manual PWM until both encoder directions are confirmed. */
    if (feedback_a && feedback_b) {
        pwm_a = Robot_SpeedPWM(0, robot_left_target, speed_a);
        pwm_b = Robot_SpeedPWM(1, robot_right_target, speed_b);
    } else {
        robot_speed_sum_error[0] = robot_speed_sum_error[1] = 0.0f;
        pwm_a = (int16_t)((int32_t)robot_left_target *
                          ROBOT_MANUAL_PWM_MAX / GAMEPAD_WHEEL_MAX);
        pwm_b = (int16_t)((int32_t)robot_right_target *
                          ROBOT_MANUAL_PWM_MAX / GAMEPAD_WHEEL_MAX);
    }
    robot_speed_left = speed_a;
    robot_speed_right = speed_b;
    robot_pwm_left = pwm_a;
    robot_pwm_right = pwm_b;
    Robot_MotorPWM(pwm_a, pwm_b);
}

/* Refresh outside interrupts so SPI OLED writes cannot delay the motor PID. */
static void Robot_DebugOLEDTask(void)
{
    static uint32_t last_refresh;
    char line[24];
    uint32_t now = robot_tick_ms;

    if ((uint32_t)(now - last_refresh) < 200U) return;
    last_refresh = now;

    snprintf(line, sizeof(line), "H:%u D:%u S:%u M:%u   ",
             (unsigned)Appli_state,
             (unsigned)GamepadControl.connected,
             (unsigned)GamepadControl.source,
             (unsigned)GamepadControl.mode);
    AX_OLED_DispStr(0, 0, (uint8_t *)line, 0);

    snprintf(line, sizeof(line), "LX:%4d LY:%4d     ", GamePad.LX, GamePad.LY);
    AX_OLED_DispStr(0, 1, (uint8_t *)line, 0);
    snprintf(line, sizeof(line), "RX:%4d RY:%4d     ", GamePad.RX, GamePad.RY);
    AX_OLED_DispStr(0, 2, (uint8_t *)line, 0);

    snprintf(line, sizeof(line), "T L:%4d R:%4d    ",
             robot_left_target, robot_right_target);
    AX_OLED_DispStr(0, 3, (uint8_t *)line, 0);
    snprintf(line, sizeof(line), "V L:%4d R:%4d    ",
             robot_speed_left, robot_speed_right);
    AX_OLED_DispStr(0, 4, (uint8_t *)line, 0);
    snprintf(line, sizeof(line), "P L:%4d R:%4d    ",
             robot_pwm_left, robot_pwm_right);
    AX_OLED_DispStr(0, 5, (uint8_t *)line, 0);

    /* Keep short button presses visible even after a timeout/reset.
     * Legacy USB still gets the original encoder diagnostics. */
    if (GamepadBtDebug.seen && GamepadControl.source != GAMEPAD_SOURCE_USB) {
        snprintf(line, sizeof(line), "KEY:%02X %02X %02X       ",
                 (unsigned)GamepadBtDebug.last_keys[0],
                 (unsigned)GamepadBtDebug.last_keys[1],
                 (unsigned)GamepadBtDebug.last_keys[2]);
        AX_OLED_DispStr(0, 6, (uint8_t *)line, 0);
        snprintf(line, sizeof(line), "SEL:%05u TO:%05u  ",
                 (unsigned)GamepadBtDebug.select_edges,
                 (unsigned)GamepadBtDebug.timeouts);
        AX_OLED_DispStr(0, 7, (uint8_t *)line, 0);
        return;
    }
    snprintf(line, sizeof(line), "E2:%5ld A:%u B:%u  ",
             (long)robot_encoder_count[0],
             (unsigned)GPIO_ReadInputDataBit(GPIOA, GPIO_Pin_15),
             (unsigned)GPIO_ReadInputDataBit(GPIOB, GPIO_Pin_3));
    AX_OLED_DispStr(0, 6, (uint8_t *)line, 0);
    snprintf(line, sizeof(line), "E3:%5ld A:%u B:%u  ",
             (long)robot_encoder_count[1],
             (unsigned)GPIO_ReadInputDataBit(GPIOB, GPIO_Pin_4),
             (unsigned)GPIO_ReadInputDataBit(GPIOB, GPIO_Pin_5));
    AX_OLED_DispStr(0, 7, (uint8_t *)line, 0);
}

/* Same two-channel quadrature mode as the H60 V3.6 encoder example. */
static void Robot_EncoderInit(TIM_TypeDef *timer)
{
    TIM_TimeBaseInitTypeDef base;
    TIM_ICInitTypeDef input;
    TIM_DeInit(timer);
    TIM_TimeBaseStructInit(&base);
    base.TIM_Prescaler = 0;
    base.TIM_Period = 65535;
    base.TIM_ClockDivision = TIM_CKD_DIV1;
    base.TIM_CounterMode = TIM_CounterMode_Up;
    TIM_TimeBaseInit(timer, &base);
    TIM_EncoderInterfaceConfig(timer, TIM_EncoderMode_TI12,
                               TIM_ICPolarity_Rising, TIM_ICPolarity_Rising);
    TIM_ICStructInit(&input);
    input.TIM_ICFilter = 6;
    TIM_ICInit(timer, &input);
    TIM_SetCounter(timer, 0);
    TIM_Cmd(timer, ENABLE);
}

void Robot_HardwareInit(void)
{
    GPIO_InitTypeDef gpio;
    TIM_TimeBaseInitTypeDef base;
    TIM_OCInitTypeDef oc;
    NVIC_InitTypeDef irq;
    RCC_ClocksTypeDef clocks;
    uint32_t apb1_timer, apb2_timer;
    RCC_GetClocksFreq(&clocks);
    apb1_timer = clocks.PCLK1_Frequency;
    apb2_timer = clocks.PCLK2_Frequency;
    if (clocks.PCLK1_Frequency != clocks.HCLK_Frequency) apb1_timer *= 2;
    if (clocks.PCLK2_Frequency != clocks.HCLK_Frequency) apb2_timer *= 2;
    RCC_AHB1PeriphClockCmd(RCC_AHB1Periph_GPIOA | RCC_AHB1Periph_GPIOB |
                          RCC_AHB1Periph_GPIOC | RCC_AHB1Periph_GPIOE, ENABLE);
    RCC_APB2PeriphClockCmd(RCC_APB2Periph_TIM1 | RCC_APB2Periph_TIM8, ENABLE);
    RCC_APB1PeriphClockCmd(RCC_APB1Periph_TIM2 | RCC_APB1Periph_TIM3 |
                          RCC_APB1Periph_TIM6, ENABLE);
    GPIO_StructInit(&gpio);
    gpio.GPIO_Mode = GPIO_Mode_AF;
    gpio.GPIO_OType = GPIO_OType_PP;
    gpio.GPIO_Speed = GPIO_Speed_100MHz;
    gpio.GPIO_PuPd = GPIO_PuPd_DOWN;
    gpio.GPIO_Pin = GPIO_Pin_9 | GPIO_Pin_11 | GPIO_Pin_13 | GPIO_Pin_14;
    GPIO_Init(GPIOE, &gpio);
    GPIO_PinAFConfig(GPIOE, GPIO_PinSource9, GPIO_AF_TIM1);
    GPIO_PinAFConfig(GPIOE, GPIO_PinSource11, GPIO_AF_TIM1);
    GPIO_PinAFConfig(GPIOE, GPIO_PinSource13, GPIO_AF_TIM1);
    GPIO_PinAFConfig(GPIOE, GPIO_PinSource14, GPIO_AF_TIM1);
    TIM_TimeBaseStructInit(&base);
    base.TIM_Prescaler = apb2_timer / (20000UL * ROBOT_MOTOR_PERIOD) - 1;
    base.TIM_Period = ROBOT_MOTOR_PERIOD - 1;
    TIM_TimeBaseInit(TIM1, &base);
    TIM_OCStructInit(&oc);
    oc.TIM_OCMode = TIM_OCMode_PWM1;
    oc.TIM_OutputState = TIM_OutputState_Enable;
    oc.TIM_Pulse = ROBOT_MOTOR_PERIOD;
    TIM_OC1Init(TIM1, &oc);
    TIM_OC2Init(TIM1, &oc);
    TIM_OC3Init(TIM1, &oc);
    TIM_OC4Init(TIM1, &oc);
    TIM_OC1PreloadConfig(TIM1, TIM_OCPreload_Enable);
    TIM_OC2PreloadConfig(TIM1, TIM_OCPreload_Enable);
    TIM_OC3PreloadConfig(TIM1, TIM_OCPreload_Enable);
    TIM_OC4PreloadConfig(TIM1, TIM_OCPreload_Enable);
    TIM_ARRPreloadConfig(TIM1, ENABLE);
    TIM_GenerateEvent(TIM1, TIM_EventSource_Update);
    TIM_Cmd(TIM1, ENABLE);
    TIM_CtrlPWMOutputs(TIM1, ENABLE);

    gpio.GPIO_Pin = GPIO_Pin_6 | GPIO_Pin_7;
    GPIO_Init(GPIOC, &gpio);
    GPIO_PinAFConfig(GPIOC, GPIO_PinSource6, GPIO_AF_TIM8);
    GPIO_PinAFConfig(GPIOC, GPIO_PinSource7, GPIO_AF_TIM8);
    TIM_TimeBaseStructInit(&base);
    base.TIM_Prescaler = apb2_timer / 1000000UL - 1;
    base.TIM_Period = 20000 - 1;
    TIM_TimeBaseInit(TIM8, &base);
    oc.TIM_Pulse = ROBOT_PITCH_CENTER_US;
    TIM_OC1Init(TIM8, &oc);
    oc.TIM_Pulse = ROBOT_YAW_CENTER_US;
    TIM_OC2Init(TIM8, &oc);
    /* No servo pulses at boot; arm each output after its stick moves. */
    TIM_CCxCmd(TIM8, TIM_Channel_1, TIM_CCx_Disable);
    TIM_CCxCmd(TIM8, TIM_Channel_2, TIM_CCx_Disable);
    robot_servo_active = 0;
    TIM_OC1PreloadConfig(TIM8, TIM_OCPreload_Enable);
    TIM_OC2PreloadConfig(TIM8, TIM_OCPreload_Enable);
    TIM_ARRPreloadConfig(TIM8, ENABLE);
    TIM_GenerateEvent(TIM8, TIM_EventSource_Update);
    TIM_Cmd(TIM8, ENABLE);
    TIM_CtrlPWMOutputs(TIM8, ENABLE);

    gpio.GPIO_Mode = GPIO_Mode_AF;
    gpio.GPIO_PuPd = GPIO_PuPd_UP;
    gpio.GPIO_Pin = GPIO_Pin_15;
    GPIO_Init(GPIOA, &gpio);
    gpio.GPIO_Pin = GPIO_Pin_3 | GPIO_Pin_4 | GPIO_Pin_5;
    GPIO_Init(GPIOB, &gpio);
    GPIO_PinAFConfig(GPIOA, GPIO_PinSource15, GPIO_AF_TIM2);
    GPIO_PinAFConfig(GPIOB, GPIO_PinSource3, GPIO_AF_TIM2);
    GPIO_PinAFConfig(GPIOB, GPIO_PinSource4, GPIO_AF_TIM3);
    GPIO_PinAFConfig(GPIOB, GPIO_PinSource5, GPIO_AF_TIM3);
    Robot_EncoderInit(TIM2);
    Robot_EncoderInit(TIM3);
    robot_encoder_count[0] = robot_encoder_count[1] = 0;
    robot_last_a = robot_last_b = 0;
    robot_ready = 1;
    Robot_Stop();

    /* TIM6 is independent of SysTick (used by the existing blocking delays). */
    TIM_TimeBaseStructInit(&base);
    base.TIM_Prescaler = apb1_timer / 10000UL - 1;
    base.TIM_Period = ROBOT_SAMPLE_MS * 10 - 1;
    TIM_TimeBaseInit(TIM6, &base);
    TIM_ClearITPendingBit(TIM6, TIM_IT_Update);
    TIM_ITConfig(TIM6, TIM_IT_Update, ENABLE);
    irq.NVIC_IRQChannel = TIM6_DAC_IRQn;
    irq.NVIC_IRQChannelPreemptionPriority = 1;
    irq.NVIC_IRQChannelSubPriority = 0;
    irq.NVIC_IRQChannelCmd = ENABLE;
    NVIC_Init(&irq);
    TIM_Cmd(TIM6, ENABLE);
}
