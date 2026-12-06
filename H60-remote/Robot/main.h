/**
  ******************************************************************************
  * @file    Project/STM32F4xx_StdPeriph_Templates/main.h 
  * @author  MCD Application Team
  * @version V1.8.0
  * @date    04-November-2016
  * @brief   Header for main.c module
  ******************************************************************************
  * @attention
  *
  * <h2><center>&copy; COPYRIGHT 2016 STMicroelectronics</center></h2>
  *
  * Licensed under MCD-ST Liberty SW License Agreement V2, (the "License");
  * You may not use this file except in compliance with the License.
  * You may obtain a copy of the License at:
  *
  *        http://www.st.com/software_license_agreement_liberty_v2
  *
  * Unless required by applicable law or agreed to in writing, software 
  * distributed under the License is distributed on an "AS IS" BASIS, 
  * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
  * See the License for the specific language governing permissions and
  * limitations under the License.
  *
  ******************************************************************************
  */
  
/* Define to prevent recursive inclusion -------------------------------------*/
#ifndef __MAIN_H
#define __MAIN_H

/* Includes ------------------------------------------------------------------*/
#include "stm32f4xx.h"


/* Exported types ------------------------------------------------------------*/
/* Exported constants --------------------------------------------------------*/
/* Exported macro ------------------------------------------------------------*/
/* Exported functions ------------------------------------------------------- */
void TimingDelay_Decrement(void);

/* H60 manual V1.5.0, pp.11/17/18 (manual is labelled board V3.7).
 * Left wheel: MA PE9/PE11; encoder PA15/PB3 (TIM2).
 * Right wheel: MB PE13/PE14; encoder PB4/PB5 (TIM3).
 * Head pitch: S1 PC6; head yaw: S2 PC7 (TIM8, 50 Hz).
 * Verify these assignments against the actual V3.6 board silk screen.
 * Motor/encoder signs are wiring defaults, not hardware calibration.
 */
#define ROBOT_LEFT_MOTOR_SIGN       1
#define ROBOT_RIGHT_MOTOR_SIGN     -1
#define ROBOT_LEFT_ENCODER_SIGN     1
#define ROBOT_RIGHT_ENCODER_SIGN   -1
#define ROBOT_WHEEL_DIAMETER_MM    100
/* TIM2/TIM3 encoder mode counts both edges of both 13 PPR channels. */
#define ROBOT_ENCODER_COUNTS_REV   (13 * 45 * 4)
#define ROBOT_SAMPLE_MS            50
/* Requires input reports at least every 500 ms. Verify receiver behaviour
 * while a stick is held steady; timeout deliberately stops stale commands.
 */
#define ROBOT_REPORT_TIMEOUT_MS    500
#define ROBOT_SPEED_KP             0.6f
#define ROBOT_SPEED_KI             0.3f
#define ROBOT_SPEED_CORRECTION_MAX 400
#define ROBOT_ENCODER_TIMEOUT_MS   500
#define ROBOT_PWM_LIMIT            2000
#define ROBOT_MANUAL_PWM_MAX       1600
#define ROBOT_MOTOR_PERIOD         4200
#define ROBOT_PITCH_SIGN           1
#define ROBOT_YAW_SIGN             1
#define ROBOT_PITCH_CENTER_US      1500
#define ROBOT_YAW_CENTER_US        1500
/* Same 500..2500 us / 180 degree convention as the local H60 servo demo. */
#define ROBOT_SERVO_US_PER_90_DEG   1000
#define ROBOT_SERVO_PITCH_UPDATE    0x01
#define ROBOT_SERVO_YAW_UPDATE      0x02

void Robot_HardwareInit(void);
/* Set MA/MB wheel-speed targets and S1/S2 head-servo angles. */
void Robot_ControlMotorServo(int16_t left_mm_s, int16_t right_mm_s,
                             int8_t pitch_deg, int8_t yaw_deg,
                             uint8_t servo_enable_mask, uint8_t stop);
void Robot_ControlTick(void);
/* Read-only UART diagnostics 0x30..0x35. Never arm or refresh control. */
void Robot_ReadEncoderDiagnostics(uint8_t command, int16_t *left, int16_t *right);
uint32_t Robot_GetMillis(void);

#endif /* __MAIN_H */

/************************ (C) COPYRIGHT STMicroelectronics *****END OF FILE****/
