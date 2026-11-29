# 附加网卡怎么接进 Pod：Multus、接口名，以及各 CNI 插件接在宿主网络栈的哪一层

- 支撑页面：`note-secondary-nic-cni`
- 取用日期：2026-11-29
- 上游版本：cni.dev 插件页（current，页面未显示具体版本号）；Multus master 分支（README 与 how-to-use，页面未显示版本号）；CNI 规范 main 分支；Linux 内核文档页标题显示 7.4.0-rc4；ovs-cni main 分支
- 中心问题：Pod 要第二块网卡，Kubernetes 默认只给一块，这第二块怎么插进去、叫什么名字、接到宿主网络栈的哪一层？
- 逻辑线：缺口链接选型对比。枢纽是「这块网卡接在宿主网络栈的哪一层」：缺口（默认只有一块）→ Multus 补多块并命名 → 各插件接在哪一层 → 与宿主互通到什么程度 → 怎么挑（内核文档的 ipvlan 判据）。
- 来源：2026-11-29 按 ADR-0010 与 ADR-0014 取证，全部是本日重新抓取的官方原文（9 份，原文落盘在本地 scratch，不入库）。旧研究总结 `secondary-nic-cni.md`（2026-11-27 抓取，迁移时未重访）继续支撑 `note-sriov` 与 `01-overview`，本文件不取代它；新页面只用本文件。

## 问题

Pod 的第二块网卡怎么插进去，叫什么名字，接在宿主网络栈的哪一层，与宿主、与交换机是什么关系。

问题清单（S3 覆盖检查：每一问至少有一条「支持」的论断）：

1. Multus 如何挂接，接口名（如 net1、net2）怎么来？——表中 Multus 元插件、注解、`@ifname`、JSON `interface`、CNI_IFNAME 各行
2. macvlan、ipvlan、host-device、bridge、OVS 各接到哪一层？——各插件页对作用的描述
3. 哪些做法与宿主互通，官方写到什么程度？——ipvlan、macvlan、bridge、host-device 各自的原文
4. ipvlan 缺省模式在 CNI 层与内核层各是什么？——两个不同的缺省
5. 内核文档给的选型判据是什么？——ipvlan 页的三种情形

覆盖结果：五问都有「支持」的论断。局限：Multus 附加接口的编号规则（net0 还是 net1 起，怎么递增）官方没写，两处示例互相不一致，页面只能说「示例里如此」；macvlan 页没有回答「Pod 能否访问宿主」。

## 结论

1. Multus 是元插件，作为 CNI 插件可以调用多个其他 CNI 插件。Multus 文档的示例用注解 `k8s.v1.cni.cncf.io/networks` 列出附加网络；可在网络名后加 `@<ifname>`，或在 JSON 形式里写 `"interface"` 来指定接口名。接口名的缺省编号官方没写规则：README 图示是 eth0、net0、net1，how-to 示例输出是 net2，只能说「示例里如此」。CNI 规范层面：`CNI_IFNAME` 是要在容器内创建的接口名，插件无法使用时必须报错；同一容器 ID 加入同一网络多次，只有每次接口名不同才行。host-device 是例外，它页面称会忽略 CNI_IFNAME。（依据：Multus 元插件、注解、`@<ifname>`、JSON `interface`、示例输出、README 图示、CNI 规范两行、host-device 忽略 CNI_IFNAME 各行）
2. 各插件接在宿主网络栈的不同层：macvlan 像一台接到宿主网卡上的交换机，把宿主网卡 enslave，在其上派生多个各有独立 MAC 的虚拟接口；ipvlan 的虚拟接口共用宿主网卡的 MAC，master 缺省为默认路由所在的接口；host-device 把宿主上已有的设备从宿主网络命名空间移入容器的网络命名空间；bridge 把容器经 veth pair 接到宿主网络命名空间里的网桥上；ovs-cni 不配置网桥，由用户建网桥并接入 L2、L3 或 overlay 网络。（依据：各插件页对作用的描述各行）
3. 与宿主互通，官方只在个别插件上明说：ipvlan 页称容器经 ipvlan 接口无法访问宿主，并建议让容器再加入一个能通宿主的网络（例如 ptp）；macvlan 页只说网关类选项不属于 macvlan，要这些行为用 bridge，或为 macvlan 另行配置宿主路由，没有回答能不能访问宿主；bridge 只用 L2 模式时，除同宿主容器之间的通信外还需要其他通信，就要把网桥接到宿主网卡，开启 portIsolation 后容器只能与宿主或经网关通信；host-device 的 useInterfaceNetwork 默认 false，设为 true 才把宿主网卡的 IP 地址与路由带进容器。（依据：ipvlan、macvlan、bridge、host-device 各页关于宿主互通与 useInterfaceNetwork 的行）
4. ipvlan 有两个缺省，不能混：CNI ipvlan 插件的 mode 缺省是 l2；内核文档的 ipvlan MODE 取值 l3（标为 default）、l3s、l2，内核层默认是 l3。（依据：「ipvlan 的 mode 可取 l2、l3、l3s」「ipvlan 的 MODE 取值为 l3」两行）
5. 内核文档给出三种「可以选 ipvlan」的情形：连着外部交换机或路由器的 Linux 主机上配了每端口只允许一个 MAC 的策略；master 上创建的虚拟设备数超过 MAC 容量，网卡进入混杂模式使性能下降成为顾虑；子设备可能被放进不受信任的网络命名空间，其上的 L2 可能被改动或误用。概念上 ipvlan 与 macvlan 很相似，主要区别是 ipvlan 在子设备间用 L3 做复用与解复用。（依据：内核文档判据与概念区别各行）

## 论断与出处

核对列取值见 ADR-0010：支持、部分、不确定、待核。

| 论断 | 类型 | 出处 | 取用日期 | 核对 | 范围与口径 |
| --- | --- | --- | --- | --- | --- |
| Multus 是「元插件」，作为 CNI 插件可以调用多个其他 CNI 插件 | 官方文档 | https://raw.githubusercontent.com/k8snetworkplumbingwg/multus-cni/master/README.md（L15，sha256 022524724994） | 2026-11-29 | 支持 | 逐字：「This is accomplished by Multus acting as a "meta-plugin", a CNI plugin that can call multiple other CNI plugins.」；版本：页面未显示 |
| Multus 文档的示例注解里，两个附加网络写成 macvlan-conf-1, macvlan-conf-2（逗号加空格分隔），注解键是 k8s.v1.cni.cncf.io/networks | 官方文档 | https://raw.githubusercontent.com/k8snetworkplumbingwg/multus-cni/master/docs/how-to-use.md（L286，sha256 5fbc5b0c30c2） | 2026-11-29 | 支持 | 逐字：「k8s.v1.cni.cncf.io/networks: macvlan-conf-1, macvlan-conf-2」；版本：页面未显示；条件：只能写成「官方示例里两个网络写成 `macvlan-conf-1, macvlan-conf-2`（逗号加空格分隔）」，不要写成语法规则；论断已按核对者的条件改写，改写后与原文一致 |
| 文档说明可在网络名后加 `@<ifname>` 指定该附加接口的名字 | 官方文档 | https://raw.githubusercontent.com/k8snetworkplumbingwg/multus-cni/master/docs/how-to-use.md（L344，sha256 5fbc5b0c30c2） | 2026-11-29 | 支持 | 逐字：「You can also specify interface name as adding `@<ifname>`.」；版本：页面未显示；条件：保持「可以」，不写必须；示例为 `macvlan-conf-1@macvlan1` |
| JSON 形式的注解里可用 `"interface": "<ifname>"` 指定接口名 | 官方文档 | https://raw.githubusercontent.com/k8snetworkplumbingwg/multus-cni/master/docs/how-to-use.md（L414，sha256 5fbc5b0c30c2） | 2026-11-29 | 支持 | 逐字：「You can also specify interface name as adding `"interface": "<ifname>"`.」；版本：页面未显示；条件：保持「可以」，不写必须 |
| 示例输出表中，接口名 net2 对应 macvlan-conf-2 | 官方文档 | https://raw.githubusercontent.com/k8snetworkplumbingwg/multus-cni/master/docs/how-to-use.md（L480，sha256 5fbc5b0c30c2） | 2026-11-29 | 支持 | 逐字：「\| net2 \| macvlan interface (macvlan-conf-2) \|」；版本：页面未显示；条件：只能说「示例输出里 net2 对应 macvlan-conf-2」；不得推出命名规则（同例 macvlan1 是 @ifname 指定的，net2 是未指定时的结果，原文未解释编号规则） |
| 图示中的多网卡 Pod 有三块接口：eth0、net0、net1 | 官方文档 | https://raw.githubusercontent.com/k8snetworkplumbingwg/multus-cni/master/README.md（L23，sha256 022524724994） | 2026-11-29 | 支持 | 逐字：「The diagram shows the pod with three interfaces: `eth0`, `net0` and `net1`.」；版本：页面未显示；条件：只能说「README 图示里 eth0、net0、net1」；不得写成命名规则（how-to 示例为 net1、net2，两处编号起点不一致） |
| CNI 规范：参数 `CNI_IFNAME` 是要在容器内创建的接口名；插件无法使用该名字时必须返回错误 | 官方文档 | https://raw.githubusercontent.com/containernetworking/cni/main/SPEC.md（L232，sha256 d2c38529ed53） | 2026-11-29 | 支持 | 逐字：「`CNI_IFNAME`: Name of the interface to create inside the container; if the plugin is unable to use this interface name it must return an error.」；版本：规范版本 1.1.0（页内 Version 节）；条件：无（原文为小写 must，非 RFC 2119 大写 MUST，页面「必须」可用但勿标成 MUST） |
| CNI 规范推出：同一容器 ID 可以多次加入同一网络，只有每次的接口名不同才行（原文是 implies，前提是同一（容器 ID、接口名）不应在没有中间 DEL 时重复 ADD） | 官方文档 | https://raw.githubusercontent.com/containernetworking/cni/main/SPEC.md（L253，sha256 d2c38529ed53） | 2026-11-29 | 支持 | 逐字：「This implies that a given container ID may be added to a specific network more than once only if each addition is done with a different interface name.」；版本：规范版本 1.1.0（页内 Version 节）；条件：只能写成「规范要求运行时不应（should not）对同一（容器ID，接口名）在无中间 DEL 时重复 ADD；由此推出：同一容器加入同一网络多次，只有每次接口名不同才行」；原文是 should not 加 implies，不是「必须」，且有「无中间 DEL」的限定；论断已按核对者的条件改写，改写后与原文一致 |
| 内核文档的 ipvlan 选型判据是「可以选 ipvlan」的三种情形，先给出条件句 | 官方文档 | https://www.kernel.org/doc/html/latest/networking/ipvlan.html（L130-131，sha256 1aba036bfa3c） | 2026-11-29 | 支持 | 逐字：「if one of the following situations defines your use case then you can choose to use ipvlan:」；版本：内核文档页，页内标题显示 7.4.0-rc4；条件：写「可以选 ipvlan」，不写「应选 / 必须选」；三条是「任一条成立」 |
| 内核文档称，连着外部交换机或路由器的 Linux 主机上配置了每端口只允许一个 MAC 的策略时，可以选 ipvlan | 官方文档 | https://www.kernel.org/doc/html/latest/networking/ipvlan.html（L132-133，sha256 1aba036bfa3c） | 2026-11-29 | 支持 | 逐字：「The Linux host that is connected to the external switch / router has policy configured that allows only one mac per port.」；版本：内核文档页，页内标题显示 7.4.0-rc4；条件：原文字面主语是 Linux 主机：「连着外部交换机/路由器的 Linux 主机上配置了每端口只允许一个 MAC 的策略」；策略落在交换机侧是合理理解，但不是原文明说，页面须照字面写或标为理解；论断已按核对者的条件改写，改写后与原文一致 |
| 判据之二：master 上创建的虚拟设备数超过 MAC 容量，会使网卡进入混杂模式，性能下降是个顾虑 | 官方文档 | https://www.kernel.org/doc/html/latest/networking/ipvlan.html（L134-135，sha256 1aba036bfa3c） | 2026-11-29 | 支持 | 逐字：「No of virtual devices created on a master exceed the mac capacity and puts the NIC in promiscuous mode and degraded performance is a concern.」；版本：内核文档页，页内标题显示 7.4.0-rc4；条件：「MAC 容量」原文无数值，页面不要补数；写成「是个顾虑」 |
| 判据之三：子设备可能被放进不受信任的网络命名空间，其上的 L2 可能被改动或误用 | 官方文档 | https://www.kernel.org/doc/html/latest/networking/ipvlan.html（L136-137，sha256 1aba036bfa3c） | 2026-11-29 | 支持 | 逐字：「If the slave device is to be put into the hostile / untrusted network namespace where L2 on the slave could be changed / misused.」；版本：内核文档页，页内标题显示 7.4.0-rc4；条件：写「可能」，保留 hostile/untrusted 与 could be changed/misused 的情态 |
| 概念上 ipvlan 与 macvlan 很相似，主要区别是 ipvlan 在子设备间用 L3 做复用/解复用 | 官方文档 | https://www.kernel.org/doc/html/latest/networking/ipvlan.html（L61-62，sha256 1aba036bfa3c） | 2026-11-29 | 支持 | 逐字：「This is conceptually very similar to the macvlan driver with one major exception of using L3 for mux-ing /demux-ing among slaves.」；版本：内核文档页，页内标题显示 7.4.0-rc4；条件：主语是内核 ipvlan 文档；「主要区别」对应原文 "one major exception"，不要改成「唯一区别」 |
| ipvlan 的 MODE 取值为 l3（标为 default）、l3s、l2，即内核层默认模式是 L3 | 官方文档 | https://www.kernel.org/doc/html/latest/networking/ipvlan.html（L75，sha256 1aba036bfa3c） | 2026-11-29 | 支持 | 逐字：「MODE: l3 (default) \| l3s \| l2」；版本：内核文档页，页内标题显示 7.4.0-rc4；条件：限定为内核 / ip link 层；CNI ipvlan 插件缺省是 l2（另一行），不可混写 |
| macvlan 的作用像一台已接到宿主网卡上的交换机 | 官方文档 | https://cni.dev/plugins/current/main/macvlan/（L67，sha256 afb6723629ff） | 2026-11-29 | 支持 | 逐字：「macvlan functions like a switch that is already connected to the host interface.」；版本：页面未显示；条件：主语是 CNI macvlan 插件文档的比喻，不是内核 macvlan 文档；写成「CNI 文档的说法」 |
| macvlan 把宿主网卡（master）“征用”，在其上派生多个各有独立 MAC 的虚拟接口 | 官方文档 | https://cni.dev/plugins/current/main/macvlan/（L68，sha256 afb6723629ff） | 2026-11-29 | 支持 | 逐字：「A host interface gets “enslaved” with the virtual interfaces sharing the physical device but having distinct MAC addresses.」；版本：页面未显示；条件：页面括注原词 enslave（原文带引号的 “enslaved”，非 co-opt），「征用」是意译；不要写成独占 |
| macvlan 页称 isDefaultGateway、forceAddress、ipMasq 这类网关选项不属于 macvlan：需要这些行为用 bridge，或为 macvlan 另行配置宿主路由 | 官方文档 | https://cni.dev/plugins/current/main/macvlan/（L95，sha256 afb6723629ff） | 2026-11-29 | 支持 | 逐字：「use bridge when you need those behaviors, or configure host routing separately for macvlan.」；版本：页面未显示；条件：原文语境是 isDefaultGateway/forceAddress/ipMasq 这类网关选项不属于 macvlan：要这些行为用 bridge，或为 macvlan 另行配置宿主路由；页面只能写成这句，不能写成「macvlan 与宿主互通要另配」；论断已按核对者的条件改写，改写后与原文一致 |
| ipvlan 的所有虚拟接口共用宿主网卡的 MAC（与 macvlan 不同，macvlan 每个接口有自己的 MAC） | 官方文档 | https://cni.dev/plugins/current/main/ipvlan/（L70，sha256 3caa9153357d） | 2026-11-29 | 支持 | 逐字：「However unlike macvlan which generates a new MAC address for each interface, ipvlan devices all share the same MAC.」；版本：页面未显示 |
| ipvlan 的 master 是要被征用的宿主网卡，缺省为默认路由所在的接口 | 官方文档 | https://cni.dev/plugins/current/main/ipvlan/（L87，sha256 3caa9153357d） | 2026-11-29 | 支持 | 逐字：「master (string, optional): name of the host interface to enslave. Defaults to default route interface.」；版本：页面未显示；条件：缺省仅指非链式：链式且省略 master 时，取前一 Result 中的单个接口名（L97-101） |
| 容器经 ipvlan 接口无法访问宿主 | 官方文档 | https://cni.dev/plugins/current/main/ipvlan/（L94，sha256 3caa9153357d） | 2026-11-29 | 支持 | 逐字：「Therefore the container will not be able to reach the host via ipvlan interface.」；版本：页面未显示；条件：主语限 ipvlan 插件，限「经 ipvlan 接口」；原因是 ipvlan 不允许虚拟接口与 master 通信；不可推到 macvlan 等 |
| 要让容器连上宿主，官方建议让容器再加入一个能通宿主的网络（例如 ptp） | 官方文档 | https://cni.dev/plugins/current/main/ipvlan/（L95，sha256 3caa9153357d） | 2026-11-29 | 支持 | 逐字：「Be sure to also have container join a network that provides connectivity to the host (e.g. ptp).」；版本：页面未显示；条件：原文是 Be sure to（强提示）；例子 ptp 只是 e.g. |
| ipvlan 的 mode 可取 l2、l3、l3s，缺省为 l2 | 官方文档 | https://cni.dev/plugins/current/main/ipvlan/（L88，sha256 3caa9153357d） | 2026-11-29 | 支持 | 逐字：「mode (string, optional): one of “l2”, “l3”, “l3s”. Defaults to “l2”.」；版本：页面未显示；条件：页面须写明「缺省」是 CNI ipvlan 插件配置项 mode 的缺省 l2；内核 ipvlan 驱动默认是 l3（见第 18 行），两者不可混 |
| host-device 把宿主上已存在的设备从宿主网络命名空间移入容器网络命名空间 | 官方文档 | https://cni.dev/plugins/current/main/host-device/（L67-68，sha256 b165cf29cc68） | 2026-11-29 | 支持 | 逐字：「This simple plugin will move the requested device from the host’s network namespace to the container’s.」；版本：页面未显示；条件：无（原文还说 DEL 时设备移回宿主，论断未涉及） |
| host-device 的 useInterfaceNetwork 设为 true（默认 false）时，插件在把设备移进容器前取下宿主网卡的 IP 地址与路由，并在容器内应用；IPv6 的 SLAAC、DHCPv6 地址和 RA 学到的路由不复制，DPDK 绑定的设备不支持 | 官方文档 | https://cni.dev/plugins/current/main/host-device/（L77，sha256 b165cf29cc68） | 2026-11-29 | 支持 | 逐字：「useInterfaceNetwork (boolean, default false): When set to true, the plugin captures the host interface’s IP addresses and routes before moving the device into the container namespace, and then applies them inside the container.」；版本：页面未显示；条件：只能写成「useInterfaceNetwork 设为 true 时（默认 false）带入宿主网卡的 IPv4 地址（含 DHCP 租约，作永久地址）与路由；IPv6 SLAAC/DHCPv6 地址和 RA 学到的路由不复制；DPDK 绑定设备不支持」；论断漏了默认 false 与例外；论断已按核对者的条件改写，改写后与原文一致 |
| bridge 插件把所有容器接到一个位于宿主网络命名空间内的网桥（虚拟交换机）上 | 官方文档 | https://cni.dev/plugins/current/main/bridge/（L73，sha256 30d2d1d87c91） | 2026-11-29 | 支持 | 逐字：「With bridge plugin, all containers (on the same host) are plugged into a bridge (virtual switch) that resides in the host network namespace.」；版本：页面未显示；条件：保留「同一宿主上」（原文 on the same host）；per-network 指定网桥名 |
| bridge 中每个容器的一端是 veth pair 的一端，另一端接在网桥上 | 官方文档 | https://cni.dev/plugins/current/main/bridge/（L74，sha256 30d2d1d87c91） | 2026-11-29 | 支持 | 逐字：「The containers receive one end of the veth pair with the other end connected to the bridge.」；版本：页面未显示；条件：论断措辞别扭，页面写「容器内得到 veth pair 的一端，另一端接网桥」；IP 只配在容器侧（L75） |
| bridge 可以只用 L2 模式；此时若除同宿主容器之间的通信外还需要其他通信，要把网桥接到宿主网卡 | 官方文档 | https://cni.dev/plugins/current/main/bridge/（L77，sha256 30d2d1d87c91） | 2026-11-29 | 支持 | 逐字：「Alternatively, the bridge can function purely in L2 mode and would need to be bridged to the host network interface (if other than container-to-container communication on the same host is desired).」；版本：页面未显示；条件：原文括号是「除同宿主容器之间的通信外（若还需要其他通信）」，故含与宿主、外部；页面不可缩成「同宿主之外」；且是网关模式之外的另一种（Alternatively），用 would need；论断已按核对者的条件改写，改写后与原文一致 |
| bridge 的 portIsolation 开启后，容器只能与宿主或经网关通信 | 官方文档 | https://cni.dev/plugins/current/main/bridge/（L139，sha256 30d2d1d87c91） | 2026-11-29 | 支持 | 逐字：「When enabled containers can communicate only with the host, or through the gateway.」；版本：页面未显示；条件：页面注明默认 false，隔离设在宿主侧 veth（root netns）；「网关」指 isGateway 的网桥 IP，原文未展开 |
| ovs-cni 不配置网桥，由用户创建网桥并把它接入 L2、L3 或 overlay 网络 | 官方文档 | https://raw.githubusercontent.com/k8snetworkplumbingwg/ovs-cni/main/README.md（L7，sha256 1d961c6b97a9） | 2026-11-29 | 支持 | 逐字：「Note that ovs-cni does not configure bridges, it's up to a user to create them and connect them to L2, L3 or an overlay network.」；版本：页面未显示；条件：无（前提还有：Multus 与 NAD CRD 已装，宿主上 OVS 已安装并运行，L7、L9） |
| ovs-cni README 的示例里，带注解的示例 Pod 含默认的 eth0 和接在网桥上的 net1（net1 是示例输出，不是 ovs-cni 的规则） | 官方文档 | https://raw.githubusercontent.com/k8snetworkplumbingwg/ovs-cni/main/README.md（L58，sha256 1d961c6b97a9） | 2026-11-29 | 支持 | 逐字：「Such pod should contain default `eth0` interface connected to default Kubernetes network and also `net1` connected to the bridge.」；版本：页面未显示；条件：只能写成「README 示例中，注解 ovs-conf 的 samplepod 含 eth0 与接在 br1 上的 net1」；net1 是 Multus 默认编号的示例输出，不是 ovs-cni 的规则（可被 @ifname 改，见第 7、8 行）；论断已按核对者的条件改写，改写后与原文一致 |
| host-device 页称该插件会忽略 CNI_IFNAME，DEL 时设备被移回宿主 | 官方文档 | https://cni.dev/plugins/current/main/host-device/（L78，sha256 b165cf29cc68） | 2026-11-29 | 支持 | 逐字：「For this plugin, CNI_IFNAME will be ignored. Upon DEL, the device will be moved back.」；版本：cni.dev plugins current 页，页面未显示具体版本号；条件：原文没说容器内用什么名字，页面只能写「接口名不由 CNI_IFNAME 决定」，不要写成「沿用原名」；核对者在核对第 16 到 30 行时发现本句，本行由其发现拆出，摘录由组装脚本对原文做了子串断言 |
| Multus README 称，Kubernetes 里通常每个 Pod 只有一块网卡（回环除外） | 官方文档 | https://raw.githubusercontent.com/k8snetworkplumbingwg/multus-cni/master/README.md（L15，sha256 022524724994） | 2026-11-29 | 支持 | 逐字：「Typically, in Kubernetes each pod only has one network interface (apart from a loopback)」；版本：Multus master 分支，页面未显示版本号；条件：原文是 Typically（通常）；与第 1 行同一段（L15）的另一句，核对者读过 L15 整段，本行据此拆出，摘录由组装脚本对原文做了子串断言 |

## 官方未述与口径

- Multus 附加接口的缺省命名与编号：官方没有规则。README 图示是 net0、net1，how-to 示例是 net1、net2，另有 `@ifname` 指定的名字。页面只写示例，不写规则。
- host-device 页称忽略 CNI_IFNAME，与 Multus `@ifname` 和 CNI 规范的接口名论断存在张力；官方没说两者怎么组合，页面不替官方下结论。
- 内核文档只写「MAC 容量」，没有给数值，也没有给混杂模式触发的阈值；「每端口一个 MAC」的策略落在哪一端、违反后怎样，原文字面主语是 Linux 主机，策略在交换机侧是合理理解但不是原文明说。
- macvlan 页没有回答「Pod 能否访问宿主」；不能因此写成「macvlan 与宿主不通」，也不能写成「通」。
- ovs-cni README 没说 net1 的编号由谁决定；README 里 net1 是示例输出。bridge 的 portIsolation 里「宿主」「网关」具体指什么，原文没展开。
- 五份 cni.dev 与 ovs-cni 页面均未显示具体插件版本号；论断范围以抓取日 2026-11-29 的页面为准。
- 范围：本页不涉及 SR-IOV 机制（归 `note-sriov`），不涉及地址分配（归 `note-address-ipam`）与回包路由（归 `note-routing`）；OVS 的最低版本、组播行为本轮没有取证。
