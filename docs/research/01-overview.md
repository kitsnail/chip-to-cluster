# 训练 Pod 网络的缺口链：overlay 到附加网卡、地址与路由

- 支撑页面：01-overview
- 最后核对：2026-11-29（迁移与核对日）。官方来源重新访问 6 条（WebFetch，2026-11-29），其余未重新访问；重访结果见「论断与出处」各行的「取用日期」列与末节。
- 迁移来源：`src/01-overview.body.html` 的正文与「来源与口径」；页脚指向的 `mc01-deploy/network/ai-cluster-network/` 在本机可达（`~/data/worklib/src/github.com/kitsnail/mc01-deploy/network/ai-cluster-network/01-overview.html`），本次未逐字比对两者。
- 2026-11-30 补：验收关的三个词（#50），新增 5 份官方原文的论断，见「验收关的三个词」一节；其余各节日期不变。
- 相关依据：`overlay-underlay.md`、`secondary-nic-cni.md`、`spiderpool.md`、`sriov-rdma.md`、`pod-network-perf.md`（只参考其口径，本页不用性能数字）。

## 问题

训练 Pod 为什么会有多块网卡、每块网卡的地址与路由各由谁配；每一步新增的配置解决了上一步留下的哪个缺口；全部配好后，还有哪些静默降级要在验收时查。

## 结论

1. 第一块网卡由主 CNI 接入，overlay 在节点间 IP/UDP 可达时够用；需要 Pod IP 直接对外路由时，才需要 underlay。
2. 计算流量需要设备直通，附加网卡（SR-IOV VF、macvlan、host-device 等）承接；Multus 只负责挂接，不分配设备。
3. 附加网卡带来地址与路由两个新缺口：地址要明确来源（独立池、固定 IP），回包要按源地址走策略路由，默认路由要显式归属某一块网卡。
4. 页面的四个决定（D1–D4）是按缺口顺序排的，D3、D4 都以 D2 选了「加」为前提。
5. 验收关的四类静默降级分别来自 D2、D3、整体拓扑，依据主要是社区实测与源码阅读，不是官方逐字规则。

## 论断与出处

类型：官方文档 / 实测 / 二手。「重访」列：✓ 为 2026-11-29 实际访问并核对，「未重访」为沿用 `overlay-underlay.md` 等依据文件的记录。

### D1 第一块网卡：overlay 或 underlay

| 论断 | 类型 | 出处 | 取用日期 | 重访 | 范围与口径 |
| --- | --- | --- | --- | --- | --- |
| 未配置时 Cilium 自动运行在 overlay 模式；只要节点间能用 IP/UDP 互通，底层拓扑无关 | 官方文档 | `https://docs.cilium.io/en/stable/network/concepts/routing/`（见 `overlay-underlay.md`） | 2026-11-29 | ✓ | 逐字：「When no configuration is provided, Cilium automatically runs in this mode.」 |
| overlay 封装底层不认识的包（如 Pod IP）；Calico 官方建议尽量不用 overlay | 官方文档 | `https://docs.tigera.io/calico/latest/networking/determine-best-networking`；`.../configuring/vxlan-ipip` | 2026-11-29（vxlan-ipip） | ✓（仅「一般建议不用封装」这句） | 重访原句为「In general, we recommend running Calico without network overlay/encapsulation.」页面「离开 workload 的包就是上线包」一句，重访未找到，**不据此下结论** |
| overlay 下集群外无法直连 Pod IP；Pod IP 直接可路由在运维上可能更简单 | 官方文档 | Calico determine-best-networking（见 `overlay-underlay.md`） | 2026-11-27 | 未重访 | |
| Kubernetes 只要求有一个实现网络模型的 CNI 插件；第一块网卡归 CNI 插件，附加网卡由 Multus 挂接 | 官方文档 | `https://kubernetes.io/docs/concepts/extend-kubernetes/compute-storage-net/network-plugins/`；Multus README（见 `overlay-underlay.md`） | 2026-11-27 | 未重访 | 官方没有说附加网卡只有这一条路径 |
| 同子网内不封包（cross-subnet 折中） | 官方文档 | Calico vxlan-ipip（见 `overlay-underlay.md`） | 2026-11-27 | 未重访（重访时未核到逐字句） | 「同子网不封包，性能同非 overlay」只在 `overlay-underlay.md` 的逐字摘录里 |

### D2 附加网卡：要不要加，加哪一种

| 论断 | 类型 | 出处 | 取用日期 | 重访 | 范围与口径 |
| --- | --- | --- | --- | --- | --- |
| Cilium 与 Calico 官方文档不覆盖 SR-IOV 与设备直通 | 官方文档（负证据） | 见 `overlay-underlay.md` 的负证据行 | 2026-11-27 | 未重访 | 只说明文档不覆盖，不说明功能不存在 |
| 设备由 device plugin 声明、kubelet 逐容器分配；Multus 读出分配结果，不分配设备 | 官方文档 | multus-cni `docs/device-resource-assignment.md`（见 `secondary-nic-cni.md`） | 2026-11-27 | 未重访 | |
| 附加网络可用 `default-route` 键承担默认路由；官方提醒可能影响经集群默认网络转发的流量 | 官方文档 | multus-cni `docs/how-to-use.md` | 2026-11-29 | ✓ | 重访原文：「this may impact some functionality of getting traffic to route over the cluster-wide default network.」 |
| 有 delegates 时，第一个 delegate 的网络用于 Pod IP | 官方文档 | multus-cni `docs/how-to-use.md` | 2026-11-29 | ✓ | 重访原文：「the first delegates network will be used for "Pod IP".」 |
| SR-IOV VF 由 PF 下发配置，VF 的创建在 SR-IOV CNI 范围之外 | 官方文档 | `https://github.com/k8snetworkplumbingwg/sriov-cni/blob/master/README.md`（见 `sriov-rdma.md`） | 2026-11-27 | 未重访 | 逐字：「Creating VFs is outside the scope of the SR-IOV CNI plugin.」 |
| 「计算流量走附加网卡」的设计选择（每 rail 一块附加网卡）是示例假设 | 实测（示例） | 见「来源与口径」：另一仓库交付材料，本仓库只有转述 | — | 未重访 | 作示例，不是上游设计要求 |

### D3 地址：从哪来

| 论断 | 类型 | 出处 | 取用日期 | 重访 | 范围与口径 |
| --- | --- | --- | --- | --- | --- |
| NAD 可配置 IPAM；某些插件沿用前序 Result；host-device 可用宿主接口网络 | 官方文档 | cni.dev host-device / 多个 CNI 页（见 `secondary-nic-cni.md`） | 2026-11-27 | 未重访 | |
| 独立地址池与 StatefulSet 复用原 IP；Deployment 只能固定 IP 范围 | 官方文档 | Spiderpool v1.3 `concepts/ipam-des-zh_CN/`（见 `spiderpool.md`） | 2026-11-27 | 未重访 | 只适用于 Spiderpool，不是 CNI 通用行为 |
| Calico 请求特定地址或池等特性需 calico-ipam，host-local 下不可用 | 官方文档 | `https://docs.tigera.io/calico/latest/reference/configure-cni-plugins`（见 `overlay-underlay.md`） | 2026-11-27 | 未重访 | |

### D4 路由：回包走哪条路，默认路由归谁

| 论断 | 类型 | 出处 | 取用日期 | 重访 | 范围与口径 |
| --- | --- | --- | --- | --- | --- |
| 多网卡下 main 表通常放不下两条默认路由；策略路由按源地址分表是显式解 | 官方文档 | Spiderpool v1.3 `usage/spider-ippool-zh_CN/`；`man 8 ip-rule`（见 `spiderpool.md`、`overlay-underlay.md`） | 2026-11-27 | 未重访 | 「main 表放不下」是 Spiderpool 的说法，本页作一般论断前应注明 |
| 池带网关时生成默认路由，池的 `routes` 不要再配 0.0.0.0/0 | 官方文档 | Spiderpool v1.3 `reference/crd-spiderippool`、`usage/route-zh_CN/`（见 `spiderpool.md`） | 2026-11-27 | 未重访 | 逐字：「please don't set default route 0.0.0.0/0 if property gateway exists」 |
| 严格 rp_filter 下，接口不是最优反向路径的包校验失败并默认丢弃；非对称路由推荐 loose | 官方文档 | `https://docs.kernel.org/networking/ip-sysctl.html` | 2026-11-29 | ✓ | 重访：严格模式 1、宽松模式 2，缺省值为 0。页面 D4 未直接引用，本页用于解释「回包从错的网卡出去」 |
| coordinator 解决 underlay Pod 访问 ClusterIP、多网卡路由来回一致、固定 Pod MAC 前缀；**不写解决 Pod 与宿主机连通** | 官方文档 | Spiderpool v1.3 `concepts/coordinator-zh_CN/`（见 `spiderpool.md`） | 2026-11-29 | ✓ | 重访结论：页面未说明 Pod 与主机连通，只提 ClusterIP 与 hijackCIDR 的转发路径 |

### 验收关：四类静默降级

| 论断 | 类型 | 出处 | 取用日期 | 重访 | 范围与口径 |
| --- | --- | --- | --- | --- | --- |
| GID 索引取错导致连通性时好时坏；GID 索引的 netdev 与类型有内核定义的 sysfs 文件 | 官方文档（sysfs 定义）+ 二手（现象） | 内核 `sysfs-class-infiniband`（见 `sriov-rdma.md`）；现象取自 mc01-deploy 的 sriov-roce 材料 | 2026-11-27 | 未重访 | 现象是**二手**，来自社区材料，官方不述 |
| 优先级标记（VF 的 PCP、应用的 DSCP）未生效导致带宽低于预期 | 二手 | mc01-deploy 的 sriov-roce 材料 | — | 未重访 | 「落到默认队列」一类机制官方未述，页面不陈述 |
| GPU 与 VF 错位使 GPU 走非本地 rail | 二手 | 同上 | — | 未重访 | 配对关系见 02 页，本页不展开 |
| 拓扑分级不达标时 NCCL 对 GPU 与网卡的距离设门限，超出即关 GDR | 二手（NCCL 源码阅读） | 同上 | — | 未重访 | 官方 NVIDIA GDR 页只描述机制，无门限数字（见 `sriov-rdma.md`） |

- 「来自哪个决定」一列是本页的对应，不是上游的分类。
- 页面写 GID 静默降级时只写「连通性时好时坏」，取自一份材料；另一份写作「连不通，或时通时断」，两种说法未统一，本页取前者。

### 验收关的三个词：GID、rail、PCP 与 DSCP（#50，2026-11-30 补）

补词表（不新建叶页）：一行一个论断，定义取自官方原文（内核 ABI 文档、NVIDIA MLNX_OFED 的 RoCE 手册页、RFC 2474、NVIDIA DGX SuperPOD H100 参考架构的网络页），本日重新抓取并按 ADR-0010 走完 S1 到 S3；「错了表现」只有社区材料，核对=不确定。词表问题清单：1. GID 是什么，与 RoCE 版本、sysfs 文件的关系？2. rail 在本站是什么？3. PCP 与 DSCP 分别在哪一层？4. 官方定义的部分与社区二手现象如何分开？

| 论断 | 类型 | 出处 | 取用日期 | 核对 | 范围与口径 |
| --- | --- | --- | --- | --- | --- |
| 每个 GID 索引在 sysfs 下有 gid_attrs/ndevs/<gid-index>，指向该 GID 关联的网络设备名。 | 官方文档 | https://raw.githubusercontent.com/torvalds/linux/master/Documentation/ABI/stable/sysfs-class-infiniband（L227，sha256 b3be5005ac82） | 2026-11-30 | 支持 | 逐字：「The net-device's name associated with the GID resides」；版本：主线 master；条件：无（路径写作 <hca>/ports/<port-number>/gid_attrs/ndevs/<gid-index>） |
| 每个 GID 索引在 sysfs 下有 gid_attrs/types/<gid-index>，类型为 IB/RoCE v1 或 RoCE v2。 | 官方文档 | https://raw.githubusercontent.com/torvalds/linux/master/Documentation/ABI/stable/sysfs-class-infiniband（L234，sha256 b3be5005ac82） | 2026-11-30 | 支持 | 逐字：「The RoCE type of the associated GID resides at index <gid-index>.」；版本：主线 master；条件：类型字符串为「IB/RoCE v1」（含 IB 与 RoCE v1 的 GID）或「RoCE v2」，不要简写成「v1」 |
| GID 值可从 /sys/class/infiniband/{device}/ports/{port}/gids/{index} 读取。 | 官方文档 | https://docs.nvidia.com/networking/display/mlnxofedv24010331/rdma+over+converged+ethernet+(roce)（L182，sha256 c811dba8e67f） | 2026-11-30 | 支持 | 逐字：「/sys/class/infiniband/{device}/ports/{port}/gids/{index}」；版本：mlnxofedv24010331（页面未注明具体版本）；条件：路径是 NVIDIA 文档写法 {device}/{port}/{index}；内核 ABI 写作 <hca>/<port-number> |
| RoCE 口的 GID 表项在以太网设备配置 IP 地址时产生，每项含 GID 值、类型与网络设备。 | 官方文档 | https://docs.nvidia.com/networking/display/mlnxofedv24010331/rdma+over+converged+ethernet+(roce)（L174，sha256 c811dba8e67f） | 2026-11-30 | 支持 | 逐字：「GID table entries are created whenever an IP address is configured on one of the Ethernet devices of the NIC's ports.」；版本：mlnxofedv24010331（页面未注明具体版本）；条件：限定「RoCE 端口」；触发条件是在该 NIC 端口的以太网设备上配 IP |
| GID 表中同一 GID 值有两条，类型不同（RoCE v1 与 v2 各一条），按每个 IP 一对产生 | 官方文档 | https://docs.nvidia.com/networking/display/mlnxofedv24010331/rdma+over+converged+ethernet+(roce)（L178，sha256 c811dba8e67f） | 2026-11-30 | 支持 | 逐字：「The GID table is occupied with two GIDs, both with the same GID value but with different types.」；版本：mlnxofedv24010331（页面未注明具体版本）；条件：「示例中」可去掉但需说明是每个 IP 一对；类型 v1/v2 取自 L171 与示例表，L178 未点名（核对者判「部分」，论断已按条件改写，改写后的句子由本表登记者核对） |
| IPv4 的 GID 是 IPv4-mapped IPv6 地址；IPv6 的 GID 就是 IPv6 地址本身。 | 官方文档 | https://docs.nvidia.com/networking/display/mlnxofedv24010331/rdma+over+converged+ethernet+(roce)（L178，sha256 c811dba8e67f） | 2026-11-30 | 支持 | 逐字：「IPv4 GID is an IPv4-mapped IPv6 address, while IPv6 GID is the IPv6 address itself.」；版本：mlnxofedv24010331（页面未注明具体版本）；条件：无；不要延伸到 L178 后半句的 L3 头描述（原文该句自身行文混乱） |
| 连接型（RC/UC）QP 从 INIT 改到 RTR 时，地址向量（AV）要指定源 GID 在端口 GID 表中的索引，该索引上的 GID 类型决定 QP 的 RoCE 类型 | 官方文档 | https://docs.nvidia.com/networking/display/mlnxofedv24010331/rdma+over+converged+ethernet+(roce)（L189，sha256 c811dba8e67f） | 2026-11-30 | 支持 | 逐字：「The GID type in that index will be used to set the RoCE type of the QP.」；版本：mlnxofedv24010331（页面未注明具体版本）；条件：限定 RC/UC（连接型）QP，且是 QP 从 INIT 改到 RTR 时；UD QP 做法不同，原文未述（核对者判「部分」，论断已按条件改写，改写后的句子由本表登记者核对） |
| RDMA_CM 由自己决定源 GID 并从 GID 表取得；同一 GID 值可有多个实例，查找还需按 GID 类型。 | 官方文档 | https://docs.nvidia.com/networking/display/mlnxofedv24010331/rdma+over+converged+ethernet+(roce)（L191，sha256 c811dba8e67f） | 2026-11-30 | 支持 | 逐字：「The RDMA_CM decides upon the source GID to be used and obtains it from the GID table.」；版本：mlnxofedv24010331（页面未注明具体版本）；条件：查找用的 GID 类型是 RDMA_CM 模块的全局值，用 cma_roce_mode 改；仅限 RDMA_CM 应用 |
| 示例中端口 1 的索引 0/1 是默认 GID，每种 RoCE 类型各一个。 | 官方文档 | https://docs.nvidia.com/networking/display/mlnxofedv24010331/rdma+over+converged+ethernet+(roce)（L244，sha256 c811dba8e67f） | 2026-11-30 | 支持 | 逐字：「Entries on port 1 index 0/1 are the default GIDs, one for each supported RoCE type」；版本：mlnxofedv24010331（页面未注明具体版本）；条件：必须标「示例表」；该句说的是该示例，不是通则（原文示例说明与表内容并不完全对得上，如 2/3 的 IP） |
| 示例中带 VLAN 的索引（4/5，eth1.100）上 QP 的报文带 VLAN 头（VID=100）。 | 官方文档 | https://docs.nvidia.com/networking/display/mlnxofedv24010331/rdma+over+converged+ethernet+(roce)（L247，sha256 c811dba8e67f） | 2026-11-30 | 支持 | 逐字：「Packets from a QP that is associated with these GID indexes will have a VLAN header (VID=100)」；版本：mlnxofedv24010331（页面未注明具体版本）；条件：必须标「示例」；4/5 对应 eth1.100（VLAN 子接口），该行未出现在示例表里，只在说明文字中 |
| VLAN 标记的以太网帧带 3 位优先级字段，其值由 IB 的 SL 字段取低 3 位得到。 | 官方文档 | https://docs.nvidia.com/networking/display/mlnxofedv24010331/rdma+over+converged+ethernet+(roce)（L158-158，sha256 c811dba8e67f） | 2026-11-30 | 支持 | 逐字：「The value of this field is derived from the IB SL field by taking the 3 least significant bits of the SL field」；版本：mlnxofedv24010331（页面未注明具体版本）；条件：原文称「3 位优先级字段（priority field）」，此处未写 PCP；SL 本身来自 TOS 高 3 位（L369-370）；仅 VLAN 帧（L373） |
| 驱动中按 PCP = SL & 7 把 SL 转成 PCP（原文括号写作 TOS，照原文摘）。 | 官方文档 | https://docs.nvidia.com/networking/display/mlnxofedv24010331/rdma+over+converged+ethernet+(roce)（L371-372，sha256 c811dba8e67f） | 2026-11-30 | 支持 | 逐字：「PCP = SL & 7 (take the 3 least significant bits of the TOS field)」；版本：mlnxofedv24010331（页面未注明具体版本）；条件：页面写「SL 的低 3 位」，不要抄成「TOS 的低 3 位」：L372 括号写 TOS 与公式 SL & 7 不符；此转换发生在 hardware driver，上一步 TOS>>5 在 rdma_cm 内核驱动；页面不用 |
| SL 只在流量走带 VLAN 标签的帧时才影响 PCP。 | 官方文档 | https://docs.nvidia.com/networking/display/mlnxofedv24010331/rdma+over+converged+ethernet+(roce)（L373-373，sha256 c811dba8e67f） | 2026-11-30 | 支持 | 逐字：「SL affects the PCP only when the traffic goes over tagged VLAN frames.」；版本：mlnxofedv24010331（页面未注明具体版本）；条件：无；页面不用 |
| NVIDIA 手册有一节标题为「Defining Ethernet Priority (PCP in 802.1q Headers)」，下面只有 ibv_rc_pingpong 的两条命令与输出，没有 -g、-i、-l 的说明 | 官方文档 | https://docs.nvidia.com/networking/display/mlnxofedv24010331/rdma+over+converged+ethernet+(roce)（L331-338，sha256 c811dba8e67f） | 2026-11-30 | 支持 | 逐字：「Define Ethernet priority on the server.」；版本：mlnxofedv24010331（页面未注明具体版本）；条件：小节标题含「PCP」，但命令段没有任何选项说明，也没有 PCP/优先级选项的文字；页面不得写「-l 设 PCP」或「-l 是 SL」，除非另有出处（核对者判「部分」，论断已按条件改写，改写后的句子由本表登记者核对）；页面只用其小节标题，与 L158「VLAN 帧带 3 位优先级字段」合并出「PCP 即该字段」，不用命令段 |
| 使用 RoCE 的常规做法是 PFC，端点与交换机都要开 | 官方文档 | https://docs.nvidia.com/networking/display/mlnxofedv24010331/rdma+over+converged+ethernet+(roce)（L251-251，sha256 c811dba8e67f） | 2026-11-30 | 支持 | 逐字：「To use PFC, it must be enabled on all endpoints and switches in the flow path.」；版本：mlnxofedv24010331（页面未注明具体版本）；条件：「常规做法」对应原文 normal and optimal；全局流控可用但「通常不可取，出于性能」；页面不用 |
| 原文此处把 PCP 写作 Port Control Protocol | 官方文档 | https://docs.nvidia.com/networking/display/mlnxofedv24010331/rdma+over+converged+ethernet+(roce)（L254-254，sha256 c811dba8e67f） | 2026-11-30 | 支持 | 逐字：「either use global pause or Port Control Protocol (PCP) for priority flow control」；版本：mlnxofedv24010331（页面未注明具体版本）；条件：只能说「原文此处写作 Port Control Protocol」，是该文档的写法，与 L330 小节的「PCP in 802.1q」用法不一致；页面不要据此定义 PCP；原文 L255 同样写作 Port Control Protocol（共两处） |
| ToS 字段 8 位，DSCP 字段 6 位，设 DSCP 值 X 要把 ToS 设成 X×4 | 官方文档 | https://docs.nvidia.com/networking/display/mlnxofedv24010331/rdma+over+converged+ethernet+(roce)（L405-405，sha256 c811dba8e67f） | 2026-11-30 | 支持 | 逐字：「The ToS field is 8 bits, while the DSCP field is 6 bits. To set a DSCP value of X, you need to multiply this value by 4 (SHIFT 2).」；版本：mlnxofedv24010331（页面未注明具体版本）；条件：语境是 Force DSCP 的 traffic_class（0-255）；通则是 X×4（SHIFT 2），24→96 只是例子；原文该句写「ToS bit」，不严谨 |
| RFC 2474 的 DS 字段旨在取代 IPv4 TOS 八位组与 IPv6 Traffic Class 八位组的现有定义；其中 6 位为 DSCP，其余 2 位为当前未用（CU） | 官方文档 | https://www.rfc-editor.org/rfc/rfc2474.txt（L375-377，sha256 c490f3e15aa0） | 2026-11-30 | 支持 | 逐字：「Six bits of the DS field are used as a codepoint (DSCP) to select the」；版本：RFC 2474（1998-12）；条件：写「旨在取代（intended to supersede）IPv4 TOS 与 IPv6 Traffic Class 八位组的现有定义」，不要写成已取代；CU 位的用途 RFC 2474 称超出本文，别补 ECN（核对者判「部分」，论断已按条件改写，改写后的句子由本表登记者核对） |
| DS codepoint 是 DS 字段中 DSCP 部分的一个具体取值（6 位） | 官方文档 | https://www.rfc-editor.org/rfc/rfc2474.txt（L263-263，sha256 c490f3e15aa0） | 2026-11-30 | 支持 | 逐字：「Codepoint: a specific value of the DSCP portion of the DS field.」；版本：RFC 2474（1998-12）；条件：6 位出自 L375 与 L385-387 的图，L263 本身未写位数 |
| NVIDIA DGX SuperPOD H100 参考架构的计算网络里，每 32 个节点一组为 rail-aligned，每个 rail 的流量到同一 SU 内其他 31 个节点都是一跳 | 官方文档 | https://docs.nvidia.com/dgx-superpod/reference-architecture-scalable-infrastructure-h100/latest/network-fabrics.html（L40-40，sha256 b80a8483cf16） | 2026-11-30 | 支持 | 逐字：「Traffic per rail of the DGX H100 systems is always one hop away from the other 31 nodes in a SU.」；版本：DGX SuperPOD H100 参考架构（页面未注明具体版本）；条件：限定：127 节点 DGX SuperPOD 的 DGX H100、InfiniBand 计算网络；SU=32 节点见 L81 脚注；「一跳」未说明经哪层；这是具体配置，不能推出 rail 的通用定义（核对者判「部分」，论断已按条件改写，改写后的句子由本表登记者核对） |
| NVIDIA DGX SuperPOD H100 参考架构原文写「节点之间或 rail 之间的流量经过 spine 层」，「节点之间」的范围原文未界定 | 官方文档 | https://docs.nvidia.com/dgx-superpod/reference-architecture-scalable-infrastructure-h100/latest/network-fabrics.html（L40-40，sha256 b80a8483cf16） | 2026-11-30 | 支持 | 逐字：「Traffic between nodes, or between rails, traverses the spine layer.」；版本：DGX SuperPOD H100 参考架构（页面未注明具体版本）；条件：限定同上（Figure 5 的 SuperPOD 计算网络）；不要写成「所有节点间流量都过 spine」，与同一段前句「同 rail 同 SU 一跳」并列，原文未界定「节点之间」的范围（核对者判「部分」，论断已按条件改写，改写后的句子由本表登记者核对）；页面不用 |
| PCP 是 802.1q 头里 VLAN 标签的 3 位优先级字段 | 官方文档 | NVIDIA MLNX_OFED 手册 RoCE 页（见上，L158 与 L330 小节标题合并） | 2026-11-30 | 不确定 | 由「VLAN 帧带 3 位优先级字段」与小节标题「PCP in 802.1q Headers」两处合并，原文没有一句直接写「PCP 就是这个字段」，页脚声明为合并所得；未单独核对 |
| GID 取错的现象是连通性时好时坏 | 二手 | 某 SR-IOV RoCE 项目交付材料（见本文件上一节「验收关」同名行） | — | 不确定 | 社区材料的说法，另一份记作「连不通，或时通时断」，两说未统一；官方文档不述；页面只写前者并在页脚声明 |
| 优先级标记未生效的现象是带宽低于预期 | 二手 | 同上 | — | 不确定 | 社区材料的说法，具体表现各有说法；「落到默认队列」一类机制官方未述，页面不陈述；页面只写「带宽低于预期」 |
| GPU 与 rail 的 VF 错位的现象是 GPU 走了非本地的 rail | 二手 | 同上 | — | 不确定 | 社区材料的说法；官方未述；页面只写这一句，不展开配对关系 |
| 本页用「rail」指节点上一块计算网卡连同它接入的那张计算网络，一个节点有 R 个；每个 rail 单独请求一块附加网卡、各有一份 NAD 和地址池 | 实测（示例） | 另一仓库的交付材料设计，本仓库只有转述 | — | 不确定 | 本站的用法，不是上游术语；官方只有 SuperPOD 参考架构里的 rail-aligned 一处用例（见上），没有给 rail 下定义；页面把 R、T 当示例假设，并在页脚声明 |

- 核对者读出的口径：PCP = SL & 7 的原文括号写的是 TOS，与公式不符，页面不写这条换算，若以后写，按「SL 的低 3 位」；原文有两处写法，一处是 802.1q 头里的优先级，一处把 PCP 写作 Port Control Protocol，页面只取前者。DSCP 乘 4 的通则出现在该手册讲强制 DSCP 的一节，换算与 RDMA_CM 的 TOS 路径是否同一条，原文没说。
- 示例说明与示例表在原文里不完全对应（说明里的 IP、索引 4–7 在表里没有），页面引用示例只写原文文字说了的部分。
- 本地原文：`scratch/topics/vocab-gid-rail-pcp/sources/`（5 份），不入库。

## 官方未述与口径

- **官方未述，页面不补**：附加网卡与 Pod 默认路由的完整组合规则（只有 Multus 的 `default-route` 一句提醒）；Multus 之外的 SR-IOV、device plugin 与 CNI 组合的官方示例；GID 随 netns 走的机制（上游标为推断，本页不陈述）。
- **官方沉默，本页不据此论断**：coordinator 是否解决 Pod 与宿主机连通（重访结论：页面未写）。页面 D4 与验收关未引用它来解释这一点。
- **示例假设**：`R × T` 的 NAD 与地址池数量、「每个 rail 单独请求一块附加网卡」，取自另一仓库的交付材料设计，是示例，不是上游要求。
- **二手**：验收关的四类降级、优先级与 GID 的现象描述，只来自 mc01-deploy 的 sriov-roce 材料与社区实测；官方文档没有逐字规则。材料共列六个坑，页面只取四个，另两个（IOMMU 参数、MTU 被重置）不在本页。
- **重访的边界**：本次共访问 6 个 URL，其中 ipvlan CNI 页不是本页论断，结果留给 `secondary-nic-cni.md` 对照，本页未引用。其余多数论断沿用依据文件的记录，标「未重访」。
- **不在本页范围**：性能数字（见 `pod-network-perf.md`）、InfiniBand（页面明确不覆盖）、配对关系（见 02 页）。
