# H60 remote 旅行版独立工程

从当前 H60 工程复制后独立维护。原 H60 目录没有修改。打开 Project/xproject.uvprojx，目标 OpenCTR，Keil ARM Compiler 5.06 update 7。输出 Project/Objects/dingdong_remote_tour.hex。

新增 Driver/remote_light.c 和 .h。根据 H60 手册第 18 页，S6 是 PB9，使用 TIM4_CH4、TIM4_UP 的 DMA1 Stream6 Channel2 输出 WS2812。现有头部 S1/S2 继续使用 TIM8，电机 PWM 和编码器配置保持不变。灯光协议 0x18，三个字节依次为 RGB，沿用现有 CRC 和应答格式，不改变 host_mode，不刷新电机控制超时。

上电默认暖黄 255,192,80。X5 负责成功淡绿及行进橙色。两秒没有新灯光命令时回暖黄。默认发送 64 颗同色灯珠数据，实际数量小于等于 64 时多余数据会忽略。更多灯珠需要修改 REMOTE_LIGHT_LED_COUNT。色序默认为 GRB，实物色序尚未验证。

Keil 已编译通过，0 错误、0 警告。实际硬件波形、所有灯珠、遥控和舞蹈仍需验证。当前电机和编码器的实车问题需要独立处理。

完整 X5 部署与开机服务说明见配套 docs/TOUR_FULL.md。
