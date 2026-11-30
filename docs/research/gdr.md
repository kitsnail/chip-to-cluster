# GPUDirect RDMA：网卡直接读写显存，何时直达、何时悄悄降级

- 支撑页面：`note-gdr`
- 上游版本：NCCL 用户指南环境变量页与 GPU 故障排查页（页眉 NCCL 2.32.3 documentation）；CUDA 文档《GPUDirect RDMA》概览（页眉 GPUDirect RDMA 13.5 documentation）；GPU Operator 文档与 NVIDIA RDG 无版本号
- 最后核对：2026-11-29（本次会话重新访问官方出处；未访问的条目在表中标明）

## 问题

GPU 显存里的数据要发往另一台机器时，为什么要绕开主机内存；网卡与 GPU 在 PCIe 上的距离、IOMMU、ACS 怎样决定能不能直达；页面里的路径类型（PIX、PXB、PHB、SYS）与 `NCCL_NET_GDR_LEVEL`、`NCCL_NET_GDR_READ` 各指什么。

## 结论

1. GPUDirect RDMA 让网卡把 GPU 显存当作一段普通 DMA 地址直接读写；NCCL 文档记录的老路是“先存进 CPU 内存，再交给 InfiniBand 网卡”。**官方（NCCL 文档）**。
2. 直达的前提是两设备在 PCIe 上够近：CUDA 文档把“同一上游 PCIe 根复合体”列为最重要的限制；NCCL 用 `NCCL_NET_GDR_LEVEL` 把距离分成 LOC、PIX、PXB、PHB、SYS 五级，超出门限就不直达。**官方**。
3. IO 虚拟化（VT-d、IOMMU）与 ACS 会把 PCI 点对点流量重定向到 CPU 根复合体，可能显著降速甚至挂死；症状常像应用或框架的 bug。虚拟机里 ACS 不能关，NCCL 建议在网卡上启用 ATS。**官方**。
4. 登记显存有 DMA-BUF 与旧的 nvidia-peermem 两条路；NVIDIA GPU Operator 文档称在支持时推荐 DMA-BUF，它不需要构建和加载 nvidia-peermem 模块。**官方**。
5. `NCCL_NET_GDR_READ` 是发送方向读显存的开关，默认值随平台而异；早期版本发送先落 CPU 内存，2.4.2 起 NVLink 平台默认开启。**官方**。

## 论断与出处

类型：**官方文档**（NVIDIA 官方站点原文，已核对）、**实测**（本次无）、**二手**（非官方来源，或页面的归纳）。
“已重新访问”指 2026-11-29 本次会话用 WebFetch 打开该出处并核对；“未重新访问”指仅凭已有依据、未打开。

| 论断（页面里的话） | 类型 | 出处 | 取用日期 | 范围与口径 |
| --- | --- | --- | --- | --- |
| 老路：数据先存进 CPU 内存，再交给 InfiniBand 网卡；NVLink 平台默认改为网卡直接读 GPU 显存 | 官方文档 | NCCL 用户指南，环境变量 `NCCL_NET_GDR_READ`：`https://docs.nvidia.com/deeplearning/nccl/user-guide/docs/env.html` | 2026-11-29（已重新访问） | 原文大意：早期版本发送先存 CPU 内存；自 2.4.2 起 NVLink 平台默认为 1，其余为 0。页面不给版本号，与原文一致 |
| 网卡直接读写 GPU 显存靠 BAR：GPU 显存经 BAR 对其他 PCIe 设备可见 | 官方文档 | CUDA 文档《GPUDirect RDMA》概览：`https://docs.nvidia.com/cuda/gpudirect-rdma/index.html` | 2026-11-29（已重新访问） | 原文：「linear windows called PCI BARs」；BAR 大小因 GPU 而异；把显存钉进 BAR 空间代价高，可达毫秒级 |
| 操作系统缺机制交换 MMIO 区域，NVIDIA 内核驱动导出函数完成地址翻译与映射 | 官方文档 | 同上，概览 | 2026-11-29（已重新访问） | 原文：「the NVIDIA kernel driver exports functions to perform the necessary address translations and mappings」 |
| 控制流与普通 DMA 很相似，区别是显存的钉住与解钉走 NVIDIA 驱动函数 | 官方文档 | 同上，概览 | 2026-11-29（已重新访问） | 原文：「very similar to those used with standard DMA transfers」 |
| 显存登记给 RDMA 设备有 DMA-BUF 与 nvidia-peermem 两种，NVIDIA 在支持时推荐 DMA-BUF，不需在每节点构建、加载 nvidia-peermem | 官方文档 | GPU Operator 文档《GPUDirect RDMA》：`https://docs.nvidia.com/datacenter/cloud-native/gpu-operator/latest/gpu-operator-rdma.html` | 2026-11-29（已重新访问） | 原文：「NVIDIA recommends using DMA-BUF when it is supported.」「does not require the GPU Operator to build and load the legacy nvidia-peermem kernel module」。DMA-BUF 要求 Open Kernel 模块驱动、Linux 内核 5.12 及以上、工作负载 CUDA 11.7 及以上（页面未写这些条件） |
| 直达要求两设备在 PCIe 上够近；NCCL 用 `NCCL_NET_GDR_LEVEL` 限制最大距离，不设时 NCCL 按架构与环境自选 | 官方文档 | NCCL 用户指南，`NCCL_NET_GDR_LEVEL`：同上 env.html | 2026-11-29（已重新访问） | 原文：「The level defines the maximum distance between the NIC and the GPU.」默认：「attempt to optimally select a value」 |
| 路径类型定义：LOC 从不用；PIX 同一 PCIe 交换芯片；PXB 经多个交换芯片、可能多跳；PHB 同一 NUMA 节点、流量经 CPU；SYS 跨 NUMA、经 QPI/UPI 一类互联，总是开启 | 官方文档 | 同上，`NCCL_NET_GDR_LEVEL` | 2026-11-29（已重新访问） | 原文逐级一句话，页面的表与之一致。页面写 PXB 为「隔着 PCIe 交换芯片，可能多跳」，与原文一致 |
| 显存直达的最重要限制：两设备必须共享同一上游 PCIe 根复合体；部分限制取决于平台，将来可能放宽 | 官方文档 | CUDA 文档《GPUDirect RDMA》第 1 节 Overview：同上 | 2026-11-29（已重新访问） | 原文：「the two devices must share the same upstream PCI Express root complex」「could be lifted in current/future products」。NCCL 允许放宽到 SYS，两者口径不同（见「官方未述与口径」） |
| IO 虚拟化（VT-d、IOMMU）可能把 PCI 点对点流量重定向到 CPU 根复合体，导致显著降速甚至挂死 | 官方文档 | NCCL 用户指南，GPU 故障排查，**ACS 一节**：`https://docs.nvidia.com/deeplearning/nccl/user-guide/docs/troubleshooting/gpu_troubleshooting.html` | 2026-11-29（已重新访问） | 原文：「IO virtualization (also known as VT-d or IOMMU) can interfere with GPU Direct by redirecting all PCI point-to-point traffic to the CPU root complex」。**注意：页面把它放在「IOMMU」卡片下，原文在 ACS 一节**（见下） |
| IOMMU 引起的问题症状常像应用或框架的 bug，而不是清楚的 NCCL 错误 | 官方文档 | 同上，IOMMU 一节 | 2026-11-29（已重新访问） | 原文：「symptoms can look like application or framework bugs rather than a clean NCCL error」 |
| ACS 打开时需关闭；`lspci -vvv` 输出出现 `SrcValid+` 说明可能已开启；部分平台可在 BIOS 关闭 IO 虚拟化或 VT-d | 官方文档 | 同上，ACS 一节 | 2026-11-29（已重新访问） | 原文：「If lines show "SrcValid+", then ACS might be enabled.」「On some systems this can be done from the BIOS by disabling IO virtualization or VT-d.」另有 Broadcom PLX 设备可在系统内关闭、重启后需重做 |
| 虚拟机离不开 ACS，所以没有关 ACS 的选项；为获得最高性能，需在网卡上启用 ATS | 官方文档 | 同上，「Virtual machines and ATS」小节 | 2026-11-29（已重新访问） | 原文：「Virtual machines require ACS to function, hence disabling ACS is not an option.」「ATS needs to be enabled in network adapters.」 |
| 网卡厂商指南建议把主机 IOMMU 关掉，或设为直通模式 | 官方文档（来源需更正） | 不是网卡厂商指南。CUDA 文档《GPUDirect RDMA》第 3.4 节「Supported Systems」的「IOMMUs」小节：`https://docs.nvidia.com/cuda/gpudirect-rdma/index.html` | 2026-11-29（已重新访问） | 原文：IOMMU 必须「disabled or configured for pass-through translation」，且 IOMMU 只允许 1:1 映射。**页面写的「网卡厂商指南」未找到对应原文**；NVIDIA Networking RDG（Kubernetes 集群）只写了禁用 ACS 与 `iommu=pt` 作为通用性能优化，未把它与 GPUDirect RDMA 绑定 |
| 网卡厂商指南（ACS 与 IOMMU 的设置建议） | 官方文档 | NVIDIA Networking RDG「Kubernetes cluster over NVIDIA Ethernet fabric」，GPUDirect RDMA Test 一节：`https://networking-docs.nvidia.com/sol/rdg+for+a+scalable,+high-performance+kubernetes+cluster+over+nvidia+ethernet+fabric` | 2026-11-29（已重新访问，经重定向） | 原文：「Disable ACS on all PCIe bridge devices in the system」，并注明该步骤「is not persistent and has to be re-applied every time you reboot the server」。页脚写的是“网卡厂商的 GPU 集群网络指南”，此处可对应的是这份 RDG；IOMMU 建议在它的 GPUDirect 一节未出现 |
| `nvidia-smi topo` 图例：PIX、PXB、PHB、NODE、SYS；NODE 指同一 NUMA 节点内跨 PCIe 主桥间互联；页脚称该图例来自 GPUDirect Storage 配置指南 | 二手（图例定义）；出处未核实 | 未找到官方出处。GDS 配置指南与故障排查指南的抓取结果中均无图例；搜索得到的论坛与博客给出了相同定义 | 2026-11-29（GDS 两份指南已重新访问，未找到；定义取自搜索摘要，未逐字核对） | 页脚归属「GPUDirect Storage 配置指南」**未能核实**。`nvidia-smi topo -mp` 的 `-p` 参数未核对。NCCL 的五级不含 NODE，页脚已说明 |
| 页面里的“缺口链”与“拓扑分级不达标”「每个 GPU 配一块 VF 时，配对决定距离」 | 二手（页面内部归纳） | 本站 `01-overview` 与 `note-sriov` 的内部引用，不是外部出处 | 2026-11-29 | 归纳，不是官方说法；页脚未标为归纳，建议在页脚补标（见下） |

## 官方未述与口径

- **IOMMU 与 ACS 的归属。** NCCL 文档把“重定向到 CPU 根复合体、降速甚至挂死”放在 ACS 一节，IOMMU 一节只写「symptoms can look like bugs」。页面 IOMMU 卡片的第一条把它归到 IOMMU 名下，口径偏。本 PR 不改页面，列为待办。
- **IOMMU 的正式要求。** CUDA 文档第 3.4 节写 IOMMU 必须关闭或设为直通（1:1）。NCCL 的 IOMMU 一节另写 bare-metal 上应关闭 IOMMU，否则可能静默损坏设备内存。页面没有写这两条，且把“厂商指南”写成了来源。
- **ACS 与 IOMMU 的关系。** GPUDirect Storage 最佳实践（抓取失败，未能逐字核对）与 NVIDIA 的 Kubernetes RDG 都提到禁用 ACS；RDG 另提到 `iommu=pt` 作为通用优化。不同平台（如 Grace Hopper）有不同建议，官方文档之间有差异，页面未展开。
- **口径并列。** CUDA 文档把“同一上游根复合体”列为最重要限制；NCCL 允许 `NCCL_NET_GDR_LEVEL` 放宽到 SYS，并称 SYS 总是开启。两者口径不同，页面如实并列，不判断具体平台能否在更远的级别直达（与页脚一致）。
- **性能数字。** CUDA 文档不给收益数字，只称跨 QPI/HT 时「may be extremely performance-limited or even not work reliably」。页面没有性能数字，无需补。
- **`NCCL_NET_GDR_READ` 默认值。** 页面只写「随平台而异」，与原文一致。原文的具体默认（2.4.2 起 NVLink 为 1、其余为 0）页面未写，版本以所用文档为准。
- **DMA-BUF 的前置条件。** 要求开放内核模块驱动、内核 5.12+、CUDA 11.7+，页面未写，只说“先确认支持哪种”。若要补充，属于另一个 PR。
- **官方未述。** Kubernetes 中把 GPU 与 VF 配对、并影响 PIX/PXB 距离的具体做法，官方 GPU Operator 文档未述；页面的“配错则直达可能已关闭”是推论。
- **未取到。** `nvidia-smi topo` 的图例原文；GPUDirect Storage 最佳实践 PDF（抓取返回二进制，未能提取正文）；`networking-docs` 的 IOMMU 一节（只验证了 ACS 一节）。
- **页脚需要修正（本 PR 不改，交给 kitsnail）：** (a) 「网卡厂商指南建议关 IOMMU 或直通」一条的出处应改为 CUDA 文档第 3.4 节；(b) 「nvidia-smi topo 图例」的出处未核实，应改为“二手，出处未核实”；(c) IOMMU 卡片中的“重定向”一句应移到 ACS 卡片，或注明出处在 ACS 一节。
