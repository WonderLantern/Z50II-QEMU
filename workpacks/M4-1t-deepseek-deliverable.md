# M4-1t 回执（DeepSeek）

- §1：0x0A035D2EA0 = 0x40D73B00..0x40D77200 族「拍摄许可通知服务」事件对象（非 FrontEndService 本体 0x0A03F548B0；结构 +0x10 状态/+0x38 事件位/+0x48 处理器/+0x50 掩码）。bit2 唯一置位器 0x40D75B44（0x40D75BC8 w1=4）、bit5 唯一置位器 0x40D75C0C（0x40D75C90 w1=0x20）；调用者 0x4100CBA0/0x4100CA88（FrontEnd 模块，回调均 0x40FFC7FC）——触发源=FrontEnd 回调注册这一软件协议动作，无硬件线；门控 [0x0A035D2F20]!=1。14 KB 邻域无名字串。
- §2：0x08039C38/0x08039CF0 是字面池项（0x2001B128/0x2001B0E8），真入口 D=0x08039C3C、R=0x08039CF4；检测脚=[0x2001B0E8+0x34]=f(0x2c)，恒等 TABLE_A/B 下=**PC12（GPIOC 0x40020800+0x1000）低有效**（配对 [+0x2c]==[+0x34]）；M3-3b 的 PD5 被 M3-4e/4f 证伪（MCU 输出 capture-sync D5=a3:7，IDR 读 ODR）；供电脚 [+0x30]=f(0x2b)；MCU 启动即上电（0x08039D04→0x803A080(1)）；EG SIO3 REQ 前提在 EG 传输态（M3-3g/M4-1f），MCU 检测脚不经 wire 直达 EG。
- 脚本：单脚本 .local/m4-1t/batch_m4_1t.py，S16 1.93 s（<5 s）；.local/m4-1t 仅含该脚本与 batch_m4_1t.out。
- 证据：docs/evidence/M4-1t-obj-5d2ea0-and-lens-pin.md（31 行）。check_project: PASS；未启动 QEMU；未改 qemu/、tools/、project/roadmap.json。