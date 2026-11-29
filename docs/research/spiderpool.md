# Spiderpool v1.3：underlay 场景的 IPAM、coordinator 与多网卡配置

- 支撑页面：暂无（slug 预留，页面写成后与之同名）
- 最后核对：2026-11-27（官方站点抓取日）。2026-11-29 迁移自抓取笔记，**迁移时未重新访问官方站点**

## 问题

underlay 方案（macvlan、SR-IOV 等）把 Pod 直接接到物理网络，Pod 地址不再由集群默认 CNI 发放。
Spiderpool 要补的缺口是什么：谁发地址、多网卡下路由怎么不乱、附加网卡的 CNI 配置怎么生成。

## 结论

1. Spiderpool 由三个子插件组成：spiderpool（IPAM）、coordinator、ifacer。后两者以链式调用方式使用，可选。
2. IPAM 的分配流程是「获取候选池 → 过滤候选池 → 候选池排序」；池的选择有 5 级优先级，高优先级覆盖低优先级。
3. coordinator 官方自述的能力只有三项：underlay Pod 访问 ClusterIP、多网卡下路由来回路径一致、固定 Pod MAC 前缀（并发免费 ARP 通告新 MAC）。**官方页面没有写它解决 Pod 与宿主机的连通。**
4. `SpiderMultusConfig` 用 CR 代替手写 NetworkAttachmentDefinition：一个 CR 声明一张网卡，控制器生成并维护对应的 NAD。
5. IP 冲突检测与网关检测现在由 IPAM 完成（`spiderpool-conf` 里的两个开关），不再是 coordinator 的能力。

## 论断与出处

出处 URL 前缀统一为 `https://spidernet-io.github.io/spiderpool/v1.3/`，下表只写后半段。类型均为官方文档，取用日期均为 2026-11-27。

| 论断 | 出处 | 范围与口径 |
| --- | --- | --- |
| agent（DaemonSet）逐节点安装 Multus、Coordinator、IPAM、CNI 插件；controller（Deployment）管理 CRD 并响应 agent 的分配与释放请求 | `concepts/arch-zh_CN/` | Pod 可同时接 1 张 overlay 网卡与多张 underlay 网卡，路由由 coordinator 调谐 |
| IPAM 池选择优先级：1 `ipam.spidernet.io/subnet(s)` → 2 `ipam.spidernet.io/ippool(s)` → 3 Namespace 注解 `default-ipv4-ippool` / `default-ipv6-ippool` → 4 CNI 配置 `default_ipv4_ippool` / `default_ipv6_ippool` → 5 `spec.default` | `concepts/ipam-des-zh_CN/` | 过滤依据：`spec.disable`、`podAffinity`、`nodeName`/`nodeAffinity`、`namespaceName`/`namespaceAffinity`。排序：podAffinity > nodeName/nodeAffinity > namespaceName/namespaceAffinity > multusName |
| 回收靠 Informer 事件加周期扫描，默认间隔 10 分钟 | `concepts/ipam-des-zh_CN/` | 逐字：「基于环境变量 SPIDERPOOL_GC_DEFAULT_INTERVAL_DURATION 定义的间隔时间（默认为 10 分钟）周期性扫描 IP 池的健壮性。」 |
| StatefulSet 复用原 IP，Deployment 只固定 IP 范围 | `concepts/ipam-des-zh_CN/` | |
| 亲和性字段既过滤也排序，匹配的字段越多越优先；nodeName 高于 nodeAffinity，namespaceName 高于 namespaceAffinity | `usage/spider-affinity-zh_CN/` | |
| coordinator 是 CNI meta-plugin，在 main CNI 之后被调用 | `concepts/coordinator-zh_CN/` | 自述三项能力见「结论」第 3 条；另有 `hostRPFilter`、`hostRuleTable` 字段 |
| coordinator 字段：`mode`（auto/underlay/overlay，默认 auto）、`tunePodRoutes`、`podDefaultRouteNic`、`podMACPrefix`（两字节，首字节最低位须为 0，如 "0a:1b"）、`txQueueLen` | `concepts/coordinator-zh_CN/` | |
| `SpiderCoordinator` 全局只有一个实例，安装时自动生成，不需要手工创建 | `reference/crd-spidercoordinator` | 逐字：「There is only one instance of this resource, which is automatically generated while you install Spiderpool and does not need to be created manually.」 |
| `podCIDRType` 可选 auto/cluster/calico/cilium/none；`none` 时需手工配 `hijackCIDR`；cilium 仅支持 IPAM 模式 cluster-pool/kubernetes/multi-pool | `reference/crd-spidercoordinator` | calico 仅在集群 CNI 为 calico 时可用 |
| 使用 NetworkManager 的系统，官方建议在 `/etc/NetworkManager/conf.d/spidernet.conf` 写 `unmanaged-devices=interface-name:^veth*` | `concepts/coordinator-zh_CN/` | |
| K8s 1.29 起才自动同步 ServiceCIDR 资源到 status | `concepts/coordinator-zh_CN/` | |
| `SpiderMultusConfig` 自动生成并管理 NAD，替代手写 JSON；SRIOV 的 `mtu` 不能超过 PF 的 MTU | `reference/crd-spidermultusconfig`、`usage/spider-multus-config-zh_CN/` | 逐字：「mtu / mtu of the vf Interface, the max mtu can't be over than the PF Interface」 |
| 未配置 `spec.coordinator.policyRoutes` 时，coordinator 用 `SpiderCoordinator.spec.policyRoutes` 的全局默认值 | `usage/spider-multus-config-zh_CN/` | |
| IP 冲突检测与网关检测由 IPAM 完成，开关为 `spiderpool-conf` 的 `enableIPConflictDetection`、`enableGatewayDetection` | `reference/configmap`、`concepts/coordinator-zh_CN/`（该页的 `detectOptions` 标注「遗弃，现在由 IPAM 完成」） | 启用冲突检测后，检测到冲突会阻止 Pod 创建；有的交换机不允许被 ARP 探测，此时须把 `enableGatewayDetection` 设为 false；改配置后须重启 agent 与 controller（`usage/faq-zh_CN/`） |
| `SpiderIPPool`：`subnet` 必填且不得重叠；已配置 `gateway` 时 `routes` 不要配默认路由 0.0.0.0/0 | `reference/crd-spiderippool`、`usage/route-zh_CN/` | 逐字：「routes / custom routes in this pool (please don't set default route 0.0.0.0/0 if property gateway exists)」 |
| 多网卡下 main 表通常放不下两条默认路由；单独用 IPAM 时可用 `cleangateway: true`，搭配 coordinator 则可忽略该字段 | `usage/spider-ippool-zh_CN/` | |
| SpiderSubnet：应用在 Pod 注解声明 Subnet，自动创建固定 IP 的 IPPool 并随扩缩容调整；自动池名 `auto{ipVersion}-{appName}-{NicName}-{Max5RandomCharacter}` | `usage/spider-subnet-zh_CN/` | 须 helm `--ipam.spiderSubnet.enable=true --ipam.spiderSubnet.autoPool.enable=true`；不支持自主式 Pod；集群版本最低 v1.21（`usage/faq-zh_CN/`） |
| SpiderSubnet 相关注解优先级恒高于 IPPool 相关注解；`ippools` 优先于 `ippool`；多网卡注解里 `interface` 必填 | `reference/annotation` | SpiderSubnet 自 v0.4.0 起默认启用 |
| underlay Pod 访问 Service 有两种方案：coordinator 把访问 ClusterIP 的流量劫持到主机再经 kube-proxy iptables 转发；或依赖 Cilium 的 kube-proxy replacement | `usage/underlay_cni_service-zh_CN/` | 前者强烈依赖 MASQUERADE，underlay 子网与 clusterCIDR 相同时须设 `masqueradeAll` 为 true。overlay 模式的路由在 Pod 启动时注入，CIDR 变化须重启 Pod |
| Cilium kube-proxy replacement 方案的内核要求 | `usage/underlay_cni_service-zh_CN/` | 该页写「至少大于 4.19」，语境是 Cilium 1.14.3。Cilium 1.20.5 的 System Requirements 写「≥ 5.10 或同等（如 RHEL 8.10 的 4.18）」，见 `overlay-underlay.md`。**两个口径各写各的版本，不合并** |
| Calico + Macvlan 共存时 Pod 直连有多个丢包点；规避手段为节点 sysctl `net.netfilter.nf_conntrack_tcp_be_liberal=1`（须重启 kube-proxy）与 Calico Felix `disableConntrackInvalidCheck: true` | `concepts/multi_cni_coexist-zh_CN/` | 前者要求 k8s 大于 v1.29，低于 v1.29 无法规避。两者解决不同丢包点 |
| Cilium VXLAN 与 RDMA 混合节点出现 MTU 黑洞时，用 `vethMTU` 给 veth0 设更小 MTU；须大于 0，默认 1500 | `usage/cilium-rdma-mtu-zh_CN/` | 全局（SpiderCoordinator）与单个网络配置（`spec.coordinator.vethMTU`）两级可覆盖 |
| IPoIB 方案不提供 RDMA 通信能力，只适合 TCP/IP 应用 | `usage/ipoib-zh_CN/` | 宿主机须有 IB 网卡并装好驱动 |
| 给 ipvlan 加带宽管理与 NetworkPolicy，要借助 cilium-chaining 项目 | `usage/ipvlan_bandwidth-zh_CN/` | 需节点内核大于 4.19、集群装 Calico 且不能重复装 Cilium 组件；cilium-chaining 基于 cilium v1.12.7 构建 |
| AI 集群 RDMA 组网：共享（Macvlan + RDMA shared device plugin，仅 RoCE）与隔离（SR-IOV，RoCE 与 IB）两套方案；SR-IOV 方案仅限裸金属 | `usage/install/ai/` | MTU 须满足 switch MTU ≥ PF MTU ≥ VF MTU，VF 不会自动跟随 PF。逐字：「Note: The factory default MTU of switches is usually 1500. Make sure the switch MTU has been adjusted accordingly, otherwise RDMA packets will be dropped.」 |
| SR-IOV 入门：`resourceName` 由 sriov-operator 的 `resourcePrefix` 与 `SriovNetworkNodePolicy` 的 `resourceName` 拼接；`SpiderIPPool.spec.multusName` 须与 `SpiderMultusConfig` 的 name/namespace 匹配 | `usage/install/underlay/get-started-sriov-zh_CN/` | |
| Calico + BGP 场景把 IPAM 换成 Spiderpool：改 `10-calico.conflist` 的 `"ipam": {"type": "spiderpool"}`，须建一个与 Spiderpool 子网 CIDR 相同的 Calico IPPool，否则 Calico 不宣告该子网路由 | `usage/install/underlay/get-started-calico-zh_CN/` | 要求 Calico 不配 IPIP/vxlan 隧道、开 fullmesh BGP |
| OVS 入门：宿主机先建 OVS 网桥，须保证重启后仍可用 | `usage/install/underlay/get-started-ovs-zh_CN/` | 示例用 netplan 持久化，并检查 eth0 是否也被 netplan 纳管 |

## 官方未述与口径

- **`vethLinkAddress` 字段类型**：英文 CRD 页写作 boolean、默认 false；中文概念页写作链接本地地址字符串（如 `169.254.200.1`）。两页不一致，该字段的取值不下结论，以实际 CRD 为准。
- **coordinator 与 Pod↔宿主机连通**：2026-11-28 重抓 `concepts/coordinator-zh_CN/`（HTTP 200）逐行检索，页面自述能力只有「结论」第 3 条的三项。早先的汇总曾写成「coordinator 解决 Pod↔宿主机连通性」，回查后不成立，已更正。
- 未读完或未覆盖：`detectOptions` 继承到 IPAM 的完整语义、`podRPFilter` 与 `hostRPFilter` 的差异；SpiderEndpoint、SpiderReservedIP 的 Status 与 webhook 校验细节；ifacer 独立页与 metrics 全清单；StatefulSet/KubeVirt 静态 IP；Macvlan 共享 RDMA 与 SR-IOV 隔离 RDMA 的完整 helm 参数（只取到 `usage/install/ai/` 的原理与 MTU 规则）；`usage/multi-interfaces-annotation` 的中文版返回 404；v1.3 与最新 main 的差异。
- 版本：以上均取自 v1.3 文档站，29 页逐页 `curl` 抓取，HTTP 200。性能数字见 `pod-network-perf.md`。
