# SR-IOV 与 RDMA 设备进 Pod：VF 的来路、eswitch、GID，以及共享与独占两种资源语义

- 支撑页面：`note-sriov`、`01-overview`
- 最后核对：2026-11-30（S1 重新抓取全部来源，S2 机械校验 PASS，S3 逐句核对 33 条）
- 上游版本：Linux 内核文档取自 torvalds/linux 主线（取用日 master）；sriov-cni、sriov-network-device-plugin、k8s-rdma-shared-dev-plugin、multus-cni、network-operator 均取仓库 master 分支；Kubernetes 文档取 v1.37（页面导航的版本选择器标出的当前版本）；cni.dev 取 current；Spiderpool 文档站 v1.3

## 问题

一块物理网卡怎么变成 Pod 能独占的多块；RDMA 设备怎么进到 Pod 里；两条常见路径（共享、独占）申请资源时，`limits: 1` 各是什么意思。

## 结论

1. VF 是热插拔语义的 PCI 设备，数量由 `sriov_numvfs` 写入；改数量前必须先归零。SR-IOV CNI 本身不创建 VF。
2. eswitch 有 `legacy` 与 `switchdev` 两种模式，官方差别在转发判据与硬件卸载能力。switchdev 对宿主机 PF 上 RDMA 设备的影响，官方文档未述，不能拿 representor 的说明顶替。
3. 每个 GID 索引在内核的 sysfs 里有官方定义的 netdev 关联文件和 RoCE 版本文件。
4. 共享路径里，`limits` 的 count 只是广告给 K8s 的资源单位数，请求同一资源的容器共享访问；独占路径里，kubelet 逐容器分配真实的 device ID。两种 count 语义不同，是最容易误读的一点。
5. RDMA 进容器要两件事：把 `/dev/infiniband` 下的特殊文件挂进去，且需要 `IPC_LOCK` 能力。

## 论断与出处

表里每条都是 S3 核对过的原文：出处写行号与落盘原文的 sha256 前缀，「核对」列按 ADR-0010 的四值。

| 论断 | 类型 | 出处 | 取用日期 | 核对 | 范围与口径 |
| --- | --- | --- | --- | --- | --- |
| VF 不是 SR-IOV CNI 创建的，创建 VF 不在 CNI 的范围内 | 官方文档 | https://raw.githubusercontent.com/k8snetworkplumbingwg/sriov-cni/master/README.md（L42，sha256 60deb6c39701） | 2026-11-30 | 支 | 仓库 master 分支，页面未显示版本；持：L42 原文逐字 "Creating VFs is outside the scope of the SR-IOV CNI plugin." |
| 用 SR-IOV CNI 时每个 VF 可当独立接口分给容器，配独立 MAC、VLAN、IP | 官方文档 | https://raw.githubusercontent.com/k8snetworkplumbingwg/sriov-cni/master/README.md（L22，sha256 60deb6c39701） | 2026-11-30 | 支 | 仓库 master 分支，页面未显示版本；持：L22 原文逐字包含按 MAC、VLAN、IP 逐个配置 VF。 |
| 配置里 deviceID 必填，为 VF 的 PCI 地址 | 官方文档 | https://raw.githubusercontent.com/k8snetworkplumbingwg/sriov-cni/master/docs/configuration-reference.md（L14，sha256 cfa6e8fd2b02） | 2026-11-30 | 支 | 仓库 master 分支，页面未显示版本；持：L14 原文逐字标 required，且是 VF 的 pci 地址。 |
| vlanQoS 取值 0–7 且需要 vlan 非零；vlanProto 取值 "802.1ad"、"802.1q"（默认） | 官方文档 | https://raw.githubusercontent.com/k8snetworkplumbingwg/sriov-cni/master/docs/configuration-reference.md（L16-L17，sha256 cfa6e8fd2b02） | 2026-11-30 | 支 | 仓库 master 分支，页面未显示版本；持：L16-L17 原文逐字给出 vlanQoS 0-7、需 vlan 非零、vlanProto 两个取值及默认。 |
| device plugin 的 isRdma: true 表示挂载 RDMA 资源，与 vdpaType 不兼容 | 官方文档 | https://raw.githubusercontent.com/k8snetworkplumbingwg/sriov-network-device-plugin/master/README.md（L345，sha256 f50ff4053b4d） | 2026-11-30 | 支 | 仓库 master 分支，页面未显示版本；持：L345 原文逐字 "Mount RDMA resources. Incompatible with vdpaType"。 |
| RDMA 进容器要挂 /dev/infiniband 下的特殊文件 | 官方文档 | https://raw.githubusercontent.com/k8snetworkplumbingwg/sriov-network-device-plugin/master/docs/rdma/README.md（L27，sha256 1449d87fe676） | 2026-11-30 | 支 | 仓库 master 分支，页面未显示版本；持：L27 原文逐字要求挂载 /dev/infiniband 下的特殊文件。 |
| RDMA 进容器需要 IPC_LOCK | 官方文档 | https://raw.githubusercontent.com/k8snetworkplumbingwg/sriov-network-device-plugin/master/docs/rdma/README.md（L24，sha256 1449d87fe676） | 2026-11-30 | 支 | 仓库 master 分支，页面未显示版本；持：L24 原文逐字要求 IPC_LOCK（原文写作 RMA application）。 |
| 共享路径：插件把选中的宿主 RDMA 设备广告成扩展资源，容器请求时让字符设备对它可用 | 官方文档 | https://raw.githubusercontent.com/Mellanox/k8s-rdma-shared-dev-plugin/master/README.md（L53-L54，sha256 1ee2bdd51728） | 2026-11-30 | 支 | 仓库 master 分支，页面未显示版本；持：L53-L54 原文逐字：广告扩展资源，请求时让相关字符设备可用。 |
| 共享路径的 rdmaHcaMax 只是广告给 K8s 的资源数，不创建真网卡 | 官方文档 | https://raw.githubusercontent.com/Mellanox/k8s-rdma-shared-dev-plugin/master/README.md（L113-L114，sha256 1ee2bdd51728） | 2026-11-30 | 支 | 仓库 master 分支，页面未显示版本；持：L113-L114 原文逐字：rdmaHcaMax 只是广告资源数，不创建物理网卡或 macvlan。 |
| 独占路径由 kubelet 逐容器分配 device ID | 官方文档 | https://raw.githubusercontent.com/k8snetworkplumbingwg/multus-cni/master/docs/device-resource-assignment.md（L26-L27，sha256 b75a7ba483e1） | 2026-11-30 | 支 | 仓库 master 分支，页面未显示版本；持：L26-L27 原文逐字：插件广告资源，kubelet 逐容器分配。 |
| 独占路径中 Multus 读出分配结果写进 deviceID | 官方文档 | https://raw.githubusercontent.com/k8snetworkplumbingwg/multus-cni/master/docs/device-resource-assignment.md（L42-L48，sha256 b75a7ba483e1） | 2026-11-30 | 支 | 仓库 master 分支，页面未显示版本；持：L42-L48 原文逐字：Multus 从 pod-resources API 或 checkpoint 读取，写入 deviceID。 |
| Network Operator 的组件含 rdmaSharedDevicePlugin 与 sriovDevicePlugin | 官方文档 | https://raw.githubusercontent.com/Mellanox/network-operator/master/README.md（L94-L97，sha256 ebfa7c462611） | 2026-11-30 | 支 | 仓库 master 分支，页面未显示版本；持：L94-L97 原文逐字列出 rdmaSharedDevicePlugin 与 sriovDevicePlugin。 |
| Network Operator 要求 ConnectX-5 或更新 | 官方文档 | https://raw.githubusercontent.com/Mellanox/network-operator/master/README.md（L213，sha256 ebfa7c462611） | 2026-11-30 | 支 | 仓库 master 分支，页面未显示版本；持：L213 原文逐字 "ConnectX-5 NIC or newer"。 |
| GPUDirect RDMA 让 GPU 与第三方设备经标准 PCIe 特性直接交换数据，Kepler 级 GPU 与 CUDA 5.0 引入 | 官方文档 | https://docs.nvidia.com/cuda/gpudirect-rdma/index.html（L200，sha256 b0b0a99594eb） | 2026-11-30 | 支 | 官方文档站，页面未显示版本；持：L200 原文逐字，含 Kepler 级 GPU 与 CUDA 5.0、标准 PCIe 特性。 |
| VF 数量由 sriov_numvfs 写入 | 官方文档 | https://raw.githubusercontent.com/torvalds/linux/master/Documentation/PCI/pci-iov-howto.rst（L47-L48，sha256 62669b332bd9） | 2026-11-30 | 支 | torvalds/linux 主线，取用日 master；持：L47-L48 原文逐字：写 sriov_numvfs 启停 VF。 |
| 改 sriov_numvfs 前须 numvfs==0，且 numvfs<=totalvfs | 官方文档 | https://raw.githubusercontent.com/torvalds/linux/master/Documentation/PCI/pci-iov-howto.rst（L53-L54，sha256 62669b332bd9） | 2026-11-30 | 支 | torvalds/linux 主线，取用日 master；持：L53-L54 原文逐字列出 numvfs == 0 与 numvfs <= totalvfs 检查。 |
| VF 被当作热插拔 PCI 设备 | 官方文档 | https://raw.githubusercontent.com/torvalds/linux/master/Documentation/PCI/pci-iov-howto.rst（L60，sha256 62669b332bd9） | 2026-11-30 | 支 | torvalds/linux 主线，取用日 master；持：L60 原文逐字 "treated as hot-plugged PCI devices"。 |
| devlink eswitch 有 legacy 与 switchdev 两种模式，legacy 基于 MAC/VLAN 转发、卸载有限，switchdev 允许更多卸载并起 representor netdev | 官方文档 | https://raw.githubusercontent.com/torvalds/linux/master/Documentation/networking/devlink/devlink-eswitch-attr.rst（L11-L19，sha256 a665c80b387c） | 2026-11-30 | 支 | torvalds/linux 主线，取用日 master；持：L11-L19 原文逐字：两模式、legacy 卸载有限、switchdev 更多卸载并起 representor。 |
| 子功能（SF）具备 RDMA 能力时有自己的 QP1、GID 表与 RDMA 资源，不与父 PCI 功能共享 | 官方文档 | https://raw.githubusercontent.com/torvalds/linux/master/Documentation/networking/device_drivers/ethernet/mellanox/mlx5/switchdev.rst（L80-L81，sha256 21cd14a76c0b） | 2026-11-30 | 支 | torvalds/linux 主线，取用日 master；持：L80-L81 原文逐字：SF 的 QP1、GID 表与 RDMA 资源不共享自父功能。 |
| 每个 GID 索引有 gid_attrs/ndevs 官方定义的文件 | 官方文档 | https://raw.githubusercontent.com/torvalds/linux/master/Documentation/ABI/stable/sysfs-class-infiniband（L223，sha256 b3be5005ac82） | 2026-11-30 | 支 | torvalds/linux 主线，取用日 master；持：L223 原文即为该 ndevs 路径的 What 条目，描述指向 GID 索引对应网卡名。 |
| 每个 GID 索引有 gid_attrs/types 官方定义的文件 | 官方文档 | https://raw.githubusercontent.com/torvalds/linux/master/Documentation/ABI/stable/sysfs-class-infiniband（L230，sha256 b3be5005ac82） | 2026-11-30 | 支 | torvalds/linux 主线，取用日 master；持：L230 原文即为该 types 路径的 What 条目，描述指向 GID 索引对应 RoCE 类型。 |
| 路径前缀在 infiniband-sysfs 指向的 ABI 文件里 | 官方文档 | https://raw.githubusercontent.com/torvalds/linux/master/Documentation/infiniband/sysfs.rst（L9-L10，sha256 917028170033） | 2026-11-30 | 支 | torvalds/linux 主线，取用日 master；持：L9-L10 原文逐字：sysfs 接口已移至该 ABI 文件。 |
| `rdma link show` 可看设备与 netdev 对应 | 官方文档 | https://raw.githubusercontent.com/torvalds/linux/master/Documentation/networking/device_drivers/ethernet/mellanox/mlx5/switchdev.rst（L252-L253，sha256 21cd14a76c0b） | 2026-11-30 | 支 | torvalds/linux 主线，取用日 master；持：L252-L253 原文逐字 "rdma link show" 输出含 netdev 名。 |
| `rdma system set netns exclusive` 与 ib_core 的 netns_mode=0 出现在 Spiderpool 的 AI 组网页 | 二手 | https://spidernet-io.github.io/spiderpool/v1.3/usage/install/ai/（L322-L327，sha256 75f5d21a23de） | 2026-11-30 | 支 | 文档站 v1.3；持：L322-L327 原文逐字含 netns_mode=0 与 rdma system set netns exclusive。 |
| VFIO 是 IOMMU/设备无关的框架，把设备直接暴露给用户态 | 官方文档 | https://raw.githubusercontent.com/torvalds/linux/master/Documentation/driver-api/vfio.rst（L13-L15，sha256 e1e644b5d040） | 2026-11-30 | 支 | torvalds/linux 主线，取用日 master；持：L13-L15 原文逐字 "IOMMU/device agnostic framework ... to userspace"。 |
| VFIO 在 IOMMU 保护的环境里安全地暴露给非特权用户态驱动 | 官方文档 | https://raw.githubusercontent.com/torvalds/linux/master/Documentation/driver-api/vfio.rst（L15-L16，sha256 e1e644b5d040） | 2026-11-30 | 支 | torvalds/linux 主线，取用日 master；持：L15-L16 原文逐字：IOMMU 保护环境中非特权用户态驱动。 |
| IOMMU group 是可隔离的一组设备，是 VFIO 的所有权单位 | 官方文档 | https://raw.githubusercontent.com/torvalds/linux/master/Documentation/driver-api/vfio.rst（L73-L75，sha256 e1e644b5d040） | 2026-11-30 | 支 | torvalds/linux 主线，取用日 master；持：L73-L75 原文逐字：group 是可隔离的设备集，是 VFIO 的所有权单位。 |
| 设备插件框架把系统硬件资源通告给 kubelet | 官方文档 | https://kubernetes.io/docs/concepts/extend-kubernetes/compute-storage-net/device-plugins/（L946-L947，sha256 2cc7b9456704） | 2026-11-30 | 支 | 官方文档站，页面未显示版本；持：L946-L947 原文逐字：框架用于把系统硬件资源广告给 kubelet。 |
| 扩展资源只能按整数申请、不可超售，且设备不能在容器间共享 | 官方文档 | https://kubernetes.io/docs/concepts/extend-kubernetes/compute-storage-net/device-plugins/（L976-L977，sha256 2cc7b9456704） | 2026-11-30 | 支 | 官方文档站，页面未显示版本；持：L976-L977 原文逐字：只支持整数、不可超售、设备不能共享。 |
| macvlan 插件像连到宿主接口的交换机 | 官方文档 | https://cni.dev/plugins/current/main/macvlan/（L67，sha256 afb6723629ff） | 2026-11-30 | 支 | 文档站，页面未显示版本；持：L67 原文逐字。 |
| host-device 插件把已有设备移入容器 | 官方文档 | https://cni.dev/plugins/current/main/host-device/（L65，sha256 b165cf29cc68） | 2026-11-30 | 支 | 文档站，页面未显示版本；持：L65 原文逐字。 |
| 每个 VF 有自己的 Routing ID（Bus、Device、Function 号） | 官方文档 | https://raw.githubusercontent.com/torvalds/linux/master/Documentation/PCI/pci-iov-howto.rst（L29-L30，sha256 62669b332bd9） | 2026-11-30 | 支 | torvalds/linux 主线，取用日 master；持：L29-L30 原文逐字：每个 VF 有独立 Bus、Device、Function Number（Routing ID）。 |
| VF 的分配可由 PF 经能力寄存器动态控制 | 官方文档 | https://raw.githubusercontent.com/torvalds/linux/master/Documentation/PCI/pci-iov-howto.rst（L26-L27，sha256 62669b332bd9） | 2026-11-30 | 支 | torvalds/linux 主线，取用日 master；原文未直接写着 MAC 与 VLAN；持：L26-L27 原文逐字：分配可由 PF 经能力内寄存器动态控制。 |
| 该 device plugin 需与 host-device CNI 配合，才能把 PF 交给容器 | 官方文档 | https://raw.githubusercontent.com/k8snetworkplumbingwg/sriov-network-device-plugin/master/README.md（L74，sha256 f50ff4053b4d） | 2026-11-30 | 支 | 仓库 master 分支；持（主会话复核）：原文 "Host device CNI (for PCI PFs)"。 |

## 官方未述与口径

- **官方未述**：switchdev 对宿主机 PF 上 RDMA 设备的影响；SR-IOV VF 与宿主的连通性、组播行为（sriov-cni README 与 configuration-reference 均未述）；RDMA 走 hostPath 或特权容器挂设备的独立官方章节（最接近的是 `docs/rdma/README.md` 里要求把 `/dev/infiniband` 下的特殊文件挂进容器的说明）。
- **未取到**：NVIDIA 侧 GPU 与驱动最低要求（Network Operator 文档站抓取当日 DNS 解析失败、各 docs 网址 404）；GPUDirect 的收益数字；Dong 等人 2008 年《SR-IOV Networking in Xen》全文（作者站已过期），页面里「VF 编号用于 IOMMU 查表、经 PF 设置每个 VF 的 MAC 与 VLAN」只保留 PF 经寄存器控制这一层（见第 33 行），MAC/VLAN 一句原文未直接写着。
- **QoS**：共享路径的 README 里未找到 QoS 字段；VF 侧有 `vlanQoS`（0–7）。
- **版本**：内核文档取自主线分支，不绑定内核版本；README 均为 master 分支，非发布版。
- **归属**：VFIO 文档讲的是虚拟机与用户态驱动的场景，设备直接访问更低的延迟与更高的带宽出自该文档；页面不把它当 SR-IOV 的结论。
- 「共享」与「独占」的资源名写法：共享为 `rdma/<name>`（如 `rdma/hca_shared_devices_a`），独占为 `<prefix>/<name>`（如 `intel.com/intel_sriov_netdevice`），见上两份 README 的示例。
- **复用**：switch MTU ≥ PF MTU ≥ VF MTU 的规则见 `spiderpool.md`；吞吐、时延等数字见 `pod-network-perf.md`；overlay 与 SR-IOV 的关系见 `overlay-underlay.md`；Device Plugins 与整数不可超售、不能在容器间共享见 `device-plugin.md`。
