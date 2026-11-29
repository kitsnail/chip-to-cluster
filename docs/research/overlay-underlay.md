# overlay 与 underlay：Cilium、Calico 的边界，以及与 underlay 组合的约束

- 支撑页面：暂无（slug 预留，页面写成后与之同名）
- 最后核对：2026-11-27（抓取日）；Pod 共享 netns 一条取自 2026-11-28 的补充抓取。2026-11-29 迁移，**迁移时未重新访问官方来源**
- 版本：Cilium 取 stable，页面自带 **1.20.5**；Calico 取 `docs.tigera.io/calico/latest`，页面无版本号

## 问题

什么时候 overlay 够用，什么需求 overlay 结构上做不到、必须走 underlay；overlay 与 underlay 并存时，MTU、返回路径、kube-proxy replacement 各有什么约束。

## 结论

1. 节点之间 IP/UDP 可达，overlay 就够用；它对底层网络的依赖最少，是 Cilium 与 Calico 的默认形态。
2. overlay 做不到的需求：Pod IP 直接对外路由、不接受隧道或 NAT、宿主 L2 段可达、组播广播、RDMA 与设备直通。后两项的原因分别是组播需要另开独立机制，设备归容器而两个 CNI 的数据面都不经手。
3. Cilium 与 Calico 的官方文档都**不覆盖** SR-IOV 与设备直通路径（有可核验的负证据）。
4. VXLAN 的 MTU：Cilium 写每包 50 字节开销；Calico 的 MTU 表给出 1500 对应 VXLAN(IPv4) 1450，两者互相印证。
5. 多网卡返回路径一致，要靠 rp_filter 的取值与策略路由；附加网卡的默认路由会与主网卡冲突。
6. Kubernetes 官方只要求「有一个实现网络模型的 CNI 插件」，**不引入「主 CNI」概念**；「主」的语义由 Multus 的 default network 定义。

## 论断与出处

类型均为官方文档。取用日期 2026-11-27，另注除外。

| 论断 | 出处 | 范围与口径 |
| --- | --- | --- |
| overlay 是封装底层不认识的包（如 Pod IP）进底层认识的外层包；好处是减少对底层网络的依赖 | `https://docs.tigera.io/calico/latest/networking/determine-best-networking` | |
| 未配置时 Cilium 自动跑在 overlay 模式，要求最少；只要节点间能用 IP/UDP 互通，底层拓扑无关 | `https://docs.cilium.io/en/stable/network/concepts/routing/` | |
| overlay 下集群外无法直连 Pod IP；个别负载需要直接可达时，可路由的 Pod IP 在运维上可能比 host network 更简单 | Calico determine-best-networking | |
| Calico 官方建议尽量不用 overlay：离开 workload 的包就是上线包，性能最高、网络最简单 | `https://docs.tigera.io/calico/latest/networking/configuring/vxlan-ipip` | |
| Calico 只为无封装（`ipipMode` 与 `vxlanMode` 均为 Never）的 IP 池应答宿主 L2 段；封装池被当作私有 Pod 网络，永不在宿主 L2 段通告 | `https://docs.tigera.io/calico/latest/networking/configuring/local-subnet-l2-reachability` | 同页记录：节点在同一 L2 段有多块网卡时，每块都会为代理 IP 应答，外部主机邻居表会在多个 MAC 间翻转 |
| Cilium 组播是独立的 beta 机制，需在每个 CiliumNode 上手工开；内核要求 AMD64 ≥ 5.10、AArch64 ≥ 6.0 | `https://docs.cilium.io/en/stable/network/multicast/` | |
| Multus 不分配设备：device plugin 通告资源，kubelet 逐容器分配 | `docs/device-resource-assignment.md`（multus-cni 仓库） | 设备归容器，两个 CNI 的数据面都不经手 |
| 负证据：Cilium 1.20.5 的 `searchindex.js` 共 610 个 docname，`grep -ci` 得 `multus`、`sriov`、`sr-iov` 均为 0；`/en/stable/network/kubernetes/sr-iov/` 与 `.../multus/` 均 HTTP 404；Calico 的 `sitemap.xml` 全量 URL 无 `sriov`、`veth`、`host-device` 页 | 上述 URL | 只说明文档不覆盖，不说明功能不存在 |
| cross-subnet 折中：同子网内不封包，性能同非 overlay | vxlan-ipip 页 | 逐字：「Packets sent within a single subnet are not encapsulated, so you get the performance of a non-overlay network.」 |
| 同节点流量的机制只有两段间接原文：socket-LB 在 socket 层完成目的翻译、不再需要下层 NAT；eBPF host-routing 完全绕过 iptables 与上层主机栈 | `https://docs.cilium.io/en/stable/network/kubernetes/kubeproxy-free/`；`https://docs.cilium.io/en/stable/operations/performance/tuning/` | host-routing 要求 eBPF kube-proxy replacement 与 eBPF masquerading，且与 Istio 不兼容（GitHub issue 36022）。**没有官方专页**，「同节点流量不过物理网卡」这句的官方原文未取到 |
| Cilium 每包 50 字节封装开销（VXLAN） | Cilium routing 页 | |
| Calico MTU 表：网络 MTU 1500 时，IP-in-IP(IPv4) 1480、VXLAN(IPv4) 1450、VXLAN(IPv6) 1430、WireGuard(IPv4) 1440、WireGuard(IPv6) 1420；不用 WireGuard 而用 IPv4 VXLAN 时配物理网络 MTU 减 50 | `https://docs.tigera.io/calico/latest/networking/configuring/mtu` | 只对新建 workload 生效 |
| Cilium 自动探测底层设备 MTU，可用 `--mtu` 覆盖；默认对 Pod endpoint 开 TCP PLPMTUD | tuning 页；`https://docs.cilium.io/en/stable/cmdref/cilium-agent/` | |
| rp_filter 严格模式下，入包若接口不是 FIB 里的最优反向路径则校验失败并默认丢弃；非对称路由建议用 loose 模式；`conf/{all,interface}/rp_filter` 取较大值；缺省 0，部分发行版在启动脚本里开启 | `https://docs.kernel.org/networking/ip-sysctl.html` | |
| `src_valid_mark` 为 0 时反向路径查找不含 fwmark；Linux 上 IP 地址属于整台主机而非某个接口（`arp_filter` 缺省 0 时内核可用其他接口的地址应答 ARP） | 同上 | 所以多网卡同网段时回包与 ARP 可能从「错的」网卡出去 |
| 策略路由按源地址、目的地址、入接口、tos、fwmark 选路，是显式解；Cilium 自己也用 | `https://man7.org/linux/man-pages/man8/ip-rule.8.html`；Cilium routing 页 | 内核需 `CONFIG_FIB_RULES=y`（Cilium System Requirements） |
| 附加网卡承担默认路由时，可能影响经集群默认网络转发流量 | `docs/how-to-use.md`（multus-cni 仓库） | 默认情况下 Pod 的默认路由走 eth0 |
| Cilium kube-proxy replacement 的内核要求：≥ 5.10，或同等（如 RHEL 8.10 的 4.18） | `https://docs.cilium.io/en/stable/operations/system_requirements/` | 对应 Cilium 1.20.5。Spiderpool 的页面写「大于 4.19」，对应 Cilium 1.14.3，见 `spiderpool.md`。**两个口径各注文档版本，不合并** |
| 默认 `kubeProxyReplacement=false`；设为 true 时，内核支持缺失则 agent 直接退出；direct routing 与 tunneling 模式都支持 | `https://docs.cilium.io/en/stable/network/kubernetes/kubeproxy-free/` | |
| 多设备环境：direct routing 只能用一个设备（`nodePort.directRoutingDevice`）；列出的设备在所有节点上必须同名；XDP 加速在所有设备上开启，各设备驱动都要有原生 XDP 支持 | 同上 | |
| 为 service mesh（如 Istio）或 KubeVirt、Kata、gVisor 这类 socket-LB 无效的场景，可绕过 socket-LB、回退到 veth 处的 tc 负载均衡（`--bpf-lb-sock-hostns-only`） | kubeproxy-free 页；cilium-agent cmdref | |
| 其他限制：SCTP 只在少数基本情形下支持；NFS/SMB 挂 ClusterIP 在 socket-LB 下可能坏，需内核补丁；DSR NodePort 与 TCP Fast Open 冲突，官方建议切 snat 模式 | kubeproxy-free 页 Limitations | |
| K8s 只要求有实现网络模型的 CNI 插件；该页全文无 Multus（`grep -ci multus` = 0） | `https://kubernetes.io/docs/concepts/extend-kubernetes/compute-storage-net/network-plugins/` | |
| 「主 CNI」在 Multus 中叫 default network：Multus 要求先装一个 CNI 作 Pod 到 Pod 网络，之后每个附加网络都是对它的补充 | `https://github.com/k8snetworkplumbingwg/multus-cni/blob/master/README.md` | |
| Calico 可改用 host-local IPAM；请求特定地址或池等 Calico 特性需要 calico-ipam，host-local 下不可用；`usePodCidr` 从 `Node.podCIDR` 取子网 | `https://docs.tigera.io/calico/latest/reference/configure-cni-plugins` | |
| Pod 内所有容器共享网络命名空间，含 IP 与端口；仅在 Pod 内，容器间可用 `localhost` 通信 | Kubernetes 官方文档源文件 `content/en/docs/concepts/workloads/pods/_index.md` | 2026-11-28 补充抓取，HTTP 200 |

## 官方未述与口径

- **未述**：Cilium 对「同节点流量不过物理网卡」的直接表述（只有 socket-LB 与 host-routing 两段间接材料）；pause 或沙箱容器的官方说明（`kubernetes.io/blog/2016/10/the-almighty-pause-container/` 返回 404，Pods 页全文无 `pause`、`sandbox`）；Calico host-local IPAM 与 Multus 组合下 Pod IP 归属的官方示例（只取到两者各自的说法）。
- **本轮未研究**：SR-IOV 与 Cilium 组合（官方文档 0 命中，需查仓库 issue 与文档外材料）；现网节点 `net.ipv4.conf.*.rp_filter` 的实际取值；Cilium IPAM 全模式对照（`network/concepts/ipam/` 返回 404，真实路径为 `network/concepts/ipam/index`，只读了 `ipam/kubernetes` 与 `ipam/cluster-pool`）。
- **口径**：MTU 1450 的来历有三方互证（Cilium 的 50 字节、Calico 的表、另一来源记录的 Cilium eth0 MTU 1500 / route MTU 1450），其中第三项来自仓库外的实测记录，见 `pod-network-perf.md` 的说明，这里只用前两项。
- **推断不是原文**：「同节点短路」只在上表给出两段间接原文，结论部分属推断。
