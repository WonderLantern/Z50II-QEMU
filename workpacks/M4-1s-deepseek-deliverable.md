# M4-1s 回执（DeepSeek）

- 结论（检索形态内）：0x041E0001 唯一发送函数 = 0x40D73BF8（对象 0x0A035D2EA0 的事件处理器，掩码 0x3f，经 0x40D73B74/0x40c0020c 注册）；发送点 0x40D74688（bit2 块）与 0x40D74AEC（bit5 块）均以 (w0=0x041E0001, x1=0x0A035D32D8) 经 [0x0A035D3078]=0x40FFC7FC（0x4100CBA0 注册）直达 0x40FFC7FC → clrA(92)。
- 检索限定：全文件字面量 `\x01\x00\x1e\x04`（2 处）+ 全图 numpy 掩码 movz/movk #0x41e,lsl16（68 站点，恰 3 处构 0x041E0001：1 发送 + 2 接收）；未覆盖表驱动/动态拼值，不声称全形态排除。
- 未闭环：0x40D73BF8 无直接调用者（0 条，经注册回调）；置位 0x0A035D2EA0 bit2/bit5 的自然事件源未核实（6 处字面引用全在同族服务 0x40D73xxx..0x40D77xxx）。
- 脚本：单脚本 .local/m4-1s/batch_m4_1s.py，运行 0.63 s（<5 s）；.local/m4-1s 仅含该脚本与 batch_m4_1s.out。
- 证据：docs/evidence/M4-1s-msg-041e0001-sender.md + .local/m4-1s/batch_m4_1s.out（S9 ASSERT OK）。
- check_project: PASS；未启动 QEMU；未改 qemu/、tools/、project/roadmap.json。
