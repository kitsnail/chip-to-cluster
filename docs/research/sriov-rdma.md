# SR-IOV 与 RDMA 设备进 Pod：VF 的来路、eswitch、GID，以及共享与独占两种资源语义

- 支撑页面：`note-sriov`、`01-overview`
- 最后核对：2026-11-28（内核文档抓取日）。其余取自 2026-11-27 的抓取，2026-11-29 迁移，**迁移时未重新访问官方来源**

## 问题

一块物理网卡怎么变成 Pod 能独占的多块；RDMA 设备怎么进到 Pod 里；两条常见路径（共享、独占）申请资源时，`limits: 1` 各是什么意思。

## 结论

1. VF 是热插拔语义的 PCI 设备，数量由 `sriov_numvfs` 写入；**改数量前必须先归零**。SR-IOV CNI 本身不创建 VF。
2. eswitch 有 `legacy` 与 `switchdev` 两种模式，官方差别在转发判据与硬件卸载能力。**switchdev 对宿主机 PF 上 RDMA 设备的影响，官方文档未述**，不能拿 representor 的说明顶替。
3. 每个 GID 索引在内核的 sysfs 里有官方定义的 netdev 关联文件和 RoCE 版本文件。
4. 共享路径里，`limits` 的 count 只是广告给 K8s 的资源单位数，请求同一资源的容器共享访问；独占路径里，kubelet 逐容器分配真实的 device ID。**两种 count 语义不同**，是最容易误读的一点。
5. RDMA 进容器要两件事：把 `/dev/infiniband` 下的特殊文件挂进去，且需要 `IPC_LOCK` 能力。

## 论断与出处

类型均为官方文档。除标注外，取用日期为 2026-11-27。

| 论断 | 出处 | 范围与口径 |
| --- | --- | --- |
| PF 由宿主使用，通常对应一个网口；VF 的配置经 PF 下发；用 SR-IOV CNI 时每个 VF 可当作独立网络接口分给容器，并配独立的 MAC、VLAN、IP | `https://github.com/k8snetworkplumbingwg/sriov-cni/blob/master/README.md` | 逐字：「Creating VFs is outside the scope of the SR-IOV CNI plugin.」声明的集群要求为 Kubernetes 1.16+ |
| `deviceID` 必填，为 VF 的 PCI 地址；`vlanQoS` 取值 0–7 且需 `vlan` 非零；`vlanProto` 可选 "802.1ad"、"802.1q"（默认） | 同仓库 `docs/configuration-reference.md` | |
| device plugin 的 `isRdma: true` 表示挂载 RDMA 资源，与 `vdpaType` 不兼容 | `https://github.com/k8snetworkplumbingwg/sriov-network-device-plugin/blob/master/README.md` | 逐字：「SR-IOV CNI plugin doesn't support running in a virtualized environment since it always requires accessing to PF device」 |
| RDMA 需挂载 `/dev/infiniband` 下的特殊文件，且需 `IPC_LOCK` | 同仓库 `docs/rdma/README.md` | 逐字：「IPC_LOCK capability privilege is required for RMA application to function properly in Kubernetes Pod.」 |
| 共享路径：k8s-rdma-shared-dev-plugin 把选中的宿主 RDMA 设备以扩展资源广告出去，容器请求该资源时，插件让相关 RDMA 字符设备对它可用 | `https://github.com/Mellanox/k8s-rdma-shared-dev-plugin/blob/master/README.md` | 逐字：「The macvlan interface itself is not an RDMA device or an RDMA extended resource. The RDMA capability comes from the underlying RDMA-capable NIC and its driver.」 |
| 共享路径的 `rdmaHcaMax` 只是广告给 K8s 的资源单位数 | 同上 | 逐字：「it does not create 1000 physical NICs or macvlan interfaces」。请求同一资源的容器共享访问，不创建 VF、不独占网卡 |
| 独占路径：kubelet 逐容器分配 device ID，Multus 读出后写进 delegate 配置的 `deviceID` | `docs/device-resource-assignment.md`（multus-cni 仓库） | |
| NVIDIA Network Operator 的组件含 `rdmaSharedDevicePlugin` 与 `sriovDevicePlugin`；要求 RDMA 硬件为 ConnectX-5 或更新 | `https://github.com/Mellanox/network-operator/blob/master/README.md` | GPU 与驱动的最低要求未在抓取到的页面里 |
| GPUDirect RDMA 是 Kepler 级 GPU 与 CUDA 5.0 引入的技术，让 GPU 与第三方对端设备经标准 PCIe 特性直接交换数据 | `https://docs.nvidia.com/cuda/gpudirect-rdma/index.html` | |
| 数量由 `sriov_numvfs` 写入，且校验 `numvfs == 0` 才能启用、`numvfs <= totalvfs`；VF 被内核当作热插拔 PCI 设备 | 内核 `Documentation/PCI/pci-iov-howto.rst` | 取自 `torvalds/linux` 主线分支，2026-11-28 抓取，**不绑定内核版本**。`totalvfs` 是通用校验，不是按卡型号的容量表 |
| devlink eswitch 有 `legacy` 与 `switchdev` 两种模式：legacy 基于传统 MAC/VLAN 转发规则，卸载能力有限；switchdev 允许更多规则卸载到硬件交换 ASIC，并启用代表 VF/SF 慢路径的 representor netdev | 内核 `Documentation/networking/devlink/devlink-eswitch-attr.rst` §1 | 另有 `switchdev_inactive`（switchdev 模式但启动时不放行流量，直到显式激活）。命令：`devlink dev eswitch set pci/0000:08:00.0 mode switchdev` |
| 子功能（SF）具备 RDMA 能力时，有自己的 QP1、GID 表与 RDMA 资源，不与父 PCI 功能共享或抢占 | 内核 `mlx5/switchdev.rst`（NVIDIA 署名，© 2023） | 逐字：「When a subfunction is RDMA capable, it has its own QP1, GID table, and RDMA resources neither shared nor stolen from the parent PCI function.」 |
| 每个 GID 索引有两个官方定义的文件：`gid_attrs/ndevs/<gid-index>`（关联的 netdev 名）、`gid_attrs/types/<gid-index>`（"IB/RoCE v1" 或 "RoCE v2"） | 内核 `Documentation/ABI/stable/sysfs-class-infiniband`（经 `Documentation/infiniband/sysfs.rst` 转指） | 路径前缀 `/sys/class/infiniband/<hca>/ports/<port-number>/` |
| `rdma link show mlx5_0/1` 可看 rdma 设备与 netdev 的对应，输出形如 `link mlx5_0/1 state ACTIVE physical_state LINK_UP netdev p0sf88` | 内核 `mlx5/switchdev.rst` | |
| `rdma system set netns exclusive` 与 `/etc/modprobe.d/ib_core.conf` 的 `options ib_core netns_mode=0` 出现在 AI 组网总览中 | `https://spidernet-io.github.io/spiderpool/v1.3/usage/install/ai/` | **二手**：这是 Spiderpool 的转述，GID 表在 netns 之间如何迁移或复制，没有上游官方表述 |

## 官方未述与口径

- **官方未述**：switchdev 对宿主机 PF 上 RDMA 设备的影响（需 NVIDIA 网卡手册，未取到）；SR-IOV VF 与宿主的连通性、组播行为（sriov-cni README 与 configuration-reference 均未述）；RDMA 走 hostPath 或特权容器挂设备的独立官方章节（最接近的是 `docs/rdma/README.md` 里要求把 `/dev/infiniband` 下的特殊文件挂进容器的说明）；三条 RDMA 路径的选型对比表。
- **未取到**：NVIDIA 侧 GPU 与驱动最低要求；GPUDirect 的收益数字；200 G 与 H100 上的公开 VF-GDR 数据。`docs.nvidia.com/networking/display/kubernetes/*` 与 `docs.nvidia.com/doca/sdk/gpudirect-rdma/` 抓取时返回 404，`network-operator.nvidia.com` 抓取时 DNS 解析失败。
- **QoS**：共享路径的 README 里未找到 QoS 字段；VF 侧有 `vlanQoS`（0–7）。
- **版本**：内核文档取自主线分支，未逐版本核对；`sriov_numvfs`、legacy/switchdev 属长期存在的语义，但这是判断，不是核对结果。
- **与其他文件的关系**：switch MTU ≥ PF MTU ≥ VF MTU 的规则见 `spiderpool.md`；吞吐、时延等数字见 `pod-network-perf.md`；overlay 与 SR-IOV 的关系见 `overlay-underlay.md`。
- 「共享」与「独占」的资源名写法：共享为 `rdma/<name>`（如 `rdma/hca_shared_devices_a`），独占为 `<prefix>/<name>`（如 `intel.com/intel_sriov_netdevice`），见上两份 README 的示例。
