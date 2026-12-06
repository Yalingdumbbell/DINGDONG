/* X3S/G6S via SOB1/SBTCOM1, H60 expansion UART: PA2 TX, PA3 RX, 115200 8N1.
 * Only byte buffering runs in the IRQ. Decode and motor/servo output remain
 * in the foreground, alongside the existing USB input path.
 */
#include "ax_gamepad.h"
#include "main.h"

#define BT_RX_SIZE 256U
static volatile uint8_t bt_rx[BT_RX_SIZE];
static volatile uint32_t bt_rx_ms[BT_RX_SIZE];
static volatile uint8_t bt_head, bt_tail, bt_overflow;

void GAMEPAD_BT_Init(void)
{
    GPIO_InitTypeDef gpio;
    USART_InitTypeDef uart;
    NVIC_InitTypeDef irq;
    bt_head = bt_tail = bt_overflow = 0;
    GAMEPAD_BT_ResetParser();
    RCC_AHB1PeriphClockCmd(RCC_AHB1Periph_GPIOA, ENABLE);
    RCC_APB1PeriphClockCmd(RCC_APB1Periph_USART2, ENABLE);
    GPIO_PinAFConfig(GPIOA, GPIO_PinSource2, GPIO_AF_USART2);
    GPIO_PinAFConfig(GPIOA, GPIO_PinSource3, GPIO_AF_USART2);
    GPIO_StructInit(&gpio);
    gpio.GPIO_Pin = GPIO_Pin_2 | GPIO_Pin_3;
    gpio.GPIO_Mode = GPIO_Mode_AF;
    gpio.GPIO_Speed = GPIO_Speed_50MHz;
    gpio.GPIO_OType = GPIO_OType_PP;
    gpio.GPIO_PuPd = GPIO_PuPd_UP;
    GPIO_Init(GPIOA, &gpio);
    USART_StructInit(&uart);
    uart.USART_BaudRate = 115200;
    uart.USART_WordLength = USART_WordLength_8b;
    uart.USART_StopBits = USART_StopBits_1;
    uart.USART_Parity = USART_Parity_No;
    uart.USART_Mode = USART_Mode_Rx | USART_Mode_Tx;
    uart.USART_HardwareFlowControl = USART_HardwareFlowControl_None;
    USART_Init(USART2, &uart);
    USART_Cmd(USART2, ENABLE);
    /* SR then DR clears any old RX/error flags before enabling interrupts. */
    (void)USART2->SR;
    (void)USART2->DR;
    irq.NVIC_IRQChannel = USART2_IRQn;
    irq.NVIC_IRQChannelPreemptionPriority = 2;
    irq.NVIC_IRQChannelSubPriority = 0;
    irq.NVIC_IRQChannelCmd = ENABLE;
    NVIC_Init(&irq);
    USART_ITConfig(USART2, USART_IT_RXNE, ENABLE);
}

void USART2_IRQHandler(void)
{
    uint32_t status = USART2->SR;
    uint8_t byte, next;
    if (status & (USART_SR_RXNE | USART_SR_ORE | USART_SR_FE |
                  USART_SR_NE | USART_SR_PE)) {
        byte = (uint8_t)USART2->DR;
        if (status & (USART_SR_ORE | USART_SR_FE | USART_SR_NE | USART_SR_PE)) {
            bt_overflow = 1;
            return;
        }
        if (bt_overflow) return;
        next = (uint8_t)(bt_head + 1U);
        if (next == bt_tail) {
            bt_overflow = 1;
            return;
        }
        bt_rx[bt_head] = byte;
        bt_rx_ms[bt_head] = Robot_GetMillis();
        bt_head = next;
    }
}

void GAMEPAD_BT_Process(void)
{
    uint32_t primask, received_ms;
    uint16_t budget = BT_RX_SIZE;
    uint8_t byte;
    GAMEPAD_Task(Robot_GetMillis());
    while (budget--) {
        primask = __get_PRIMASK();
        __disable_irq();
        if (bt_overflow) {
            bt_tail = bt_head;
            bt_overflow = 0;
            __set_PRIMASK(primask);
            GAMEPAD_BT_ResetParser();
            GAMEPAD_BT_Disconnect();
            return;
        }
        if (bt_tail == bt_head) {
            __set_PRIMASK(primask);
            return;
        }
        byte = bt_rx[bt_tail];
        received_ms = bt_rx_ms[bt_tail];
        bt_tail = (uint8_t)(bt_tail + 1U);
        __set_PRIMASK(primask);
        if ((uint32_t)(Robot_GetMillis() - received_ms) >= ROBOT_REPORT_TIMEOUT_MS) {
            GAMEPAD_BT_ResetParser();
            GAMEPAD_BT_Disconnect();
            continue;
        }
        GAMEPAD_BT_FeedByte(byte, received_ms);
    }
}
