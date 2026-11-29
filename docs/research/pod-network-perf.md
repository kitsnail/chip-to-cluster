# Pod 网络与 RDMA 的性能数字：测量配置、口径与不可外推之处

- 支撑页面：暂无（slug 预留，页面写成后与之同名）
- 最后核对：2026-11-27（抓取日）。2026-11-29 迁移，**迁移时未重新访问官方来源**
- 本文件只**记录**公开渠道与既有记录里的数字及其测量配置，不下「谁更快」的结论，不给选型建议

## 问题

引用性能数字时，读者要同时看到：测的是什么、在什么配置下测的、口径是否可与别处并列。没有这三项，数字不能进页面。

## 结论

1. 每个数字**带单位原样引用，不换算**：Gbit/s、GB/s、Gbps 并列时相差 8 倍。
2. 时延的三种口径（ICMP RTT、TCP 建连、RDMA 小包）与取值（avg、p50、p95、p99）不可互换。
3. Spiderpool 的 IPAM 页**不是五家横评**：Cilium、Calico 在「限制 IP 与 Pod 等量」场景为 NA。引用时 NA 的原因、`v0.8.0` 的含义、测试规模三个限定必须同时出现，不得写成「Spiderpool 比 Calico/Cilium 快」。
4. Cilium 的 benchmark 页：页脚是 Cilium 1.20.5，页内被测版本却是 Cilium 1.9.6 / Calico 3.17.3 / kernel 5.10，且正文数字只在 PNG 图里，文本层没有数值。
5. 验收阈值不是实测值，出现时必须写「阈值」二字。
6. NVIDIA 官方 GDR 页只描述机制，**没有给出任何加速比或带宽数字**。

## 论断与出处

### A. Spiderpool 官方页（类型：官方文档，取用日期 2026-11-27）

出处前缀 `https://spidernet-io.github.io/spiderpool/v1.3/`。

IPAM 页 `concepts/ipam-performance-zh_CN/`：K8s v1.26.7、containerd v1.7.2、Ubuntu 22.04 LTS、kernel 5.15.0-33-generic，10 节点 × 3C 8Gi。场景：100 个 Deployment × 10 副本 = 1000 Pod，测创建到 Running 的总耗时。

| 被测对象 | 限制 IP 与 Pod 等量 | 不限制 IP 数量 | 口径限制 |
| --- | --- | --- | --- |
| Spiderpool v0.8.0 + macvlan | 207 s | 182 s | 首列写作 `Spiderpool based on macvlan v0.8.0`，是被测版本 |
| Whereabouts v0.6.2 + macvlan | 失败 | 2529 s | 「失败」是竞态缺陷，不是可比的性能点 |
| Kube-OVN v1.12.2 | 405 s | 343 s | |
| Cilium v1.14.3 | NA | 215 s | NA：基于 IP block 预分配，做不了该场景 |
| Calico v3.26.3 | NA | 322 s | 同上 |

Whereabouts 的失败过程观测：300 s 内 261 个 Pod；1080 s 时 768 个 IP；2280 s 时 845 个 Pod。单一故障时序，不是性能基线。

IO 页 `concepts/io-performance-zh_CN/`：K8s v1.28.2、containerd 1.6.24、Ubuntu 23.04、kernel 6.2.0-35-generic，NIC Mellanox MT27800 [ConnectX-5]，2 台裸机 × 56C 125Gi，**10 Gbit/s** 接口。对照：Calico v3.26.1（iptables、无隧道）、Cilium v1.14.3（全量 eBPF、无隧道）、Spiderpool v0.8.0 + macvlan。逐字：「所有测试均通过在 10 Gbit/s 网络接口的两个不同裸机节点上运行的容器之间执行。」

| 指标（工具与参数） | Calico | Cilium | Spiderpool 同子网 / 跨子网 | 节点到节点 |
| --- | --- | --- | --- | --- |
| 跨节点 Pod→Pod IP 延时（`sockperf pp --tcp -t 30`），µs | 51.3 | 29.1 | 24.3 / 26.2 | 32.2 |
| netperf TCP_RR（Pod IP，`-r100,100`），rps | 9985.7 | 17571.3 | 19793.9 / 19215.2 | 47560.5 |
| iperf3（Pod IP，`-d -P 1/2/4`），Gbit/s | 3.26 / 4.56 / 8.05 | 9.35 / 9.36 / 9.39 | 9.36 / 9.37 / 9.38 与 9.36 / 9.37 / 9.38 | 9.41 / 9.40 / 9.42 |
| redis-benchmark get / set（Pod IP，`-d 1000`），rps | 45682.96 / 46992.48 | 59737.16 / 59988.00 | 66357.00 / 66800.27 与 67444.45 / 67783.67 | 无 |

Pod→ClusterIP 的对应数字（Spiderpool 分「+ kube-proxy」与「+ 全 eBPF」）：延时 µs 为 Calico 51.9、Cilium 30.2、SP+kube-proxy 36.8、SP+全 eBPF 27.7；TCP_RR rps 为 9782.2、17236.5、16002.3、18992.9；iperf3 Gbit/s（`-P 1/2/4`）Calico 3.06 / 4.63 / 8.02、Cilium 9.35 / 9.35 / 9.38、SP+kube-proxy 3.42 / 6.75 / 9.24、SP+全 eBPF 9.36 / 9.38 / 9.39；redis get/set 依次 46082.95 / 46728.97、60496.07 / 58927.52、45578.85 / 46274.87、63211.12 / 64061.50。同节点 Pod↔Pod 延时在单节点启用 istio-tcpip-bypass 后为 7.643 µs，未启用为 17.335 µs（sockperf）。

### B. Cilium 与 NVIDIA 官方页（类型：官方文档，取用日期 2026-11-27）

| 数字或事实 | 出处 | 口径限制 |
| --- | --- | --- |
| 测试链路 100 Gbit/s（Intel E810-CQDA2 双口，裸机 back-to-back）；CPU 归一化基准点 50 Gbit；多流吞吐用 32 条并发 TCP 连接 | `https://docs.cilium.io/en/stable/operations/performance/benchmark/`（HTTP 200） | 只能作环境指纹与口径。**未取到具体吞吐、延迟数值**：正文数据只在 `_images/bench_*.png` 中 |
| 开启 Hubble 的性能开销 1–15 % | `https://docs.cilium.io/en/stable/operations/performance/tuning/`（HTTP 200） | 区间宽，未附机型、链路与测法，只作量级提示 |
| BIG TCP 适用于 100 Gbit/s 及以上 | 同上 | 无量化收益 |
| WireGuard 与 IPsec：官方称 WireGuard 峰值吞吐更高，IPsec 在 10 Gbit/s 下更省 CPU | benchmark 页 WireGuard 节 | |
| Bandwidth Manager 页只讲配置，无基准数字 | `https://docs.cilium.io/en/stable/network/kubernetes/bandwidth-manager/`（HTTP 200） | |
| GPUDirect RDMA 支持 ConnectX-4 及以后，无数值收益；官方 GDR 页描述机制为「无需把数据拷贝到主机内存」 | `https://docs.nvidia.com/networking/display/gpudirectrdma`（HTTP 200，页脚 Last updated: 2025-06-05） | 未给任何加速比或带宽。`docs.nvidia.com/networking/display/kubernetes/{latest,2501,2601}/*` 与 `docs.nvidia.com/doca/sdk/gpudirect-rdma/` 返回 404，`network-operator.nvidia.com` DNS 解析失败 |

### C. 来自另一仓库的实测记录（类型：实测，**出处不在本仓库**）

下列数字来自早先笔记转录的、另一个仓库（据旧草稿里的路径，是 `mc01-deploy`）的记录：`network/cni-selection.md`、`network/cni-bench/results/analysis.txt`、`network/sriov-roce/`。**本仓库没有副本，本次迁移未核对原文**，使用前须回到原仓库核对。

- **CNI A/B 基准**。配置：集群 `local-maas`，6 节点 × 8 vCPU / Ubuntu 24.04 / kernel 6.8，共享宿主上的虚机；Cilium 1.20.2（`kubeProxyReplacement: false`）与 Calico nftables（chart v3.31.7）先后在同一集群各测一轮；有效路径 MTU 1450，VXLAN udp/4789，Service 数据面统一 kube-proxy nftables；每项 3 轮 × 15 s（部分 n=2）；CPU 取节点 `/proc/stat`，先折算忙核数再算 Gbps/核。
  - 同节点 Pod→Pod TCP：Calico 199.26（198.06–200.95）、Cilium 238.16（232.85–243.47）Gbps；忙核 5.79 / 5.60，Gbps/核 34.4 / 42.5。
  - 同节点 UDP 64B：328,805 / 438,272 pps。跨节点 Pod→Pod TCP：3.17 / 3.75 Gbps，节点报告 1000 Mb/s 链路，瓶颈是虚机交换机与共享宿主 CPU。
  - 跨节点 UDP 1400B（iperf3 不限速）：Calico 1.570 Gbps / 10.26 % 丢包，Cilium 0.910 Gbps / 2.01 %，样本波动大。
  - ICMP RTT（同节点 / 跨节点）：Calico 0.045 / 0.224 ms，Cilium 0.036 / 0.208 ms。TCP 建连 p50（n=200）：Calico 33 / 183 µs，Cilium 49 / 238 µs。
  - 1000 条 NetworkPolicy 下发耗时：Calico 5.4 s → 50.9 s，Cilium 5.3 s → 52.1 s；创建 1000 个 Service：Calico 86.0 s，Cilium 83.6 s。
  - 局限：自述「不要跨时段比较 CPU 绝对值」；同节点路径不经物理网卡，不代表跨节点。
- **SR-IOV / RoCE / GDR 社区实测**。配置：2 节点 × 8 A100、16 × 100 G rail，DOCA-OFED 3.5.0、Network Operator 26.7.1、GPU Operator 26.3.3，每 PF 1 个 VF。
  - NCCL AllReduce busbw（16 GPU，8 GiB）：hostNetwork 190.54、SR-IOV VF 190.55、IPvlan 189.15、DRANET 190.63 GB/s。
  - 经 VF 的逐 rail `ib_write_bw`：96.86–96.88 Gb/s（100 G 线速的 96.9 %）。
  - 两作业共置：未设 Topology Manager 为 43.71 / 26.77 GB/s，设为 `restricted` 为 96.28 / 96.35 GB/s。
  - `exclusive` 模式下优先级失效的单口带宽 54.4 对 96.87 Gb/s；删除 `SriovNetworkNodePolicy` 后 MTU 被重置，96.87 → 88.58 Gb/s（−8.6 %），NCCL 190 → 168 GB/s。
  - 局限：均为单点记录，未给重复次数与交换机配置全文；绝对值属该 100 G / A100 环境。

## 官方未述与口径

- **单位**：Spiderpool IO 页 iperf3 用 Gbits/sec，NCCL busbw 用 GB/s，另一仓库记录用 Gbps（取自 iperf3 的 Gbits/sec）。三者相差 8 倍，不换算。
- **方向**：Spiderpool 的 iperf3 用 `-d`（双向），页面只报一个数，**未说明是单向还是双向之和**。
- **NCCL**：busbw 已含 2(n−1)/n 校正，与裸链路 `ib_write_bw` 的 Gb/s 不同口径，不可直接换算比较；`ib_write_bw`（宿主机内存）与含 GDR 的路径是不同被测路径。
- **时延**：Spiderpool 写 `usec` 且**未说明取值**（avg 还是分位）；另一仓库用 p50/p95，并记录了 avg 5129 µs 对 p50 53 µs 的慢样本污染反例；ICMP RTT、TCP 建连、RDMA 小包（如 `ib_write_lat` 8 B Send 的 p99 RTT/2）三种口径不可互换。
- **CPU**：另一仓库取节点全局 `/proc/stat`（数据面开销在 softirq 中）；Cilium 页归一化到 50 Gbit；两者不可互算。
- **版本落差**：Cilium benchmark 页的版本问题见「结论」第 4 条；该页数字不应进任何对照表。
- **阈值**：具体项目验收规范里的数字是阈值，不是测出来的数，本文件不收录。
- **不可外推**（共同理由：环境不同、只测了单点）：Spiderpool 两页的数字是 10 节点 × 3C 的 IPAM 耗时与 10 Gbit/s 下的小包时延；iperf3 多处已顶到 10 G 线速 9.4，区分度被链路吃掉；rps 类缺并发数、连接数、warm-up、重复次数的说明；istio-tcpip-bypass 的收益依赖单一项目、无复现记录。
- **未取到**：Cilium benchmark 的图表数值（需读图或查 `cilium/cilium-perf-networking`）；Cilium 1.20 时代的公开基准；NVIDIA 侧 GDR 收益数字；Spiderpool IPAM 的测试方法（并发速率、控制器副本数、池规模上限）；Spiderpool IO 页的取值口径；200 G 与 H100 上的公开 VF-GDR 数据。
