# 把 Pod 接进二层网络的附加网卡 CNI：macvlan、ipvlan、host-device、bridge、OVS、Multus

- 支撑页面：`note-sriov`、`01-overview`
- 最后核对：2026-11-28（内核文档与 ipvlan 缺省模式的复核日）。其余取自 2026-11-27 的抓取，2026-11-29 迁移，**迁移时未重新访问官方来源**

## 问题

Pod 的第二块网卡怎么插进去，插进去之后和宿主、和交换机是什么关系。
macvlan、ipvlan、host-device、bridge、OVS 各自把网卡接到哪一层，官方文档对每种做法写了什么、没写什么。
SR-IOV 与 RDMA 设备进 Pod 的部分见 `sriov-rdma.md`。

## 结论

1. 官方对「Pod 与宿主机是否互通」的表述强度不同：ipvlan **明确写不通**，macvlan **只写「宿主路由要单独配」**，不能把 ipvlan 的结论平移到 macvlan。
2. ipvlan 的缺省模式要分层说：**CNI 插件层缺省 l2，内核驱动层缺省 l3**，各有一条官方原文，方向相反。
3. 内核文档给出 macvlan 与 ipvlan 的选型判据：单口单 MAC 的交换机策略、MAC 容量与混杂模式、不可信 netns。
4. 附加网卡的接口名由 Multus 按 delegate 列表位置生成（`net1`、`net2`…），不是由注解里的书写顺序决定。
5. bridge、host-device、OVS 的 CNI 侧只管「接进去」，宿主侧的网桥、物理口与 OVS 本身需要另行配置。

## 论断与出处

类型均为官方文档。除标注外，取用日期为 2026-11-27。

| 论断 | 出处 | 范围与口径 |
| --- | --- | --- |
| macvlan 像「已接到宿主口的交换机」：宿主口被 enslave，虚拟接口共享物理设备、各有独立 MAC，便于接已有 DHCP | `https://cni.dev/plugins/current/main/macvlan/` | 逐字：「macvlan functions like a switch that is already connected to the host interface.」 |
| 一个 master 口不能同时被 macvlan 与 ipvlan enslave；`isDefaultGateway`、`forceAddress`、`ipMasq` 不是 macvlan 的选项，属于 bridge 插件 | 同上 | |
| macvlan 字段：`master`（缺省为默认路由口）、`mode`（bridge/private/vepa/passthru，缺省 bridge）、`mtu`（合法范围 `[0, master's MTU]`）、`ipam`、`linkInContainer`；无 VLAN 字段；多数无线网卡不支持被 macvlan enslave | 同上（2026-11-28 复核） | |
| macvlan 对宿主连通的唯一提示：`use bridge when you need those behaviors, or configure host routing separately for macvlan` | 同上 | 没有正面写 Pod 与宿主不通，所以只能写成「官方只说宿主路由要单独配」 |
| ipvlan 各接口共享宿主 MAC，内核按每个包的 IP 决定交给哪个虚拟接口；因共享 MAC，DHCP 只能配合 ClientID，而 DHCP 插件目前不支持 | `https://cni.dev/plugins/current/main/ipvlan/` | |
| ipvlan 不允许虚拟接口与 master 接口通信，容器因此无法经 ipvlan 接口访问宿主；官方建议让容器再加入一个能通宿主的网络（如 `ptp`） | 同上 | 逐字：「`ipvlan` does not allow virtual interfaces to communicate with the master interface.」 |
| ipvlan 的 CNI 插件层 `mode` 取值 l2/l3/l3s，**缺省 l2**；插件源码把空串按 l2 处理 | cni.dev ipvlan 页；`containernetworking/plugins` 的 `plugins/main/ipvlan/ipvlan.go`（L94–L96） | 逐字：`mode (string, optional): one of "l2", "l3", "l3s". Defaults to "l2".` 2026-11-28 复核 |
| ipvlan 的内核驱动层，手工 `ip link add … type ipvlan` 不指定 mode 时**缺省 l3** | 内核 `Documentation/networking/ipvlan.rst` | 逐字：`MODE: l3 (default) \| l3s \| l2`。取自 `torvalds/linux` 主线分支，2026-11-28 抓取，**不绑定任何已发布内核版本** |
| L2：TX 在 slave 的 stack 实例上做完再交给 master 发出，slave 可收发组播/广播。L3：TX 只做到 L3 就交给 master 的 stack 实例，由 master 侧（通常是默认 netns）做 L2 处理与路由，slave 收不到也发不了组播/广播 | 同上 §3、§4 | 逐字：「in L3 mode the slaves won't receive any multicast / broadcast traffic」 |
| L3S 与 L3 的区别：iptables（连接跟踪）可用，因此是 L3 对称，性能略低 | 同上 | 「L3S 同样不收发组播/广播」是从「very similar to the L3 mode」**推断**出来的，不是原文 |
| ipvlan 的 flags：`bridge`（默认，slave 之间可互通）、`private`（禁止 slave 之间互通）、`vepa`（把交换功能卸载给外部实体，802.1Qbg）。VEPA 的限制：因用 master 的 MAC，发给相邻邻居的包源、目的 MAC 相同，会让交换机/路由器发 redirect 消息 | 同上 §4、§5 | 即 mode 之外还有第二根轴 |
| 内核文档给出何时选 ipvlan：(a) 外部交换机/路由器策略每口只允许一个 MAC；(b) 主设备上虚拟设备数超过 MAC 容量、使网卡进入混杂模式并担心性能下降；(c) slave 设备要放进不可信的 netns，其 L2 可能被改动或滥用 | 同上 §6 | 逐字摘自「if one of the following situations defines your use case then you can choose to use ipvlan」 |
| host-device 把指定设备从宿主 netns 搬进容器的 netns，DEL 时搬回；设备可用 `device`/`hwaddr`/`kernelpath`/`pciBusID`/`useInterfaceNetwork` 五种属性之一指定 | `https://cni.dev/plugins/current/main/host-device/` | `CNI_IFNAME` 被忽略。`useInterfaceNetwork` 捕获宿主口的 IP 与路由再搬进容器，IPv6 SLAAC 与 RA 路由不复制，DPDK 设备不支持 |
| bridge：容器接 veth 对的一端，另一端接宿主 netns 里的网桥；也可纯 L2 工作，但与宿主网卡的桥接需要外部完成 | `https://cni.dev/plugins/current/main/bridge/` | `vlan` 单独使用等价物理交换机的 access 口；uplink 需 `bridge vlan add vid VLAN_ID dev DEV`；`groupFwdMask` 开链路本地组播 MAC 转发 |
| ovs-cni 在节点已有的 OVS 网桥上定义 Kubernetes 网络；**不配置网桥**，网桥由用户建并接到 L2、L3 或 overlay；节点须已装并运行 Open vSwitch | `https://github.com/k8snetworkplumbingwg/ovs-cni/blob/main/README.md` | `vlan` 为接入口，不给则为 trunk；`deviceID` 用于 VF 硬件卸载模式，通常由 Multus 设置 |
| Multus 是 meta-plugin，可调用多个其他 CNI 插件；快速安装要求先装一个 CNI 作为 default network，Multus 建的每个附加网络都是对它的补充 | `https://github.com/k8snetworkplumbingwg/multus-cni/blob/master/README.md` | 逐字：「Multus acting as a "meta-plugin", a CNI plugin that can call multiple other CNI plugins.」 |
| Multus 4.0 起有 thick plugin（multus-daemon 加 multus-shim），代价是比 thin plugin 更耗资源；daemon 支持 `chrootDir` | 同上；Multus thick-plugin 文档（抓取笔记代号 C13，具体路径未记录） | thin 与 thick 的官方差别只到这一层 |
| Multus 不分配设备：device plugin 通告资源，kubelet 逐容器分配，Multus 从 kubelet 的 pod-resources API 读出，把下一个未用的 ID 写进 delegate 配置的 `deviceID` | `docs/device-resource-assignment.md`（multus-cni 仓库） | |
| 附加接口名由 `getIfname` 生成：master plugin 用 CNI 给的名字，其余按 delegate 列表位置生成 `net%d`；注解里可用 `@<ifname>` 或 `"interface": "<ifname>"` 显式改名 | `pkg/multus/multus.go`（源码）；`docs/how-to-use.md` | 顺序的依据是 delegate 列表顺序加 `net%d` 规则，不是注解里的书写顺序 |
| 注解名 `k8s.v1.cni.cncf.io/networks`、`k8s.v1.cni.cncf.io/network-status`；`network-status` 的字段 `name`/`interface`/`ips`/`mac`/`mtu`/`default`/`dns`/`device-info`/`gateway` 来自类型定义 | `network-attachment-definition-client` 的 `types.go`（源码） | |
| 用 `default-route` 键可让某个附加网络承担默认路由；官方提醒这可能影响经集群默认网络转发流量 | `docs/how-to-use.md` | |
| 有 delegates 时，第一个 delegate 的网络用于 Pod IP；否则用 clusterNetwork | 同上 | 逐字：「In case of "delegates", the first delegates network will be used for "Pod IP".」 |

## 官方未述与口径

- **未述**（找过、页面确实没写）：ipvlan 在 CNI 页上只列出 `mode` 取值，转发语义靠内核文档补；macvlan 与宿主是否互通、组播/广播行为；bridge 把物理口 enslave 进网桥的 CNI 侧配置；OVS 的组播/广播与最低版本；各组件的最低版本（只拿到 sriov-cni 的 K8s 1.16+ 与 Multus 4.0 起的 thick plugin）；Multus thin/thick 的完整功能差异；`network-status` 中 `device-info` 的结构。
- **本轮未研究**（不等于官方未述，不能当「官方没有」用）：host-device 与 bridge+PF 在重调度、重启时的行为差异；kube-ovn 与 OVN-Kubernetes 作为 OVS 数据面的另一条路线；macvlan 与宿主互通的内核或发行版文档（macvlan 没有独立的上游内核文档）。
- **两层缺省不是矛盾**：ipvlan 缺省模式在 CNI 插件层（l2）与内核驱动层（l3）相反。早先汇总曾写「默认是 l3，不是 l2」，只对内核层成立，2026-11-28 复核后更正。引用「默认值」时先问是哪一层。
- **内核文档不绑版本**：内核文档取自主线分支，未逐版本核对。ipvlan 的 l2/l3/l3s 属长期存在的语义，但这是判断，不是核对结果。
- 抓取方式为 `curl` 直取原文；各页 HTTP 状态码未逐页记录（内核文档与 cni.dev 的复核页记录为 200）。
