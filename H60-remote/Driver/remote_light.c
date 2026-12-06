/* S6 PB9 -> TIM4_CH4 AF2, 800 kHz PWM via TIM4_UP DMA1 Stream6 Channel2.
 * DMA keeps the WS2812 waveform independent of motor and USB interrupts.
 * WS2812 GRB order, ~300 ns zero / ~700 ns one, >300 us reset low. */
#include "remote_light.h"
#include "stm32f4xx.h"
#include "main.h"

#define RESET_SLOTS 260U
#define SLOT_COUNT (REMOTE_LIGHT_LED_COUNT * 24U + RESET_SLOTS)
static uint16_t pulses[SLOT_COUNT];
static uint16_t zero_ticks, one_ticks;
static volatile uint8_t wanted_r = 255, wanted_g = 192, wanted_b = 80;
static volatile uint32_t command_ms;
static uint8_t sent_r, sent_g, sent_b, sent_valid, sending;

void RemoteLight_Set(uint8_t red, uint8_t green, uint8_t blue)
{
    wanted_r = red; wanted_g = green; wanted_b = blue;
    command_ms = Robot_GetMillis();
}

void RemoteLight_Init(void)
{
    GPIO_InitTypeDef gpio;
    TIM_TimeBaseInitTypeDef base;
    TIM_OCInitTypeDef oc;
    RCC_ClocksTypeDef clocks;
    uint32_t timer_hz, period;
    RCC_AHB1PeriphClockCmd(RCC_AHB1Periph_GPIOB | RCC_AHB1Periph_DMA1, ENABLE);
    RCC_APB1PeriphClockCmd(RCC_APB1Periph_TIM4, ENABLE);
    GPIO_StructInit(&gpio);
    gpio.GPIO_Pin = GPIO_Pin_9;
    gpio.GPIO_Mode = GPIO_Mode_AF;
    gpio.GPIO_Speed = GPIO_Speed_100MHz;
    gpio.GPIO_OType = GPIO_OType_PP;
    gpio.GPIO_PuPd = GPIO_PuPd_DOWN;
    GPIO_Init(GPIOB, &gpio);
    GPIO_PinAFConfig(GPIOB, GPIO_PinSource9, GPIO_AF_TIM4);
    RCC_GetClocksFreq(&clocks);
    timer_hz = clocks.PCLK1_Frequency;
    if ((RCC->CFGR & RCC_CFGR_PPRE1) != 0U) timer_hz *= 2U;
    period = timer_hz / 800000U;
    zero_ticks = (uint16_t)(period * 24U / 100U);
    one_ticks = (uint16_t)(period * 56U / 100U);
    TIM_TimeBaseStructInit(&base);
    base.TIM_Period = period - 1U;
    base.TIM_Prescaler = 0;
    TIM_TimeBaseInit(TIM4, &base);
    TIM_OCStructInit(&oc);
    oc.TIM_OCMode = TIM_OCMode_PWM1;
    oc.TIM_OutputState = TIM_OutputState_Enable;
    oc.TIM_Pulse = 0;
    oc.TIM_OCPolarity = TIM_OCPolarity_High;
    TIM_OC4Init(TIM4, &oc);
    TIM_OC4PreloadConfig(TIM4, TIM_OCPreload_Enable);
    TIM_ARRPreloadConfig(TIM4, ENABLE);
    TIM_GenerateEvent(TIM4, TIM_EventSource_Update);
    RemoteLight_Set(255, 192, 80);
}

void RemoteLight_Task(void)
{
    DMA_InitTypeDef dma;
    uint32_t mask, now, i, channel, bit, index = 0;
    uint8_t r, g, b, channels[3];
    now = Robot_GetMillis();
    if (sending) {
        if (DMA_GetFlagStatus(DMA1_Stream6, DMA_FLAG_TCIF6) == RESET) return;
        TIM_DMACmd(TIM4, TIM_DMA_Update, DISABLE);
        TIM_Cmd(TIM4, DISABLE);
        DMA_Cmd(DMA1_Stream6, DISABLE);
        TIM_SetCompare4(TIM4, 0);
        TIM_GenerateEvent(TIM4, TIM_EventSource_Update);
        DMA_ClearFlag(DMA1_Stream6, DMA_FLAG_FEIF6 | DMA_FLAG_DMEIF6 |
                      DMA_FLAG_TEIF6 | DMA_FLAG_HTIF6 | DMA_FLAG_TCIF6);
        sending = 0;
    }
    mask = __get_PRIMASK();
    __disable_irq();
    if ((uint32_t)(now - command_ms) >= 2000U) {
        r = 255; g = 192; b = 80;
    } else { r = wanted_r; g = wanted_g; b = wanted_b; }
    __set_PRIMASK(mask);
    if (sent_valid && sent_r == r && sent_g == g && sent_b == b) return;
    channels[0] = g; channels[1] = r; channels[2] = b;
    for (i = 0; i < REMOTE_LIGHT_LED_COUNT; ++i)
        for (channel = 0; channel < 3U; ++channel)
            for (bit = 0; bit < 8U; ++bit)
                pulses[index++] = (channels[channel] & (0x80U >> bit)) ? one_ticks : zero_ticks;
    while (index < SLOT_COUNT) pulses[index++] = 0;
    DMA_StructInit(&dma);
    dma.DMA_Channel = DMA_Channel_2;
    dma.DMA_PeripheralBaseAddr = (uint32_t)&TIM4->CCR4;
    dma.DMA_Memory0BaseAddr = (uint32_t)pulses;
    dma.DMA_DIR = DMA_DIR_MemoryToPeripheral;
    dma.DMA_BufferSize = SLOT_COUNT;
    dma.DMA_PeripheralInc = DMA_PeripheralInc_Disable;
    dma.DMA_MemoryInc = DMA_MemoryInc_Enable;
    dma.DMA_PeripheralDataSize = DMA_PeripheralDataSize_HalfWord;
    dma.DMA_MemoryDataSize = DMA_MemoryDataSize_HalfWord;
    dma.DMA_Mode = DMA_Mode_Normal;
    dma.DMA_Priority = DMA_Priority_High;
    dma.DMA_FIFOMode = DMA_FIFOMode_Disable;
    DMA_Init(DMA1_Stream6, &dma);
    TIM_SetCounter(TIM4, 0);
    TIM_SetCompare4(TIM4, 0);
    TIM_GenerateEvent(TIM4, TIM_EventSource_Update);
    DMA_Cmd(DMA1_Stream6, ENABLE);
    TIM_DMACmd(TIM4, TIM_DMA_Update, ENABLE);
    TIM_Cmd(TIM4, ENABLE);
    sending = sent_valid = 1;
    sent_r = r; sent_g = g; sent_b = b;
}
