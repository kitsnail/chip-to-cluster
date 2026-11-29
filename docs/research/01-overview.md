# 训练 Pod 网络的缺口链：overlay 到附加网卡、地址与路由

- 支撑页面：01-overview
- 最后核对：2026-11-29（迁移与核对日）。官方来源重新访问 6 条（WebFetch，2026-11-29），其余未重新访问；重访结果见「论断与出处」各行的「取用日期」列与末节。
- 迁移来源：`src/01-overview.body.html` 的正文与「来源与口径」；页脚指向的 `mc01-deploy/network/ai-cluster-network/` 在本机可达（`~/data/worklib/src/github.com/kitsnail/mc01-deploy/network/ai-cluster-network/01-overview.html`），本次未逐字比对两者。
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

## 官方未述与口径

- **官方未述，页面不补**：附加网卡与 Pod 默认路由的完整组合规则（只有 Multus 的 `default-route` 一句提醒）；Multus 之外的 SR-IOV、device plugin 与 CNI 组合的官方示例；GID 随 netns 走的机制（上游标为推断，本页不陈述）。
- **官方沉默，本页不据此论断**：coordinator 是否解决 Pod 与宿主机连通（重访结论：页面未写）。页面 D4 与验收关未引用它来解释这一点。
- **示例假设**：`R × T` 的 NAD 与地址池数量、「每个 rail 单独请求一块附加网卡」，取自另一仓库的交付材料设计，是示例，不是上游要求。
- **二手**：验收关的四类降级、优先级与 GID 的现象描述，只来自 mc01-deploy 的 sriov-roce 材料与社区实测；官方文档没有逐字规则。材料共列六个坑，页面只取四个，另两个（IOMMU 参数、MTU 被重置）不在本页。
- **重访的边界**：本次共访问 6 个 URL，其中 ipvlan CNI 页不是本页论断，结果留给 `secondary-nic-cni.md` 对照，本页未引用。其余多数论断沿用依据文件的记录，标「未重访」。
- **不在本页范围**：性能数字（见 `pod-network-perf.md`）、InfiniBand（页面明确不覆盖）、配对关系（见 02 页）。
