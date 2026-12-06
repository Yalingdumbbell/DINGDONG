/* H60 USB communication port: CH9102F -> USART3 PD8/PD9, 115200 8N1.
 * Frame: AA 55 total_length command sequence payload CRC16-CCITT-FALSE LE.
 * CRC covers length, command, sequence and payload. Maximum length 32.
 * Requests: 01 ping; 11 mode(u8); 10 control(i16,i16,i8,i8,u8); 12 stop.
 * 13 query START request (reply L=request_id:u16, R=pending:u16).
 * 14 accept START request (request_id:u16); validates live token atomically.
 * Responses: request|80, same sequence, payload status,u8 mode,i16 L,i16 R.
 * Status: 0 OK, 1 bad request, 2 manual mode, 3 gamepad recently active.
 */
#include "dingdong_host.h"
#include "main.h"
#include "ax_gamepad.h"
#include "ax_beep.h"
#include "remote_light.h"
#include <string.h>

#define RX_SIZE 128U
static volatile uint8_t rx[RX_SIZE];
static volatile uint16_t rx_head, rx_tail;
static volatile uint8_t rx_error, host_mode;
static uint8_t frame[32], frame_used;
static uint32_t last_byte_ms, manual_ms;
static uint8_t manual_seen;
static volatile uint8_t request_pending;
static uint16_t request_id;
static uint32_t request_ms;
/* Last exit snapshot survives neutral reports until the next successful grant.
 * 1 input, 2 START, 3 receiver reset, 4 watchdog, 5 RX error,
 * 6 STOP, 7 MODE manual, 8 request expired. Queries 15/16/17 are read-only. */
static volatile uint8_t exit_reason;
static uint8_t exit_k1, exit_k2, exit_lx, exit_ly, exit_rx, exit_ry, exit_lt, exit_rt;

static void record_exit(uint8_t reason)
{
    exit_reason = reason;
    exit_k1 = GamePad.K1; exit_k2 = GamePad.K2;
    exit_lx = (uint8_t)GamePad.LX; exit_ly = (uint8_t)GamePad.LY;
    exit_rx = (uint8_t)GamePad.RX; exit_ry = (uint8_t)GamePad.RY;
    exit_lt = GamePad.LT; exit_rt = GamePad.RT;
}
/* Only the main loop drives the buzzer. No delays in control or interrupts.
 * 1 = manual (long), 2 = host granted (two short), 3 = failed (three short), 4 = boot self-test (one short). */
static volatile uint8_t feedback_request;
static uint8_t feedback_pattern, feedback_step;
static uint32_t feedback_ms;

static void feedback_task(void)
{
    uint32_t now = Robot_Millis();
    uint32_t mask = __get_PRIMASK();
    uint8_t pending;
    __disable_irq();
    pending = feedback_request;
    feedback_request = 0;
    __set_PRIMASK(mask);
    if (pending) {
        feedback_pattern = pending;
        feedback_step = 0;
        feedback_ms = now;
        AX_BEEP_On();
    }
    if (!feedback_pattern) return;
    if ((uint32_t)(now - feedback_ms) <
        (feedback_pattern == 1 ? 600U : 150U)) return;
    feedback_ms = now;
    ++feedback_step;
    if (feedback_pattern == 1 || feedback_pattern == 4 || feedback_step >= feedback_pattern * 2U - 1U) {
        AX_BEEP_Off();
        feedback_pattern = 0;
    } else if (feedback_step & 1U) AX_BEEP_Off();
    else AX_BEEP_On();
}

static uint16_t crc16(const uint8_t *data, uint8_t size)
{
    uint16_t crc = 0xFFFFU;
    uint8_t i;
    while (size--) {
        crc ^= (uint16_t)*data++ << 8;
        for (i = 0; i < 8; ++i)
            crc = (crc & 0x8000U) ? (uint16_t)((crc << 1) ^ 0x1021U) :
                                    (uint16_t)(crc << 1);
    }
    return crc;
}

void Host_OnTimeout(void)
{
    if (host_mode) {
        record_exit(4);
        host_mode = 0; request_pending = 0;
        feedback_request = 3;
    }
}

static void reset_manual(uint8_t reason)
{
    uint32_t mask = __get_PRIMASK();
    __disable_irq();
    if (host_mode || request_pending) {
        record_exit(reason);
        feedback_request = 1;
    }
    host_mode = 0;
    request_pending = 0;
    Robot_ControlMotorServo(0, 0, 0, 0, 0, 1);
    __set_PRIMASK(mask);
}

void Host_ResetManual(void) { reset_manual(3); }

void Host_GamepadRequest(void)
{
    /* A second press cancels a pending request or returns to manual. */
    if (host_mode || request_pending) {
        reset_manual(2);
        return;
    }
    Host_ResetManual();
    ++request_id;
    if (!request_id) ++request_id;
    request_ms = Robot_Millis();
    request_pending = 1;
}

uint8_t Host_GamepadAllowed(uint8_t active)
{
    if (active) {
        if (host_mode || request_pending) reset_manual(1);
        manual_ms = Robot_Millis();
        manual_seen = 1;
    }
    return host_mode == 0;
}

void Host_Init(void)
{
    GPIO_InitTypeDef gpio;
    USART_InitTypeDef uart;
    NVIC_InitTypeDef irq;
    /* H60 manual V1.5 page 22: PE0 drives the buzzer; PE1 is a key. */
    RCC_AHB1PeriphClockCmd(RCC_AHB1Periph_GPIOE, ENABLE);
    GPIO_StructInit(&gpio);
    gpio.GPIO_Pin = GPIO_Pin_0;
    gpio.GPIO_Mode = GPIO_Mode_OUT;
    gpio.GPIO_OType = GPIO_OType_PP;
    gpio.GPIO_Speed = GPIO_Speed_100MHz;
    gpio.GPIO_PuPd = GPIO_PuPd_UP;
    GPIO_Init(GPIOE, &gpio);
    AX_BEEP_Off();
    feedback_request = 4; /* One short boot beep, independent of X5. */
    RCC_AHB1PeriphClockCmd(RCC_AHB1Periph_GPIOD, ENABLE);
    RCC_APB1PeriphClockCmd(RCC_APB1Periph_USART3, ENABLE);
    GPIO_PinAFConfig(GPIOD, GPIO_PinSource8, GPIO_AF_USART3);
    GPIO_PinAFConfig(GPIOD, GPIO_PinSource9, GPIO_AF_USART3);
    GPIO_StructInit(&gpio);
    gpio.GPIO_Pin = GPIO_Pin_8 | GPIO_Pin_9;
    gpio.GPIO_Mode = GPIO_Mode_AF;
    gpio.GPIO_Speed = GPIO_Speed_50MHz;
    gpio.GPIO_OType = GPIO_OType_PP;
    gpio.GPIO_PuPd = GPIO_PuPd_UP;
    GPIO_Init(GPIOD, &gpio);
    USART_StructInit(&uart);
    uart.USART_BaudRate = 115200;
    USART_Init(USART3, &uart);
    irq.NVIC_IRQChannel = USART3_IRQn;
    irq.NVIC_IRQChannelPreemptionPriority = 2;
    irq.NVIC_IRQChannelSubPriority = 1;
    irq.NVIC_IRQChannelCmd = ENABLE;
    NVIC_Init(&irq);
    USART_ITConfig(USART3, USART_IT_RXNE, ENABLE);
    USART_Cmd(USART3, ENABLE);
}

void USART3_IRQHandler(void)
{
    uint32_t status = USART3->SR;
    uint8_t data;
    uint16_t next;
    if (status & (USART_SR_RXNE | USART_SR_ORE | USART_SR_FE | USART_SR_NE)) {
        data = (uint8_t)USART3->DR;
        if (status & (USART_SR_ORE | USART_SR_FE | USART_SR_NE)) {
            rx_error = 1;
            return;
        }
        next = (uint16_t)((rx_head + 1U) % RX_SIZE);
        if (next == rx_tail) rx_error = 1;
        else { rx[rx_head] = data; rx_head = next; }
    }
}

static int16_t read_i16(const uint8_t *p)
{ return (int16_t)((uint16_t)p[0] | ((uint16_t)p[1] << 8)); }

static void reply(uint8_t command, uint8_t sequence, uint8_t status)
{
    uint8_t packet[13], i;
    uint16_t crc;
    int16_t left, right;
    Robot_ReadSpeed(&left, &right);
    if (command >= 0x30 && command <= 0x35 && status == 0) {
        Robot_ReadEncoderDiagnostics(command, &left, &right);
    } else if (command == 0x13) {
        left = (int16_t)request_id;
        right = request_pending;
    } else if (command == 0x15) {
        left = exit_reason;
        right = (int16_t)((uint16_t)exit_k1 | ((uint16_t)exit_k2 << 8));
    } else if (command == 0x16) {
        left = (int16_t)((uint16_t)exit_lx | ((uint16_t)exit_ly << 8));
        right = (int16_t)((uint16_t)exit_rx | ((uint16_t)exit_ry << 8));
    } else if (command == 0x17) {
        left = (int16_t)((uint16_t)exit_lt | ((uint16_t)exit_rt << 8));
        right = 0;
    }
    packet[0] = 0xAA; packet[1] = 0x55; packet[2] = sizeof(packet);
    packet[3] = command | 0x80; packet[4] = sequence;
    packet[5] = status; packet[6] = host_mode;
    packet[7] = (uint8_t)left; packet[8] = (uint8_t)(left >> 8);
    packet[9] = (uint8_t)right; packet[10] = (uint8_t)(right >> 8);
    crc = crc16(packet + 2, sizeof(packet) - 4);
    packet[11] = (uint8_t)crc; packet[12] = (uint8_t)(crc >> 8);
    for (i = 0; i < sizeof(packet); ++i) {
        while (USART_GetFlagStatus(USART3, USART_FLAG_TXE) == RESET) {}
        USART_SendData(USART3, packet[i]);
    }
}

static void dispatch(void)
{
    uint8_t cmd = frame[3], payload = frame[2] - 7U, status = 1;
    int16_t left, right;
    int8_t pitch, yaw;
    uint32_t mask = __get_PRIMASK();
    __disable_irq();
    if (cmd == 0x01 && payload == 0) status = 0;
    else if (cmd == 0x18 && payload == 3) {
        RemoteLight_Set(frame[5], frame[6], frame[7]);
        status = 0; /* Lighting never arms, stops or refreshes motor control. */
    }
    else if (cmd >= 0x30 && cmd <= 0x35 && payload == 0) status = 0;
    else if (cmd == 0x13 && payload == 0) status = 0;
    else if (cmd >= 0x15 && cmd <= 0x17 && payload == 0) status = 0;
    else if (cmd == 0x14 && payload == 2) {
        if (!request_pending || (uint16_t)read_i16(frame + 5) != request_id ||
            (uint32_t)(Robot_Millis() - request_ms) >= 2000U) status = 2;
        else if (manual_seen && (uint32_t)(Robot_Millis() - manual_ms) < 500U)
            status = 3;
        else {
            /* A takeover between QUERY and ACCEPT clears pending, so an old
             * request can never seize control back from the operator. */
            Host_ResetManual();
            host_mode = 1;
            exit_reason = 0;
            feedback_request = 2;
            Robot_ControlMotorServo(0, 0, 0, 0, 0, 0);
            status = 0;
        }
    }
    else if (cmd == 0x12 && payload == 0) {
        reset_manual(6); status = 0;
    } else if (cmd == 0x11 && payload == 1 && frame[5] <= 1) {
        if (frame[5] && manual_seen &&
            (uint32_t)(Robot_Millis() - manual_ms) < 500U) status = 3;
        else {
            reset_manual(7);
            if (frame[5]) {
                host_mode = 1;
                exit_reason = 0;
                feedback_request = 2;
                Robot_ControlMotorServo(0, 0, 0, 0, 0, 0);
            }
            status = 0;
        }
    } else if (cmd == 0x10 && payload == 7) {
        left = read_i16(frame + 5); right = read_i16(frame + 7);
        pitch = (int8_t)frame[9]; yaw = (int8_t)frame[10];
        if (!host_mode) status = 2;
        else if (left < -GAMEPAD_WHEEL_MAX || left > GAMEPAD_WHEEL_MAX ||
                 right < -GAMEPAD_WHEEL_MAX || right > GAMEPAD_WHEEL_MAX ||
                 pitch < -30 || pitch > 30 || yaw < -60 || yaw > 60 ||
                 (frame[11] & ~3U)) status = 1;
        else {
            Robot_ControlMotorServo(left, right, pitch, yaw, frame[11], 0);
            status = 0;
        }
    }
    __set_PRIMASK(mask);
    reply(cmd, frame[4], status);
}

/* Scan again after bad length/CRC, so one damaged frame cannot consume
 * the following valid frame. No motor work or printing inside the RX ISR. */
static void consume(uint8_t byte)
{
    uint8_t length;
    uint16_t expected;
    frame[frame_used++] = byte;
    while (frame_used) {
        if (frame[0] != 0xAA || (frame_used >= 2 && frame[1] != 0x55)) {
            memmove(frame, frame + 1, --frame_used); continue;
        }
        if (frame_used < 3) return;
        length = frame[2];
        if (length < 7 || length > sizeof(frame)) {
            memmove(frame, frame + 1, --frame_used); continue;
        }
        if (frame_used < length) return;
        expected = (uint16_t)frame[length-2] | ((uint16_t)frame[length-1] << 8);
        if (crc16(frame + 2, length - 4) == expected) {
            dispatch();
            frame_used -= length;
            memmove(frame, frame + length, frame_used);
        } else memmove(frame, frame + 1, --frame_used);
    }
}

void Host_Task(void)
{
    uint8_t byte;
    uint32_t mask;
    if (request_pending && (uint32_t)(Robot_Millis() - request_ms) >= 2000U) {
        record_exit(8);
        request_pending = 0;
        feedback_request = 3;
    }
    if (rx_error) {
        mask = __get_PRIMASK(); __disable_irq();
        rx_tail = rx_head; rx_error = 0; frame_used = 0;
        __set_PRIMASK(mask);
        if (host_mode || request_pending) {
            reset_manual(5);
            feedback_request = 3;
        }
    }
    if (frame_used && (uint32_t)(Robot_Millis() - last_byte_ms) >= 100U)
        frame_used = 0;
    while (rx_tail != rx_head) {
        byte = rx[rx_tail]; rx_tail = (uint16_t)((rx_tail + 1U) % RX_SIZE);
        last_byte_ms = Robot_Millis();
        consume(byte);
    }
    feedback_task();
}
