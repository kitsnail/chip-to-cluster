# 训练集群后端网络：InfiniBand、RoCE、普通以太网，丢包时谁兜底

- 支撑页面：`note-roce`
- 最后核对：2026-11-30（S1 重新抓取全部来源，S2 机械校验 PASS，S3 逐句核对 33 条）
- 上游版本：NVIDIA《Introduction to InfiniBand》白皮书 Rev 1.90；《IB vs Ethernet Clustering》白皮书（编号 100）；《Deploying QoS in InfiniBand based Data Center Networks》白皮书 Rev 1.0；MLNX_OFED 23.10 LTS 的 RoCE 页与 NVIDIA SM 页；微软《RDMA over Commodity Ethernet at Scale》（SIGCOMM 2016）；Zhu 等《Congestion Control for Large-Scale RDMA Deployments》（SIGCOMM 2015）；Meta 工程博客（2024-08-05，二手）

## 问题

训练集群的后端网络有三条常见路：InfiniBand、RoCE（无损或有损）、普通以太网 TCP。它们在「丢包时谁来兜底」上有什么区别？读者选型时要付出什么？

## 结论

1. InfiniBand 的不丢包是链路层机制（基于信用的链路层流控）带来的，官方原文直接写着：接收端有缓冲才发。（依据：表第 3、5 行）
2. RoCEv2 把 RDMA 封装在 UDP/IP 里，目的端口 4791。是否无损由以太网侧的 PFC 等配置决定，无损的正常做法是用 PFC，且要在路径上所有端点与交换机启用。（依据：表第 6、7、8 行）
3. 信用环与 PFC 暂停环都是「依赖形成环 → 死锁」的形状。NVIDIA 的 SM 文档用 UPDN 路由专门防环路死锁；微软的死锁是 PFC 与泛洪交互破坏路由的实例。（依据：表第 12–16 行、第 24 行）
4. 丢包代价取决于网卡的重传实现：微软的实验里，当年的 go-back-0 在 1/256 丢包下让链路跑满而应用零进展，随后改为 go-back-N。（依据：表第 18–21 行）
5. 大规模 RoCE 与 InfiniBand 都有公开的训练集群案例；Meta 在 RoCE 上关掉 DCQCN 只留 PFC、由接收端控制发送节奏。（依据：表第 28、29 行；Meta 两套集群都建了只有博客旁证，见官方未述）

## 论断与出处

表里每条都是 S3 核对过的原文：出处写行号与落盘原文的 sha256 前缀，「核对」列按 ADR-0010 的四值。

| 论断 | 类型 | 出处 | 取用日期 | 核对 | 范围与口径 |
| --- | --- | --- | --- | --- | --- |
| RDMA 是网卡直接读写对端内存，无需 CPU 参与 | 官方文档 | https://docs.nvidia.com/networking/display/mlnxofedv23102131201lts/rdma-over-converged-ethernet-roce（L2211，sha256 30d6a4e555b9） | 2026-11-30 | 支 | MLNX_OFED 23.10 LTS 页面；持：原文即 RDMA 为"直接在两应用内存间、无 CPU 参与"的远程内存访问，网卡为默认执行者，语义一致。 |
| RDMA 传输协议由网卡硬件执行 | 官方文档 | https://docs.nvidia.com/networking/display/mlnxofedv23102131201lts/rdma-over-converged-ethernet-roce（L2211，sha256 30d6a4e555b9） | 2026-11-30 | 支 | MLNX_OFED 23.10 LTS 页面；持：原文直说硬件 offload 利用该 RDMA 传输，即由网卡硬件执行。 |
| InfiniBand 用基于信用的链路层流控：接收端给发送端信用，没有缓冲就不发 | 官方文档 | https://network.nvidia.com/pdf/whitepapers/IB_Intro_WP_190.pdf（L582，sha256 92f43d2b1c4c） | 2026-11-30 | 支 | InfiniBand 白皮书 Rev 1.90，PDF 经 gs 转文本；持：原文为基于信用的链路层流控，接收端给出 credit，未通告缓冲即不发送。 |
| 信用流控按虚拟通道（VL）分别进行 | 官方文档 | https://network.nvidia.com/pdf/whitepapers/deploying_qos_wp_10_19_2005.pdf（L411，sha256 8b425264b841） | 2026-11-30 | 支 | Deploying QoS 白皮书 Rev 1.0，PDF 经 gs 转文本；持：原文字面即"按虚拟通道逐个发放 credit"。 |
| InfiniBand 设计上不靠丢包：数据要接收端广播有缓冲才发 | 官方文档 | https://network.nvidia.com/pdf/whitepapers/deploying_qos_wp_10_19_2005.pdf（L408，sha256 8b425264b841） | 2026-11-30 | 支 | Deploying QoS 白皮书 Rev 1.0，PDF 经 gs 转文本；持：当前摘录含"lossless fabric…do not drop packets"并紧接"To achieve this, IBA defines a credit based link-level flow control"，信用流控即凭接收端可用缓冲才发，整条成立。 |
| RoCEv2 把 RDMA 封装进 UDP/IP，目的端口 4791 | 官方文档 | https://docs.nvidia.com/networking/display/mlnxofedv23102131201lts/rdma-over-converged-ethernet-roce（L2248，sha256 30d6a4e555b9） | 2026-11-30 | 支 | MLNX_OFED 23.10 LTS 页面；持：摘录逐字含 RoCEv2、UDP、专用端口 4791；"IP"为常理补充。 |
| RoCE 无损的正常做法是用 PFC，且要在路径上所有端点与交换机启用 | 官方文档 | https://docs.nvidia.com/networking/display/mlnxofedv23102131201lts/rdma-over-converged-ethernet-roce（L2662，sha256 30d6a4e555b9） | 2026-11-30 | 支 | MLNX_OFED 23.10 LTS 页面，RoCE Lossless Ethernet Configuration 一节；持：原文即正常且最优做法是用 PFC，且须在路径上所有端点与交换机启用。 |
| PFC 按优先级暂停：PG 缓冲超过阈值就生成暂停帧 | 官方文档 | https://www.microsoft.com/en-us/research/wp-content/uploads/2016/11/rdma_sigcomm2016.pdf（L215，sha256 0a0b073ae0f4） | 2026-11-30 | 支 | SIGCOMM 2016 论文，PDF 经 gs 转文本；roce-mlnxofed 无 PG 段落；持：原文为 PG 缓冲占用超 XOFF 阈值即生成暂停帧，摘录含阈值与生成暂停。 |
| PFC 生成的暂停帧针对该优先级 | 官方文档 | https://www.microsoft.com/en-us/research/wp-content/uploads/2016/11/rdma_sigcomm2016.pdf（L216，sha256 0a0b073ae0f4） | 2026-11-30 | 支 | SIGCOMM 2016 论文，PDF 经 gs 转文本；roce-mlnxofed 无 PG 段落；持：原文字面即生成"带优先级 i 的（暂停）帧"。 |
| 微软死锁的起因：ARP 表有条目、MAC 表无条目 | 实测 | https://www.microsoft.com/en-us/research/wp-content/uploads/2016/11/rdma_sigcomm2016.pdf（L261，sha256 0a0b073ae0f4） | 2026-11-30 | 支 | SIGCOMM 2016 论文，第 4.2 节，PDF 经 gs 转文本；持：当前摘录即"MAC address is present in the ARP table, but there is no entry in the MAC address table"，不完整 ARP 条目的两半都在。 |
| 交换机把发往这类目标的无损包泛洪到所有端口 | 实测 | https://www.microsoft.com/en-us/research/wp-content/uploads/2016/11/rdma_sigcomm2016.pdf（L266，sha256 0a0b073ae0f4） | 2026-11-30 | 支 | SIGCOMM 2016 论文，第 4.2 节，PDF 经 gs 转文本；持：原文即此情形交换机把包泛洪到所有端口；该节所有包均为无损包。 |
| 泛洪使四台交换机之间的暂停帧连成环 | 实测 | https://www.microsoft.com/en-us/research/wp-content/uploads/2016/11/rdma_sigcomm2016.pdf（L303，sha256 0a0b073ae0f4） | 2026-11-30 | 支 | SIGCOMM 2016 论文，第 4.2 节，PDF 经 gs 转文本；持：原文字面即四台交换机之间形成暂停帧环，全段归因为泛洪。 |
| 死锁发生后重启所有服务器也不消失 | 实测 | https://www.microsoft.com/en-us/research/wp-content/uploads/2016/11/rdma_sigcomm2016.pdf（L305，sha256 0a0b073ae0f4） | 2026-11-30 | 支 | SIGCOMM 2016 论文，第 4.2 节，PDF 经 gs 转文本；持：原文即即重启所有服务器也不消失。 |
| 微软对策之一：优先级从 VLAN 标签改到 DSCP | 实测 | https://www.microsoft.com/en-us/research/wp-content/uploads/2016/11/rdma_sigcomm2016.pdf（L192，sha256 0a0b073ae0f4） | 2026-11-30 | 支 | SIGCOMM 2016 论文，PDF 经 gs 转文本；持：原文即把包优先级从 VLAN 标签移入 DSCP。 |
| 微软对策之二：ARP 条目不完整时直接丢弃无损包 | 实测 | https://www.microsoft.com/en-us/research/wp-content/uploads/2016/11/rdma_sigcomm2016.pdf（L282，sha256 0a0b073ae0f4） | 2026-11-30 | 支 | SIGCOMM 2016 论文，第 4.2 节，PDF 经 gs 转文本；持：当前摘录跨两栏给出"(3) We drop the lossless packets if … their corresponding ARP entry is incomplete"，条件与动作完整。 |
| 微软对策之三：重传从 go-back-0 改成 go-back-N | 实测 | https://www.microsoft.com/en-us/research/wp-content/uploads/2016/11/rdma_sigcomm2016.pdf（L244，sha256 0a0b073ae0f4） | 2026-11-30 | 支 | SIGCOMM 2016 论文，PDF 经 gs 转文本；持：当前摘录即"should implement go-back-N and … should not implement go-back-0"，正是由 go-back-0 改为 go-back-N。 |
| 活锁实验配置：两台服务器经一台交换机 | 实测 | https://www.microsoft.com/en-us/research/wp-content/uploads/2016/11/rdma_sigcomm2016.pdf（L186，sha256 0a0b073ae0f4） | 2026-11-30 | 支 | SIGCOMM 2016 论文；两服务器经一台交换机；持：当前摘录即"We connected two servers A and B, via a … single switch (W), and carried out three experiments"，配置完整。 |
| 活锁实验丢包率 1/256 | 实测 | https://www.microsoft.com/en-us/research/wp-content/uploads/2016/11/rdma_sigcomm2016.pdf（L197，sha256 0a0b073ae0f4） | 2026-11-30 | 支 | SIGCOMM 2016 论文；每 256 包丢 1 包；持：原文即丢包率为 1/256 (0.4%)，摘录为该率值。 |
| 活锁实验：链路跑满而应用无进展 | 实测 | https://www.microsoft.com/en-us/research/wp-content/uploads/2016/11/rdma_sigcomm2016.pdf（L201，sha256 0a0b073ae0f4） | 2026-11-30 | 支 | SIGCOMM 2016 论文，PDF 经 gs 转文本；持：原文即链路以线速跑满、应用却无进展。 |
| 暂停风暴：一块故障网卡持续发暂停帧传遍全网 | 实测 | https://www.microsoft.com/en-us/research/wp-content/uploads/2016/11/rdma_sigcomm2016.pdf（L320，sha256 0a0b073ae0f4） | 2026-11-30 | 支 | SIGCOMM 2016 论文，第 4.3 节，PDF 经 gs 转文本；持：当前摘录含"a single malfunctioning NIC may block the entire network from transmitting. We call this NIC PFC pause frame storm, or PFC storm"，故障网卡、传遍全网与风暴名俱全，暂停帧为止即风暴。 |
| 队头阻塞：PFC 按端口按优先级停发，会连带停掉无辜的流 | 实测 | https://www.microsoft.com/en-us/research/wp-content/uploads/2016/11/rdma_sigcomm2016.pdf（L302，sha256 0a0b073ae0f4） | 2026-11-30 | 支 | SIGCOMM 2016 论文，第 4.3 节，PDF 经 gs 转文本；持：原文即因队头阻塞对无辜流造成连带伤害，语义一致。 |
| DCQCN 跑在网卡上 | 实测 | https://conferences.sigcomm.org/sigcomm/2015/pdf/papers/p523.pdf（L40，sha256 b0cc51d88d9f） | 2026-11-30 | 支 | SIGCOMM 2015 论文，PDF 经 gs 转文本；持：原文即 DCQCN 实现在 Mellanox 网卡中。 |
| DCQCN 是为大规模 RDMA 部署提出的拥塞控制方案 | 实测 | https://conferences.sigcomm.org/sigcomm/2015/pdf/papers/p523.pdf（L34，sha256 b0cc51d88d9f） | 2026-11-30 | 支 | SIGCOMM 2015 论文，PDF 经 gs 转文本；持：当前摘录含"largescaleinmodern,IP-routeddatacenternetworks"、需"a congestion control protocol…implemented on the NIC"及"We have developed a protocol, called Datacenter QCN (DCQCN) for this purpose"，大规模、拥塞控制与 DCQCN 俱全。 |
| InfiniBand 信用环：NVIDIA 文档讲拓扑与路由要避免成环 | 官方文档 | https://docs.nvidia.com/networking/display/mlnxofedv23102131201lts/nvidia-sm（L3452，sha256 15f18174bb9b） | 2026-11-30 | 支 | nvidia-sm.txt；持：当前摘录即"The UPDN algorithm is designed to prevent deadlocks from occurring in loops of the subnet"，并称非纯 Fat Tree、环路可能死锁时应启用，即路由避环。 |
| 微软结论：规模下的安全问题都能解决 | 实测 | https://www.microsoft.com/en-us/research/wp-content/uploads/2016/11/rdma_sigcomm2016.pdf（L25，sha256 0a0b073ae0f4） | 2026-11-30 | 支 | SIGCOMM 2016 论文摘要，PDF 经 gs 转文本；持：原文字面即规模下 RoCEv2 的安全与扩展性问题都能解决。 |
| 微软结论：RDMA 可在数据中心内部替代 TCP | 实测 | https://www.microsoft.com/en-us/research/wp-content/uploads/2016/11/rdma_sigcomm2016.pdf（L26，sha256 0a0b073ae0f4） | 2026-11-30 | 支 | SIGCOMM 2016 论文摘要，PDF 经 gs 转文本；持：原文字面即 RDMA 可在数据中心内部替代 TCP。 |
| 微软已在生产运行一年半 | 实测 | https://www.microsoft.com/en-us/research/wp-content/uploads/2016/11/rdma_sigcomm2016.pdf（L11，sha256 0a0b073ae0f4） | 2026-11-30 | 支 | SIGCOMM 2016 论文摘要，PDF 经 gs 转文本；持：原文即过去一年半一直在用（RoCEv2 支撑其服务）。 |
| Meta：RoCE 上先 DCQCN 后关闭，只留 PFC | 二手 | https://engineering.fb.com/2024/08/05/data-center-engineering/roce-network-distributed-ai-training-at-scale/（L72，sha256 b69ee71d35ff） | 2026-11-30 | 支 | Meta 工程博客；持：原文即 400G 部署不用 DCQCN、仅用 PFC 已逾一年，前文有调 DCQCN 后关掉。 |
| Meta：靠接收端控制节奏 | 二手 | https://engineering.fb.com/2024/08/05/data-center-engineering/roce-network-distributed-ai-training-at-scale/（L74，sha256 b69ee71d35ff） | 2026-11-30 | 支 | Meta 工程博客；原文未直接写着「同时建 RoCE 与 IB 两套集群」，只与 InfiniBand 作对比；持：原文字面即用接收端驱动的流量准入来限制在途流量。 |
| ECN 标记阈值须设在 PFC 阈值触发之前，DCQCN 才有效；ECN 是出队列阈值、PFC 是入队列阈值 | 实测 | https://conferences.sigcomm.org/sigcomm/2015/pdf/papers/p523.pdf（L309，sha256 b0cc51d88d9f） | 2026-11-30 | 支 | SIGCOMM 2015 论文 §4 前的阈值说明，PDF 经 gs 转文本；持：当前摘录跨栏给出"For DCQCN to be effective, this threshold must be such that PFC threshold is not reached before the switch has a chance to mark packets with ECN"，以及"ECN marking is done on egress queue while PAUSE messages are sent based on ingress queue. Thus, tECN is an egress queue threshold, while tPFC is an ingress queue threshold"，两半俱全。 |
| 优先级组可按端口分别配成无损或有损 | 实测 | https://www.microsoft.com/en-us/research/wp-content/uploads/2016/11/rdma_sigcomm2016.pdf（L213，sha256 0a0b073ae0f4） | 2026-11-30 | 支 | SIGCOMM 2016 论文，DSCP-based PFC 一节，PDF 经 gs 转文本；持：当前摘录即"Internally, at each port…each PG can be conﬁgured as lossless or lossy"，按端口与逐 PG 配成无损或有损俱全。 |
| 丢了包由接收端回 NAK 通知发送端，发送端重发 | 实测 | https://www.microsoft.com/en-us/research/wp-content/uploads/2016/11/rdma_sigcomm2016.pdf（L207，sha256 0a0b073ae0f4） | 2026-11-30 | 支 | SIGCOMM 2016 论文，go-back-0 一节，PDF 经 gs 转文本；持：当前摘录即"pose packet i is dropped. B then sends an NAK(i)… After A receives the NAK, it will restart sending"，丢包→接收端回 NAK→发送端重发俱全。 |
| RDMA 传输实现在网卡里 | 实测 | https://www.microsoft.com/en-us/research/wp-content/uploads/2016/11/rdma_sigcomm2016.pdf（L233，sha256 0a0b073ae0f4） | 2026-11-30 | 支 | SIGCOMM 2016 论文，go-back-0 一节，PDF 经 gs 转文本；持：原文字面即"the RDMA transport is implemented in the NIC"。 |
| InfiniBand 链路层不因缓冲溢出丢包，与以太网相对 | 官方文档 | https://network.nvidia.com/pdf/whitepapers/IB_vs_Ethernet_Clustering_WP_100.pdf（L228，sha256 75d3a252f98c） | 2026-11-30 | 支 | IB vs Ethernet Clustering 白皮书，PDF 经 gs 转文本；持（主会话复核）：原文 "unlike Ethernet, the InfiniBand link level fabric does not drop packets due to buffer overruns"，与以太网相对且不因缓冲溢出丢包俱全。 |

## 官方未述与口径

- **未核到**：NVIDIA 支持站的《RoCE v2 Considerations》与《Introduction to Resilient RoCE》（页面是 JS 渲染，抓回只有外壳）；Onyx 文档的 RoCE 章节网址已 404，页面里的「无损 / 有损」两分法只有 MLNX_OFED 页与微软论文的 PG 配置两句支撑，官方没有给出三种模式的完整说明。
- **未取到**：Meta 论文 PDF（ACM 403、arxiv 编号不对），集群规模与 400 Gbps 等数字不引用；「同时建了两套集群」只有博客正文旁证不足，页面保留，页脚标二手。
- **官方未述、页面也没写**：不同网卡型号的重传实现、丢包率与吞吐的关系曲线、PFC 的优先级数量与映射。
- **口径**：
  - 微软的死锁与活锁都发生在测试集群，不是生产事故。
  - 「信用环与 PFC 环是同一个形状」是页面的类比，官方只分别写了两种环。
  - ECN 阈值一句取自 DCQCN 论文第 4 节前的说明，是论文对 DCQCN 有效性的要求，不是交换机厂商的推荐值。
  - 页面「RoCE，有损」一列的重传描述取自微软论文，适用于当年的网卡实现，不代表今天各型号。
- **范围**：本页比较三类后端网络，iWARP、Ultra Ethernet 未展开；交换机的具体配置命令不在页面内；页面除微软实验与 Meta 文字外没有性能数字。
