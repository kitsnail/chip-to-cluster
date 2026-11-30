# PCIe 拓扑、IOMMU、VFIO、ATS：网卡与 GPU 隔了多远，什么会让数据绕道

- 支撑页面：`note-pcie-topology`
- 取用日期：2026-11-30
- 上游版本：NCCL 用户指南（环境变量页、GPU 故障排查页，页眉标注 NCCL 2.32.3 documentation）；CUDA 文档《GPUDirect RDMA》概览（页眉标注 GPUDirect RDMA 13.5 documentation）；Linux 内核文档站 VFIO 页与 IOMMUFD 页（页眉标注 7.4.0-rc5）；Linux 内核 master 分支的 p2pdma.rst（取用日 master，无版本号）
- 中心问题：网卡与 GPU 之间的数据，什么时候能留在 PCIe 树里走近路，什么会把它绕到 CPU 根复合体或翻译层上去？
- 逻辑线：缺口链。枢纽：「数据要不要上到根复合体」。缺口（直达要求两个设备在树上够近）→ 树内的路径定义明确，到了根复合体有几种走法（p2pdma）→ NCCL 的处置：IO 虚拟化可能把点对点流量重定向到根复合体，交换芯片上的 ACS 要关 → IOMMU：GPUDirect RDMA 目前要求它关闭或直通 → VFIO 以 IOMMU group 交设备，举例说明隔离粒度会被削弱 → 虚拟机里关不掉 ACS，NCCL 要求为最高性能启用 ATS → 速查：现象对应哪一层（本站判断）。
- 来源：2026-11-30 按 ADR-0010 与 ADR-0014 取证，全部是本日重新抓取的官方原文（6 份，落盘在本地 scratch，不入库）。本页是 `note-gdr`、`note-sriov` 里「先认词」的落脚处；路径类型表与 NCCL_NET_GDR_LEVEL 的用法留在 `note-gdr`，本页只引用其中的树位置。

## 问题

GPUDirect RDMA 与 SR-IOV 都依赖 PCIe 拓扑，现有两页对 PCIe 树、根复合体、交换芯片、IOMMU、VFIO、ATS 只各给一笔。读者（薄弱处在存储与网络）要先有一棵树，再知道：近路在哪些位置存在，什么设置会把它拦掉，拦掉之后官方给什么办法。

问题清单（S3 覆盖检查：每一问至少有一条「支持」的论断）：

1. 根复合体、交换芯片、端点各是什么？——官方文档没有通用定义（见「官方未述」）；有「支持」的论断的是它们在路径判断里的位置：host bridge / root port 是 TLP 路由定义明确的边界（表第 6 行），GPU 与网卡要在同一上游根复合体（第 17 行），PIX 与 PXB 以 PCI switch 为界（第 1、2 行）
2. PIX、PXB、PHB、SYS 对应树上哪种位置？——NCCL 环境变量页的四行取值（第 1 到 4 行）
3. IOMMU 与 VFIO 各管什么？——IOMMU 可以翻译并限制设备使用的 DMA 地址（第 30 行），Linux 裸机上 CUDA 与驱动栈不支持开着它的点对点传输（第 31 行），GPUDirect RDMA 目前要求它关闭或直通（第 19、20 行）；VFIO 在 IOMMU 保护下把设备暴露给用户态，以 IOMMU group 为所有权单位（第 22、24 到 26 行）
4. ACS 为何把点对点流量引到 CPU 根复合体？——官方写了现象与处置（第 7、11、13、14 行：IO 虚拟化可能把点对点流量重定向到根复合体，交换芯片上的 ACS 需要关闭），没有写「为何」；「为了过 IOMMU」是三处原文合并读出的归纳（表末行，核对「不确定」），页面只用「合起来读」卡片呈现（措辞「似乎」，页脚声明），「为何」本身留在官方未述
5. ATS 的作用与 IOMMU 的关系？——只取到：虚拟机里需要 ACS、为最高性能要在网卡上启用 ATS（第 15、16 行）；ATS 是每设备的属性、可被标为不支持、启用后设备 TLB 随失效（第 27 到 29 行）；ATS 怎样起作用官方文档没有展开

覆盖结果：五问都有「支持」的论断。第 1 问与第 5 问只能写到官方写到的地方，页面对根复合体、交换芯片、端点用一句话概括，页脚声明这是本站概括，不是官方定义；ATS 只写官方写的两件事，不写机制。

## 结论

1. NCCL 把网卡与 GPU 的距离分成四级：PIX 在同一个 PCI switch 上，PXB 经 PCI switch 相连（可能多跳），PHB 在同一 NUMA 节点、流量经过 CPU，SYS 跨 NUMA 节点经 SMP 互联（如 QPI/UPI），后者原文注为总是开启。（依据：表第 1 到 4 行）
2. 直达对树的要求写在 CUDA 文档：最重要的限制是两个设备必须在同一个上游 PCIe 根复合体下，部分限制取决于平台、可能被解除；路径上只有 PCIe switch 是三种情形里最优的一种。（依据：第 17、18、21 行）
3. 内核 p2pdma 页给出树里的走法：TLP 路由在到达 host bridge 或 root port 之前定义明确；经过 PCIe switch 时，按 ACS 设置事务可以完全留在层级内；到了 host bridge 可能折回、在 SOC 内转到另一个 root port 或在 SOC 内部路由；PCIe 规范没定义层级域之间的转发，内核默认阻止，列入允许列表的已知可用硬件除外。（依据：第 6 到 10 行）
4. NCCL 排障页：IO 虚拟化（VT-d 或 IOMMU）可能把所有 PCI 点对点流量重定向到 CPU 根复合体，导致明显降速甚至挂死；PCI switch 开了 ACS 需要关闭；在受影响的系统上症状可能像应用或框架的 bug。（依据：第 11 到 14 行）
5. GPUDirect RDMA 目前要求 IOMMU 关闭或配成直通，因为它依赖各设备看到的物理地址相同，与做非 1:1 翻译的 IOMMU 不兼容。（依据：第 19、20 行）
6. VFIO 在 IOMMU 保护的环境里把设备直接暴露给用户态；IOMMU group 是能与其余设备隔离的一组设备，是 VFIO 的所有权单位；组内有多个设备时每个都要绑定到 VFIO 驱动（括注：没有 VFIO 驱动时仅从宿主驱动解绑也足以让 group 可用）；同一 group 只能有一个 DMA owner。VFIO 页举例说明隔离粒度会被削弱：多功能设备的功能之间有后门，或桥不具备 ACS 能力而允许不经 IOMMU 的重定向。（依据：第 22 到 26 行、第 23 行）
7. 虚拟机需要 ACS，所以关闭它不是选项；官方给的办法是为拿到最高性能在虚拟机内的网络适配器上启用 ATS，裸机情形原文未述。IOMMUFD 页：ATS 是每设备的属性，可被报告为不支持或不可用，启用后设备 TLB 随失效。（依据：第 15、16、27 到 29 行）
8. 归纳（不是官方原句，页面以「合起来读」卡片呈现并声明）：把第 3 条的「经过 switch 时按 ACS 设置事务可以留在层级内」、第 4 条的「IO 虚拟化可能重定向到根复合体」、第 6 条的「不具备 ACS 能力的桥可能允许不经 IOMMU 的重定向」合起来读，ACS 的重定向似乎也是让流量过 IOMMU 的办法。三处文档各自只写了一半；页面措辞用「似乎」，并明示是合起来读出的。（依据：表末行）

## 论断与出处

核对列取值见 ADR-0010：支持、部分、不确定、待核；留空等于没核对。第 N 行即表中第 N 条论断。

| 论断 | 类型 | 出处 | 取用日期 | 核对 | 范围与口径 |
| --- | --- | --- | --- | --- | --- |
| NCCL_NET_GDR_LEVEL 取值 PIX：GPU 与网卡在同一 PCI switch 上时使用 GPU Direct RDMA | 官方文档 | https://docs.nvidia.com/deeplearning/nccl/user-guide/docs/env.html（L1415，sha256 3ea65676d237） | 2026-11-30 | 支持 | 逐字：「PIX  : Use GPU Direct RDMA when GPU and NIC are on the same PCI switch.」；版本：NCCL 2.32.3 文档（页眉标注） |
| NCCL_NET_GDR_LEVEL 取值 PXB：GPU 与网卡经 PCI switch 相连（可能多跳）时使用 GPU Direct RDMA | 官方文档 | https://docs.nvidia.com/deeplearning/nccl/user-guide/docs/env.html（L1416，sha256 3ea65676d237） | 2026-11-30 | 支持 | 逐字：「PXB  : Use GPU Direct RDMA when GPU and NIC are connected through PCI switches (potentially multiple hops).」；版本：NCCL 2.32.3 文档（页眉标注） |
| NCCL_NET_GDR_LEVEL 取值 PHB：GPU 与网卡在同一 NUMA 节点时使用 GPU Direct RDMA，流量经过 CPU | 官方文档 | https://docs.nvidia.com/deeplearning/nccl/user-guide/docs/env.html（L1417，sha256 3ea65676d237） | 2026-11-30 | 支持 | 逐字：「PHB  : Use GPU Direct RDMA when GPU and NIC are on the same NUMA node. Traffic will go through the CPU.」；版本：NCCL 2.32.3 文档（页眉标注） |
| NCCL_NET_GDR_LEVEL 取值 SYS：跨 NUMA 节点经 SMP 互联（如 QPI/UPI）时也使用 GPU Direct RDMA，原文注为 always enabled | 官方文档 | https://docs.nvidia.com/deeplearning/nccl/user-guide/docs/env.html（L1418，sha256 3ea65676d237） | 2026-11-30 | 支持 | 逐字：「SYS  : Use GPU Direct RDMA even across the SMP interconnect between NUMA nodes (e.g., QPI/UPI) (always enabled).」；版本：NCCL 2.32.3 文档（页眉标注） |
| NCCL_NET_GDR_C2C：经 C2C 互联连到 GPU 的 CPU 上挂的网卡（距离 PHB）启用 GPU Direct RDMA，并覆盖 NCCL_NET_GDR_LEVEL 对该网卡的设置 | 官方文档 | https://docs.nvidia.com/deeplearning/nccl/user-guide/docs/env.html（L1430，sha256 3ea65676d237） | 2026-11-30 | 支持 | 逐字：「This effectively overrides the NCCL_NET_GDR_LEVEL setting for this particular NIC.」；版本：NCCL 2.32.3 文档（页眉标注）；页面不用 |
| 对 PCIe，TLP 的路由在到达 host bridge 或 root port 之前是定义明确的 | 官方文档 | https://raw.githubusercontent.com/torvalds/linux/master/Documentation/driver-api/pci/p2pdma.rst（L16-17，sha256 dec070b7354d） | 2026-11-30 | 支持 | 逐字：「For PCIe the routing of Transaction Layer Packets (TLPs) is well-defined up」；版本：Linux 内核 master 分支 Documentation/driver-api/pci/p2pdma.rst（取用日 master，无版本号） |
| 路径经过 PCIe switch 时，按 ACS 设置，事务可以完全在 PCIe 层级内路由、不到达 root port | 官方文档 | https://raw.githubusercontent.com/torvalds/linux/master/Documentation/driver-api/pci/p2pdma.rst（L17-19，sha256 dec070b7354d） | 2026-11-30 | 支持 | 逐字：「then based on the ACS settings the transaction can route entirely within」；版本：Linux 内核 master 分支 Documentation/driver-api/pci/p2pdma.rst（取用日 master，无版本号） |
| 事务到达 host bridge 后，可能原路从同一 root port 折回，或在 CPU SOC 内路由到另一 root port，或在 SOC 内部路由 | 官方文档 | https://raw.githubusercontent.com/torvalds/linux/master/Documentation/driver-api/pci/p2pdma.rst（L22-24，sha256 dec070b7354d） | 2026-11-30 | 支持 | 逐字：「hairpin back out the same root port, be routed inside the CPU SOC to another」；版本：Linux 内核 master 分支 Documentation/driver-api/pci/p2pdma.rst（取用日 master，无版本号） |
| PCIe 规范没有定义层级域之间的事务转发，内核默认阻止这种路由 | 官方文档 | https://raw.githubusercontent.com/torvalds/linux/master/Documentation/driver-api/pci/p2pdma.rst（L26-27，sha256 dec070b7354d） | 2026-11-30 | 支持 | 逐字：「The PCIe specification doesn't define the forwarding of transactions between」；版本：Linux 内核 master 分支 Documentation/driver-api/pci/p2pdma.rst（取用日 master，无版本号） |
| 内核有允许列表，列入已知可用硬件时，任意两个 PCIe 设备之间的 P2P 都被允许 | 官方文档 | https://raw.githubusercontent.com/torvalds/linux/master/Documentation/driver-api/pci/p2pdma.rst（L28-29，sha256 dec070b7354d） | 2026-11-30 | 支持 | 逐字：「allow list to allow detecting known-good HW, in which case P2P between any」；版本：Linux 内核 master 分支 Documentation/driver-api/pci/p2pdma.rst（取用日 master，无版本号）；该句语境是上一句的跨层级域路由，页面引用时带上这一前提 |
| 原文在 NCCL 排障页「PCI Access Control Services (ACS)」节的 Baremetal systems 小节说：IO 虚拟化（即 VT-d 或 IOMMU）可能干扰 GPU Direct，把所有 PCI 点对点流量重定向到 CPU 根复合体，造成明显降速甚至挂死 | 官方文档 | https://docs.nvidia.com/deeplearning/nccl/user-guide/docs/troubleshooting/gpu_troubleshooting.html（L677，sha256 a5cdbc9f3794） | 2026-11-30 | 支持 | 逐字：「IO virtualization (also known as VT-d or IOMMU) can interfere with GPU Direct by redirecting all PCI point-to-point」；版本：NCCL 2.32.3 文档（页眉标注）；核对者判「部分」，论断已按其建议改写，改写后的句子由本表登记者核对 |
| 原文在「Linux bare-metal IOMMU and PCIe peer-to-peer」节说：在受影响的系统上，症状可能像应用或框架的 bug，而不是清楚的 NCCL 错误。 | 官方文档 | https://docs.nvidia.com/deeplearning/nccl/user-guide/docs/troubleshooting/gpu_troubleshooting.html（L653，sha256 a5cdbc9f3794） | 2026-11-30 | 支持 | 逐字：「symptoms can look like application or framework bugs rather than a clean NCCL」；版本：NCCL 2.32.3 文档（页眉标注） |
| 原文在「PCI Access Control Services (ACS)」节的 Baremetal systems 小节说：PCI 交换机若开启了 ACS，需要关闭。（lspci 中 SrcValid+ 的判据在 L681，本表未单列。） | 官方文档 | https://docs.nvidia.com/deeplearning/nccl/user-guide/docs/troubleshooting/gpu_troubleshooting.html（L684，sha256 a5cdbc9f3794） | 2026-11-30 | 支持 | 逐字：「If PCI switches have ACS enabled, it needs to be disabled.」；版本：NCCL 2.32.3 文档（页眉标注） |
| 原文在 ACS 节说：在部分系统上，可以在 BIOS 中关闭 IO 虚拟化或 VT-d 来关闭 ACS；Broadcom PLX 设备可在 OS 中做，但每次重启后要重做。 | 官方文档 | https://docs.nvidia.com/deeplearning/nccl/user-guide/docs/troubleshooting/gpu_troubleshooting.html（L685，sha256 a5cdbc9f3794） | 2026-11-30 | 支持 | 逐字：「by disabling IO virtualization or VT-d. For Broadcom PLX devices, it can be done from the OS but needs to」；版本：NCCL 2.32.3 文档（页眉标注） |
| 原文在 ACS 节「Virtual machines」小段说：虚拟机需要 ACS 才能工作，因此关闭 ACS 不是选项。 | 官方文档 | https://docs.nvidia.com/deeplearning/nccl/user-guide/docs/troubleshooting/gpu_troubleshooting.html（L701，sha256 a5cdbc9f3794） | 2026-11-30 | 支持 | 逐字：「Virtual machines require ACS to function, hence disabling ACS is not an option. To run with maximum」；版本：NCCL 2.32.3 文档（页眉标注） |
| 原文在 ACS 节「Virtual machines」小段说：要在虚拟机内跑到最高性能，需要在网络适配器上启用 ATS；原文仅就虚拟机场景这样说，裸机情形未述 | 官方文档 | https://docs.nvidia.com/deeplearning/nccl/user-guide/docs/troubleshooting/gpu_troubleshooting.html（L702，sha256 a5cdbc9f3794） | 2026-11-30 | 支持 | 逐字：「performance inside virtual machines, ATS needs to be enabled in network adapters.」；版本：NCCL 2.32.3 文档（页眉标注）；核对者判「部分」，论断已按其建议改写，改写后的句子由本表登记者核对；原文只在虚拟机场景提出，页面不写裸机情形 |
| GPUDirect RDMA 最重要的限制：两个设备必须共享同一个上游 PCI Express root complex | 官方文档 | https://docs.nvidia.com/cuda/gpudirect-rdma/index.html（L65-65，sha256 531cb3db0908） | 2026-11-30 | 支持 | 逐字：「A number of limitations can apply, the most important being that the two devices must share the same upstream PCI Express root complex.」；版本：CUDA GPUDirect RDMA 13.5 文档（页眉标注） |
| 部分限制取决于平台，原文称在当前或未来产品中可能被解除 | 官方文档 | https://docs.nvidia.com/cuda/gpudirect-rdma/index.html（L65-65，sha256 531cb3db0908） | 2026-11-30 | 支持 | 逐字：「Some of the limitations depend on the platform used and could be lifted in current/future products.」；版本：CUDA GPUDirect RDMA 13.5 文档（页眉标注） |
| GPUDirect RDMA 目前要求 IOMMU 关闭，或配置为直通（pass-through）翻译，才能工作 | 官方文档 | https://docs.nvidia.com/cuda/gpudirect-rdma/index.html（L208-208，sha256 531cb3db0908） | 2026-11-30 | 支持 | 逐字：「they must be disabled or configured for pass-through translation for GPUDirect RDMA to work.」；版本：CUDA GPUDirect RDMA 13.5 文档（页眉标注）；核对者判「部分」，论断已按其建议改写，改写后的句子由本表登记者核对 |
| GPUDirect RDMA 目前依赖各 PCI 设备看到的物理地址相同，因此与做非 1:1 翻译的 IOMMU 不兼容 | 官方文档 | https://docs.nvidia.com/cuda/gpudirect-rdma/index.html（L208-208，sha256 531cb3db0908） | 2026-11-30 | 支持 | 逐字：「This makes it incompatible with IOMMUs performing any form of translation other than 1:1」；版本：CUDA GPUDirect RDMA 13.5 文档（页眉标注）；核对者判「部分」，论断已按其建议改写，改写后的句子由本表登记者核对 |
| 路径上只有 PCIe switch 时，原文列为三种路径情形中的第一种，称其最优、性能最好 | 官方文档 | https://docs.nvidia.com/cuda/gpudirect-rdma/index.html（L200-200，sha256 531cb3db0908） | 2026-11-30 | 支持 | 逐字：「The first situation, where there are only PCIe switches on the path, is optimal and yields the best performance.」；版本：CUDA GPUDirect RDMA 13.5 文档（页眉标注） |
| VFIO 是与 IOMMU、设备无关的框架，在 IOMMU 保护的安全环境中向用户态暴露设备直接访问 | 官方文档 | https://docs.kernel.org/driver-api/vfio.html（L70-72，sha256 c930f469e42a） | 2026-11-30 | 支持 | 逐字：「agnostic framework for exposing direct device access to userspace, in」；版本：Linux 内核文档站，页眉标注 7.4.0-rc5 |
| 原文举例：多功能 PCI 设备的功能之间可能有后门，不具备 PCI-ACS 能力的桥可能允许不经 IOMMU 的重定向，从而降低隔离粒度 | 官方文档 | https://docs.kernel.org/driver-api/vfio.html（L112-114，sha256 c930f469e42a） | 2026-11-30 | 支持 | 逐字：「between functions to a non-PCI-ACS (Access Control Services) capable」；版本：Linux 内核文档站，页眉标注 7.4.0-rc5 |
| IOMMU API 支持「IOMMU group」概念：group 是能与系统中其他设备隔离的一组设备，是 VFIO 的所有权单位 | 官方文档 | https://docs.kernel.org/driver-api/vfio.html（L121-123，sha256 c930f469e42a） | 2026-11-30 | 支持 | 逐字：「a set of devices which is isolatable from all other devices in the」；版本：Linux 内核文档站，页眉标注 7.4.0-rc5 |
| 组内有多个设备时，每个设备都需绑定到 VFIO 驱动，组上的 VFIO 操作才被允许；原文括注：没有 VFIO 驱动时，仅把设备从宿主驱动解绑也足以让 group 可用，但该设备本身不可用 | 官方文档 | https://docs.kernel.org/driver-api/vfio.html（L142-143，sha256 c930f469e42a） | 2026-11-30 | 支持 | 逐字：「If the IOMMU group contains multiple devices, each will need to」；版本：Linux 内核文档站，页眉标注 7.4.0-rc5；核对者判「部分」，论断已按其建议改写，改写后的句子由本表登记者核对 |
| 原文说 vfio device cdev 访问仍受 IOMMU group 语义约束，同一 group 只能有一个 DMA owner | 官方文档 | https://docs.kernel.org/driver-api/vfio.html（L289-290，sha256 c930f469e42a） | 2026-11-30 | 支持 | 逐字：「vfio device cdev access is still bound by IOMMU group semantics, ie. there」；版本：Linux 内核文档站，页眉标注 7.4.0-rc5 |
| ATS 是每个设备的属性；若 VMM 在 ACPI/DT 中把某设备描述为支持 ATS，应设置相应的 idr（原文语境为 SMMUv3 的 iommu_hw_info） | 官方文档 | https://docs.kernel.org/userspace-api/iommufd.html（L955-956，sha256 e26a64bdd192） | 2026-11-30 | 支持 | 逐字：「ATS is a per-device property. If the VMM describes any devices as ATS」；版本：Linux 内核文档站，页眉标注 7.4.0-rc5 |
| IOMMU_HW_CAP_PCI_ATS_NOT_SUPPORTED 表示 ATS 不被支持，或在该设备上不能使用；该位缺省则意味着 ATS 可能被启用 | 官方文档 | https://docs.kernel.org/userspace-api/iommufd.html（L1043-1046，sha256 e26a64bdd192） | 2026-11-30 | 支持 | 逐字：「ATS is not supported or cannot be used」；版本：Linux 内核文档站，页眉标注 7.4.0-rc5 |
| 若启用了 ATS，设备 TLB 会被自动失效（原文位于 Intel VT-d 阶段 1 缓存失效数据的描述中） | 官方文档 | https://docs.kernel.org/userspace-api/iommufd.html（L1229，sha256 e26a64bdd192） | 2026-11-30 | 支持 | 逐字：「The device TLB will be invalidated automatically if ATS is enabled.」；版本：Linux 内核文档站，页眉标注 7.4.0-rc5；页面不用（第二轮改写后删去 VT-d 缓存失效一句） |
| 原文在「Linux bare-metal IOMMU and PCIe peer-to-peer」节说：IOMMU 可以翻译并限制 PCIe 设备使用的 DMA 地址，有益于隔离和虚拟机 | 官方文档 | https://docs.nvidia.com/deeplearning/nccl/user-guide/docs/troubleshooting/gpu_troubleshooting.html（L644，sha256 a5cdbc9f3794） | 2026-11-30 | 支持 | 逐字：「An IOMMU is an I/O memory management unit. It can translate and restrict DMA」；版本：NCCL 2.32.3 文档（页眉标注） |
| 原文在同一节说：在 Linux 裸机系统上，CUDA 与 NVIDIA 驱动栈不支持开着 IOMMU 的 PCIe 点对点内存传输 | 官方文档 | https://docs.nvidia.com/deeplearning/nccl/user-guide/docs/troubleshooting/gpu_troubleshooting.html（L647，sha256 a5cdbc9f3794） | 2026-11-30 | 支持 | 逐字：「do not support IOMMU-enabled PCIe peer-to-peer memory transfer. [The CUDA」；版本：NCCL 2.32.3 文档（页眉标注） |
| ACS 之所以把点对点流量引回根复合体，是为了让它经过根复合体一侧的 IOMMU 检查 | 官方文档（合并） | NCCL 排障页 ACS 节（见上，原文：IO 虚拟化会把点对点流量重定向到根复合体）；内核 VFIO 页（见上，原文：不具备 ACS 能力的桥可能允许不经 IOMMU 的重定向）；内核 p2pdma 页（见上，原文：经过 switch 时由 ACS 设置决定事务能否留在层级内） | 2026-11-30 | 不确定 | 由三处原文合并读出；没有一份文档直接写出这个因果，「为了让它经过 IOMMU」是我们的归纳。页面以「合起来读」卡片呈现，措辞用「似乎」，明示三处原文各写一半，页脚声明；S6 第二轮核对措辞与三处原文强度相符；该行本身不作为「支持」的论断 |

## 官方未述与口径

- PCIe 树里根复合体、交换芯片、端点的通用定义：所取六份文档里没有。NCCL 与内核文档用到这些词，但不下定义。页面里的一句话概括是通识，不是官方原话，页脚声明。
- NUMA 节点的定义：CUDA 文档没有；NCCL 环境变量页只在 PHB、SYS 的取值里使用这个词，不解释。页面不为它另给来源。
- IOMMU 为什么是安全地把设备暴露给用户态的前提：VFIO 页只写「IOMMU 保护的安全环境」，没有展开成一句因果。页面写到这一句为止。
- ATS 的机制：IOMMUFD 页只讲接口位，NCCL 排障页只说在虚拟机里要启用；它为何能提高性能、与 IOMMU 的翻译如何配合，所取文档没有写。页面只写这两处原文。
- VFIO 与 SR-IOV 的关系：未取到论述，页面不写。
- PCIe 规范本身：未取（需付费或登录）。ACS 控制位的细节、TLP 的路由规则以内核 p2pdma 页的概述为界。
- `lspci -vvv` 里 `SrcValid+` 的判据：NCCL 排障页有，已在 `gdr.md` 取证，本页不重复。
- 实测：本页没有任何性能数字，没有实测。
- 版本口径：NCCL 文档为 2.32.3 版面，其中环境变量的默认值随版本变，页面不写默认值；CUDA 文档为 GPUDirect RDMA 13.5 版面；内核文档站页眉 7.4.0-rc5，p2pdma 取自 master 分支，随内核演进可能变化。
- 取舍：N4 取证时多出一条「IBM POWER8 平台上仅经受支持的 PCIe switch 相连才能工作」，是平台专属说明，本页不用，未入表。
- 页面范围：本页只写「树上的位置」与「什么会让数据绕道」，不写 NCCL_NET_GDR_LEVEL 怎样设（见 `note-gdr`）、不写 SR-IOV 的 VF 怎样切（见 `note-sriov`）。
