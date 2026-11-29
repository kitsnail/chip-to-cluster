# 与 overlay/underlay 相邻、但不属于 D1 的论断（待各自的叶取证）

- 支撑页面：`01-overview`
- 取用日期：2026-11-27（官方站点抓取日），2026-11-28（Pod netns 一条补充抓取）。2026-11-29 从 `overlay-underlay.md` 拆出，**拆出时未重新访问官方来源**
- 上游版本：Cilium 取 stable，页面自带 1.20.5；Calico 取 docs.tigera.io/calico/latest，页面无版本号

这 13 条论断原在 `overlay-underlay.md`，不属于「overlay 还是 underlay」这一页，原样搬到这里，不改一个字。
它们将由对应的叶（附加网卡 CNI、地址分配、路由与策略路由）立项时按流水线 ADR-0010 重新取证；在此之前核对列一律「待核」。

## 问题

多网卡 Pod 的返回路径、附加网卡与默认路由、Cilium kube-proxy replacement 的约束、K8s 网络模型与 Multus 的「主 CNI」语义，各有什么官方依据。

## 结论

5. 多网卡返回路径一致，要靠 rp_filter 的取值与策略路由；附加网卡的默认路由会与主网卡冲突。
6. Kubernetes 官方只要求「有一个实现网络模型的 CNI 插件」，**不引入「主 CNI」概念**；「主」的语义由 Multus 的 default network 定义。

## 论断与出处

| 论断 | 类型 | 出处 | 取用日期 | 核对 | 范围与口径 |
| --- | --- | --- | --- | --- | --- |
| rp_filter 严格模式下，入包若接口不是 FIB 里的最优反向路径则校验失败并默认丢弃；非对称路由建议用 loose 模式；`conf/{all,interface}/rp_filter` 取较大值；缺省 0，部分发行版在启动脚本里开启 | 官方文档 | `https://docs.kernel.org/networking/ip-sysctl.html` | 2026-11-27 | 待核 |  |
| `src_valid_mark` 为 0 时反向路径查找不含 fwmark；Linux 上 IP 地址属于整台主机而非某个接口（`arp_filter` 缺省 0 时内核可用其他接口的地址应答 ARP） | 官方文档 | 同上 | 2026-11-27 | 待核 | 所以多网卡同网段时回包与 ARP 可能从「错的」网卡出去 |
| 策略路由按源地址、目的地址、入接口、tos、fwmark 选路，是显式解；Cilium 自己也用 | 官方文档 | `https://man7.org/linux/man-pages/man8/ip-rule.8.html`；Cilium routing 页 | 2026-11-27 | 待核 | 内核需 `CONFIG_FIB_RULES=y`（Cilium System Requirements） |
| 附加网卡承担默认路由时，可能影响经集群默认网络转发流量 | 官方文档 | `docs/how-to-use.md`（multus-cni 仓库） | 2026-11-27 | 待核 | 默认情况下 Pod 的默认路由走 eth0 |
| Cilium kube-proxy replacement 的内核要求：≥ 5.10，或同等（如 RHEL 8.10 的 4.18） | 官方文档 | `https://docs.cilium.io/en/stable/operations/system_requirements/` | 2026-11-27 | 待核 | 对应 Cilium 1.20.5。Spiderpool 的页面写「大于 4.19」，对应 Cilium 1.14.3，见 `spiderpool.md`。**两个口径各注文档版本，不合并** |
| 默认 `kubeProxyReplacement=false`；设为 true 时，内核支持缺失则 agent 直接退出；direct routing 与 tunneling 模式都支持 | 官方文档 | `https://docs.cilium.io/en/stable/network/kubernetes/kubeproxy-free/` | 2026-11-27 | 待核 |  |
| 多设备环境：direct routing 只能用一个设备（`nodePort.directRoutingDevice`）；列出的设备在所有节点上必须同名；XDP 加速在所有设备上开启，各设备驱动都要有原生 XDP 支持 | 官方文档 | 同上 | 2026-11-27 | 待核 |  |
| 为 service mesh（如 Istio）或 KubeVirt、Kata、gVisor 这类 socket-LB 无效的场景，可绕过 socket-LB、回退到 veth 处的 tc 负载均衡（`--bpf-lb-sock-hostns-only`） | 官方文档 | kubeproxy-free 页；cilium-agent cmdref | 2026-11-27 | 待核 |  |
| 其他限制：SCTP 只在少数基本情形下支持；NFS/SMB 挂 ClusterIP 在 socket-LB 下可能坏，需内核补丁；DSR NodePort 与 TCP Fast Open 冲突，官方建议切 snat 模式 | 官方文档 | kubeproxy-free 页 Limitations | 2026-11-27 | 待核 |  |
| K8s 只要求有实现网络模型的 CNI 插件；该页全文无 Multus（`grep -ci multus` = 0） | 官方文档 | `https://kubernetes.io/docs/concepts/extend-kubernetes/compute-storage-net/network-plugins/` | 2026-11-27 | 待核 |  |
| 「主 CNI」在 Multus 中叫 default network：Multus 要求先装一个 CNI 作 Pod 到 Pod 网络，之后每个附加网络都是对它的补充 | 官方文档 | `https://github.com/k8snetworkplumbingwg/multus-cni/blob/master/README.md` | 2026-11-27 | 待核 |  |
| Calico 可改用 host-local IPAM；请求特定地址或池等 Calico 特性需要 calico-ipam，host-local 下不可用；`usePodCidr` 从 `Node.podCIDR` 取子网 | 官方文档 | `https://docs.tigera.io/calico/latest/reference/configure-cni-plugins` | 2026-11-27 | 待核 |  |
| Pod 内所有容器共享网络命名空间，含 IP 与端口；仅在 Pod 内，容器间可用 `localhost` 通信 | 官方文档 | Kubernetes 官方文档源文件 `content/en/docs/concepts/workloads/pods/_index.md` | 2026-11-28 | 待核 | 2026-11-28 补充抓取，HTTP 200 |

## 官方未述与口径

- **未述**：pause 或沙箱容器的官方说明（`kubernetes.io/blog/2016/10/the-almighty-pause-container/` 返回 404，Pods 页全文无 `pause`、`sandbox`）；Calico host-local IPAM 与 Multus 组合下 Pod IP 归属的官方示例（只取到两者各自的说法）。
- **本轮未研究**：现网节点 `net.ipv4.conf.*.rp_filter` 的实际取值；Cilium IPAM 全模式对照（`network/concepts/ipam/` 返回 404，真实路径为 `network/concepts/ipam/index`，只读了 `ipam/kubernetes` 与 `ipam/cluster-pool`）。
