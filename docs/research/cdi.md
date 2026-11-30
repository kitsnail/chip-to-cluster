# CDI：设备分到之后，运行时靠一份描述文件把设备放进容器

- 支撑页面：`note-cdi`
- 取用日期：2026-11-30
- 上游版本：CDI 规范 v1.1.0（仓库 tag v1.1.2）；Kubernetes v1.37；containerd v1.7.30 与 v2.2.0；NVIDIA GPU Operator 文档 latest 版面
- 中心问题：一件设备被分给 Pod 之后，运行时凭什么把它真正放进容器？
- 逻辑线：缺口链。枢纽是「分配只交出一个设备名」：名字要变成容器里的设备节点、挂载与环境变量，先得有一份按名字放的描述文件，再有把名字送进运行时的通道；运行时不认这条路时，才退回把节点、挂载、变量直接交过去。
- 来源：2026-11-30 按 ADR-0010 取证，全部是当日重新抓取的官方原文（10 份，落盘在本地 scratch，不入库）。S1 取证与 S3 语义核对由两个不同的子代理会话完成；S2 逐字校验由 `verify_sources.py` 完成，43 条全部通过；S3 逐条结论全部为「支持」。

## 问题

训练 Pod 的设备已经由 device plugin 或 DRA 选好，Allocate 却只把设备名（有时连名字都没有，只有节点和挂载）交给 kubelet。名字要变成容器里真能打开的 <code>/dev</code> 节点、要挂进去的库、要设的环境变量，靠的是运行时。每家厂商都给每种运行时各写一套注入规则，就会出现分配成功、容器里却空着的错位。这一页只回答运行时这一段：描述文件里写什么，名字怎样送达运行时，运行时不走这条路时还剩哪条路。

问题清单（S3 覆盖检查：每一问至少有一条「支持」的论断）：

1. 设备描述文件里有什么？——第 1 至 17 行。
2. 分配结果怎样交给运行时？——第 18 至 30 行。
3. 运行时不支持 CDI 时的回退路径？——第 31 至 41 行。

覆盖结果：三问都有「支持」的论断，无缺口。device plugin 的注册与 Allocate 流程不在本页（见 `note-device-plugin`），本页从 Allocate 的输出接起。

## 结论

1. CDI 文件是 JSON 或 YAML，顶层必填 `cdiVersion`（语义化版本）与 `kind`（`vendor.com/class` 形式），`devices` 至少一条，每条有 `name` 与可选的 `containerEdits`；`containerEdits` 能改 OCI spec 的 env、deviceNodes、mounts、hooks、additionalGids、intelRdt 与 netDevices。设备级编辑只在请求该设备时合并，容器级编辑在请求任一设备时合并（第 1 至 17 行）。
2. 设备以全限定名交给运行时：名字由厂商 ID、设备类与一个唯一名构成（第 26 行）；插件把它放进 `AllocateResponse` 的 `cdi_devices` 与 `annotations`（第 18、19 行），kubelet 把信息交给运行时（第 27 行），经 CRI 的 `CDI_devices` 字段送达（第 20 行）。运行时按名字在 CDI 目录里找到文件，用文件内容更新容器配置（第 22、23 行）。
3. 处理 CDI 名要求 kubelet 与 kube-apiserver 都开启 `DevicePluginCDIDevices` 门控（第 29 行）；该门控 v1.28 alpha、v1.29 beta、v1.31 GA，在 v1.37 已默认开启（第 30 行）。
4. 回退不靠 CDI：`ContainerAllocateResponse` 本身还能直接带 envs、mounts 与 devices（第 32 至 34 行）；CDI 是否启用是运行时的配置（containerd 1.7 默认关、2.2 默认开，第 35、36 行；CRI-O 默认开，第 24 行）；GPU Operator 可关掉 CDI，回到遗留的 NVIDIA Container Toolkit 栈（第 37 行），那条栈由 nvidia 容器运行时注入，需要 nvidia 运行时类（第 38、39 行）。
5. CDI 只负责让容器感知设备，资源管理明确留给编排器（第 31 行）；运行时对不存在的 kind 或设备应当报错（第 42、43 行）。

## 论断与出处

核对列取值见 ADR-0010；43 条全部为「支持」，页面只用这些行。「页面须带的限定」是核对者给的条件，页面引用时必须带上。

| 论断 | 类型 | 出处 | 取用日期 | 核对 | 范围与口径 |
| --- | --- | --- | --- | --- | --- |
| CDI 文件的 cdiVersion 为必填字符串，且必须符合语义化版本 2.0。 | 官方文档 | https://raw.githubusercontent.com/cncf-tags/container-device-interface/v1.1.2/SPEC.md | 2026-11-30 | 支持 | 逐字：「`cdiVersion` (string, REQUIRED) MUST be in [Semantic Version 2.0]」；版本或配置：CDI spec v1.1.0（仓库 tag v1.1.2）。位置 L197。 |
| kind 为必填字段，用作唯一标识设备厂商的标签。 | 官方文档 | https://raw.githubusercontent.com/cncf-tags/container-device-interface/v1.1.2/SPEC.md | 2026-11-30 | 支持 | 逐字：「`kind` (string, REQUIRED) field specifies a label which uniquely identifies the device vendor.」；版本或配置：CDI spec v1.1.0（仓库 tag v1.1.2）。位置 L201。 |
| kind 由前缀与名称两段组成，两段之间用斜杠分隔。 | 官方文档 | https://raw.githubusercontent.com/cncf-tags/container-device-interface/v1.1.2/SPEC.md | 2026-11-30 | 支持 | 逐字：「The `kind` label has two segments: a prefix and a name, separated by a slash (/).」；版本或配置：CDI spec v1.1.0（仓库 tag v1.1.2）。位置 L203。 |
| kind 的前缀必须是 DNS 子域，即一串以点分隔的 DNS 标签。 | 官方文档 | https://raw.githubusercontent.com/cncf-tags/container-device-interface/v1.1.2/SPEC.md | 2026-11-30 | 支持 | 逐字：「The prefix must be a DNS subdomain: a series of DNS labels separated by dots (.)」；版本或配置：CDI spec v1.1.0（仓库 tag v1.1.2）。位置 L205。页面须带的限定：前缀总长不超过 253 字符，且以斜杠结尾。 |
| CDI 文件要有效，devices 数组至少得有一条设备。 | 官方文档 | https://raw.githubusercontent.com/cncf-tags/container-device-interface/v1.1.2/SPEC.md | 2026-11-30 | 支持 | 逐字：「Note: For a CDI file to be valid, at least one entry must be specified in this array.」；版本或配置：CDI spec v1.1.0（仓库 tag v1.1.2）。位置 L215。 |
| 设备 name 须以字母或数字开头结尾，中间可含短横线、下划线等字符。 | 官方文档 | https://raw.githubusercontent.com/cncf-tags/container-device-interface/v1.1.2/SPEC.md | 2026-11-30 | 支持 | 逐字：「Beginning and ending with an alphanumeric character ([a-z0-9A-Z]) with dashes (-), underscores」；版本或配置：CDI spec v1.1.0（仓库 tag v1.1.2）。位置 L219。页面须带的限定：数字开头自 v0.5.0 起才支持。 |
| 设备级的 containerEdits 仅在该设备被请求时才合并进 OCI spec。 | 官方文档 | https://raw.githubusercontent.com/cncf-tags/container-device-interface/v1.1.2/SPEC.md | 2026-11-30 | 支持 | 逐字：「This field should only be merged in the OCI spec if the device has been requested by the container runtime user.」；版本或配置：CDI spec v1.1.0（仓库 tag v1.1.2）。位置 L222。页面须带的限定：原文用 should。 |
| 容器级的 containerEdits 在 devices 中任一设备被请求时就必须合并。 | 官方文档 | https://raw.githubusercontent.com/cncf-tags/container-device-interface/v1.1.2/SPEC.md | 2026-11-30 | 支持 | 逐字：「At the container level, where the edits MUST be made if any of the device defined」；版本或配置：CDI spec v1.1.0（仓库 tag v1.1.2）。位置 L231。 |
| containerEdits 目前可改 OCI spec 的 env、devices、mounts 与 hooks。 | 官方文档 | https://raw.githubusercontent.com/cncf-tags/container-device-interface/v1.1.2/SPEC.md | 2026-11-30 | 支持 | 逐字：「Currently, the following kinds of edits can be made to the OCI specification: `env`, `devices`, `mounts` and `hooks`.」；版本或配置：CDI spec v1.1.0（仓库 tag v1.1.2）。位置 L227。页面须带的限定：原文用 Currently，即「目前」只有这四类。 |
| deviceNodes 描述要挂进容器的设备节点。 | 官方文档 | https://raw.githubusercontent.com/cncf-tags/container-device-interface/v1.1.2/SPEC.md | 2026-11-30 | 支持 | 逐字：「describes the device nodes that should be mounted:」；版本或配置：CDI spec v1.1.0（仓库 tag v1.1.2）。位置 L236。页面须带的限定：原文用 should。 |
| netDevices 描述要从宿主机移进容器的网络接口。 | 官方文档 | https://raw.githubusercontent.com/cncf-tags/container-device-interface/v1.1.2/SPEC.md | 2026-11-30 | 支持 | 逐字：「This field contains network interfaces that should be moved」；版本或配置：CDI spec v1.1.0（仓库 tag v1.1.2）。位置 L182。页面须带的限定：摘录出自文件里的 YAML 示例注释，不是规范正文条文。 |
| additionalGids 列出要加到容器进程的附加组 ID。 | 官方文档 | https://raw.githubusercontent.com/cncf-tags/container-device-interface/v1.1.2/SPEC.md | 2026-11-30 | 支持 | 逐字：「A list of additional group IDs to add with the container process.」；版本或配置：CDI spec v1.1.0（仓库 tag v1.1.2）。位置 L267。 |
| intelRdt 描述容器的 Linux resctrl 设置。 | 官方文档 | https://raw.githubusercontent.com/cncf-tags/container-device-interface/v1.1.2/SPEC.md | 2026-11-30 | 支持 | 逐字：「describes the Linux [resctrl][resctrl] settings for the container (object, OPTIONAL).」；版本或配置：CDI spec v1.1.0（仓库 tag v1.1.2）。位置 L261。页面须带的限定：原文标 Added in v0.7.0。 |
| mounts 描述要挂进容器的挂载。 | 官方文档 | https://raw.githubusercontent.com/cncf-tags/container-device-interface/v1.1.2/SPEC.md | 2026-11-30 | 支持 | 逐字：「`mounts` (array of objects, OPTIONAL) describes the mounts that should be mounted:」；版本或配置：CDI spec v1.1.0（仓库 tag v1.1.2）。位置 L249。页面须带的限定：原文用 should。 |
| hooks 描述要运行的钩子。 | 官方文档 | https://raw.githubusercontent.com/cncf-tags/container-device-interface/v1.1.2/SPEC.md | 2026-11-30 | 支持 | 逐字：「`hooks` (array of objects, OPTIONAL) describes the hooks that should be ran:」；版本或配置：CDI spec v1.1.0（仓库 tag v1.1.2）。位置 L254。页面须带的限定：原文用 should。 |
| README 的完整示例在设备级 containerEdits 里用 deviceNodes 写明 hostPath、path、type、major、minor 等字段。 | 官方文档 | https://raw.githubusercontent.com/cncf-tags/container-device-interface/v1.1.2/README.md | 2026-11-30 | 支持 | 逐字：「{"hostPath": "/vendor/dev/card1", "path": "/dev/card1", "type": "c", "major": 25, "minor": 25,」；版本或配置：CDI spec v1.1.0（仓库 tag v1.1.2）。位置 L217。页面须带的限定：原文该处字段还有 fileMode、permissions、uid、gid 等，页面列字段要带「等」。 |
| schema 的顶层 required 把 cdiVersion 列为必填。 | 官方文档 | https://raw.githubusercontent.com/cncf-tags/container-device-interface/v1.1.2/schema/schema.json | 2026-11-30 | 支持 | 逐字：「"cdiVersion",」；版本或配置：CDI spec v1.1.0（仓库 tag v1.1.2）。位置 L48。 |
| 设备插件 AllocateResponse 的 ContainerAllocateResponse 里有 cdi_devices 字段，元素为带全限定名的 CDIDevice。 | 官方文档 | https://raw.githubusercontent.com/kubernetes/kubernetes/v1.37.0/staging/src/k8s.io/kubelet/pkg/apis/deviceplugin/v1beta1/api.proto | 2026-11-30 | 支持 | 逐字：「repeated CDIDevice cdi_devices = 5;」；版本或配置：Kubernetes v1.37。位置 L191。 |
| ContainerAllocateResponse 的 annotations 是要交给容器运行时的注解。 | 官方文档 | https://raw.githubusercontent.com/kubernetes/kubernetes/v1.37.0/staging/src/k8s.io/kubelet/pkg/apis/deviceplugin/v1beta1/api.proto | 2026-11-30 | 支持 | 逐字：「// Container annotations to pass to the container runtime」；版本或配置：Kubernetes v1.37。位置 L188。 |
| CRI 的 ContainerConfig 有 CDI_devices 字段，类型为 CDIDevice 列表。 | 官方文档 | https://raw.githubusercontent.com/kubernetes/kubernetes/v1.37.0/staging/src/k8s.io/cri-api/pkg/apis/runtime/v1/api.proto | 2026-11-30 | 支持 | 逐字：「repeated CDIDevice CDI_devices = 17;」；版本或配置：Kubernetes v1.37。位置 L1319。 |
| CDI README 说设备全限定名要用容器注解或 CRI 字段传给 CRI-O 与 containerd。 | 官方文档 | https://raw.githubusercontent.com/cncf-tags/container-device-interface/v1.1.2/README.md | 2026-11-30 | 支持 | 逐字：「or using container annotations or CRI fields for CRI-O and containerd」；版本或配置：CDI spec v1.1.0（仓库 tag v1.1.2）。位置 L64。页面须带的限定：原文只是两条途径之一，CLI 工具用命令行参数；此句仅限 CRI-O 与 containerd。 |
| 运行时须能按设备名找到对应 CDI 文件。 | 官方文档 | https://raw.githubusercontent.com/cncf-tags/container-device-interface/v1.1.2/README.md | 2026-11-30 | 支持 | 逐字：「The container runtime should be able to find the CDI file by the device name」；版本或配置：CDI spec v1.1.0（仓库 tag v1.1.2）。位置 L65。页面须带的限定：原文用 should。 |
| CDI 规范目录默认是 /etc/cdi 与 /var/run/cdi，但可随运行时配置而变。 | 官方文档 | https://raw.githubusercontent.com/cncf-tags/container-device-interface/v1.1.2/README.md | 2026-11-30 | 支持 | 逐字：「spec directory. The default directories are `/etc/cdi` and `/var/run/cdi`, but」；版本或配置：CDI spec v1.1.0（仓库 tag v1.1.2）。位置 L60。页面须带的限定：原文注明目录 may depend on your runtime configuration。 |
| CRI-O 默认开启 CDI，并默认配置上述两个目录。 | 官方文档 | https://raw.githubusercontent.com/cncf-tags/container-device-interface/v1.1.2/README.md | 2026-11-30 | 支持 | 逐字：「In CRI-O CDI support is enabled by default. It is configured with the default」；版本或配置：CDI spec v1.1.0（仓库 tag v1.1.2）。位置 L143。 |
| containerd 的 CRI 插件段需设 enable_cdi = true，并可用 cdi_spec_dirs 指定目录。 | 官方文档 | https://raw.githubusercontent.com/cncf-tags/container-device-interface/v1.1.2/README.md | 2026-11-30 | 支持 | 逐字：「enable_cdi = true」；版本或配置：CDI spec v1.1.0（仓库 tag v1.1.2）。位置 L164。页面须带的限定：原文两选项用 should be set，enable_cdi = true 出现在示例。 |
| 设备名由厂商 ID、设备类与一个在该厂商与设备类下唯一的名字构成。 | 官方文档 | https://raw.githubusercontent.com/cncf-tags/container-device-interface/v1.1.2/README.md | 2026-11-30 | 支持 | 逐字：「uniquely specified by a fully-qualified name that is constructed from a vendor」；版本或配置：CDI spec v1.1.0（仓库 tag v1.1.2）。位置 L14。 |
| kubelet 把 AllocateResponse 里的信息交给容器运行时。 | 官方文档 | https://kubernetes.io/docs/concepts/extend-kubernetes/compute-storage-net/device-plugins/ | 2026-11-30 | 支持 | 逐字：「runtime configurations for accessing the allocated devices. The kubelet passes this information」；版本或配置：Kubernetes v1.37。位置 L1047。 |
| AllocateResponse 的修改项里包含全限定 CDI 设备名，与设备节点、环境变量、挂载并列。 | 官方文档 | https://kubernetes.io/docs/concepts/extend-kubernetes/compute-storage-net/device-plugins/ | 2026-11-30 | 支持 | 逐字：「fully-qualified CDI device names」；版本或配置：Kubernetes v1.37。位置 L1056。页面须带的限定：原文并列项还包括 Annotations。 |
| 处理全限定 CDI 设备名要求 kubelet 与 kube-apiserver 都开启 DevicePluginCDIDevices 门控。 | 官方文档 | https://kubernetes.io/docs/concepts/extend-kubernetes/compute-storage-net/device-plugins/ | 2026-11-30 | 支持 | 逐字：「is enabled for both the kubelet and the kube-apiserver. This was added as an alpha feature in Kubernetes」；版本或配置：Kubernetes v1.37。位置 L1060。页面须带的限定：门控自 v1.31 GA，在 v1.37 默认开启，v1.37 上无需手动设置。 |
| 该门控自 v1.28 alpha，v1.29 beta，v1.31 GA。 | 官方文档 | https://kubernetes.io/docs/concepts/extend-kubernetes/compute-storage-net/device-plugins/ | 2026-11-30 | 支持 | 逐字：「v1.28, graduated to beta in v1.29 and to GA in v1.31.」；版本或配置：Kubernetes v1.37。位置 L1061。页面须带的限定：摘录起于句中，上下文是 This was added as an alpha feature。 |
| CDI 只负责让容器感知设备，资源管理明确留给编排器。 | 官方文档 | https://raw.githubusercontent.com/cncf-tags/container-device-interface/v1.1.2/README.md | 2026-11-30 | 支持 | 逐字：「CDI concerns itself only with enabling containers to be device aware. Areas like」；版本或配置：CDI spec v1.1.0（仓库 tag v1.1.2）。位置 L24。 |
| ContainerAllocateResponse 还有 envs 字段，可直接注入环境变量。 | 官方文档 | https://raw.githubusercontent.com/kubernetes/kubernetes/v1.37.0/staging/src/k8s.io/kubelet/pkg/apis/deviceplugin/v1beta1/api.proto | 2026-11-30 | 支持 | 逐字：「// List of environment variable to be set in the container to access one of more devices.」；版本或配置：Kubernetes v1.37。位置 L182。 |
| ContainerAllocateResponse 还有 mounts 字段，可直接挂载宿主路径。 | 官方文档 | https://raw.githubusercontent.com/kubernetes/kubernetes/v1.37.0/staging/src/k8s.io/kubelet/pkg/apis/deviceplugin/v1beta1/api.proto | 2026-11-30 | 支持 | 逐字：「// Mounts for the container.」；版本或配置：Kubernetes v1.37。位置 L184。 |
| ContainerAllocateResponse 还有 devices 字段，可直接注入设备节点。 | 官方文档 | https://raw.githubusercontent.com/kubernetes/kubernetes/v1.37.0/staging/src/k8s.io/kubelet/pkg/apis/deviceplugin/v1beta1/api.proto | 2026-11-30 | 支持 | 逐字：「// Devices for the container.」；版本或配置：Kubernetes v1.37。位置 L186。 |
| containerd v1.7.30 的 enable_cdi 默认值为 false。 | 官方文档 | https://raw.githubusercontent.com/containerd/containerd/v1.7.30/docs/cri/config.md | 2026-11-30 | 支持 | 逐字：「enable_cdi = false」；版本或配置：containerd v1.7.30。位置 L227。 |
| containerd v2.2.0 的 enable_cdi 默认值为 true。 | 官方文档 | https://raw.githubusercontent.com/containerd/containerd/v2.2.0/docs/cri/config.md | 2026-11-30 | 支持 | 逐字：「enable_cdi = true」；版本或配置：containerd v2.2.0。位置 L460。 |
| GPU Operator 可把 cluster policy 的 cdi.enabled 置 false，退回遗留 NVIDIA Container Toolkit 栈。 | 官方文档 | https://docs.nvidia.com/datacenter/cloud-native/gpu-operator/latest/cdi.html | 2026-11-30 | 支持 | 逐字：「disable CDI and use the legacy NVIDIA Container Toolkit stack instead with the following procedure:」；版本或配置：latest 版面。位置 L123。页面须带的限定：若节点用 CRI-O，程序还要求先临时关掉 GPU Operator validator；真正 patch 的是 cdi/enabled=false。 |
| GPU Operator 旧版本是经由启用了 CDI 的 nvidia 运行时类来使用 CDI 的。 | 官方文档 | https://docs.nvidia.com/datacenter/cloud-native/gpu-operator/latest/cdi.html | 2026-11-30 | 支持 | 逐字：「This differs from prior GPU Operator releases where CDI was used via a CDI-enabled nvidia runtime class.」；版本或配置：latest 版面。位置 L77。页面须带的限定：原文只说 prior GPU Operator releases，未给版本号。 |
| 旧版本里设备注入由 nvidia 容器运行时完成。 | 官方文档 | https://docs.nvidia.com/datacenter/cloud-native/gpu-operator/latest/cdi.html | 2026-11-30 | 支持 | 逐字：「In previous GPU Operator versions, device injection was handled by the nvidia container runtime.」；版本或配置：latest 版面。位置 L151。 |
| 启用 CDI 与 NRI 插件后不再需要 nvidia 运行时类。 | 官方文档 | https://docs.nvidia.com/datacenter/cloud-native/gpu-operator/latest/cdi.html | 2026-11-30 | 支持 | 逐字：「With CDI and the NRI Plugin enabled, the nvidia runtime class is no longer needed.」；版本或配置：latest 版面。位置 L151。页面须带的限定：NRI 在安装时启用则不建 runtime class，安装后启用则删除。 |
| 经 Device Plugin 分配 GPU 的标准负载，升级到 v25.10.0 或更新版本无需改配置。 | 官方文档 | https://docs.nvidia.com/datacenter/cloud-native/gpu-operator/latest/cdi.html | 2026-11-30 | 支持 | 逐字：「no configuration changes are required for standard workloads using GPU allocation through the Device Plugin.」；版本或配置：latest 版面。位置 L78。页面须带的限定：条件是自 v25.10.0 之前的版本升级，不是任意版本。 |
| 规范要求运行时在请求不存在的 kind 时报错。 | 官方文档 | https://raw.githubusercontent.com/cncf-tags/container-device-interface/v1.1.2/SPEC.md | 2026-11-30 | 支持 | 逐字：「Container runtimes should surface an error when a non-existent kind is requested.」；版本或配置：CDI spec v1.1.0（仓库 tag v1.1.2）。位置 L271。页面须带的限定：原文用 should。 |
| 规范要求运行时在请求不存在的设备时报错。 | 官方文档 | https://raw.githubusercontent.com/cncf-tags/container-device-interface/v1.1.2/SPEC.md | 2026-11-30 | 支持 | 逐字：「Container runtimes should surface this error when a non existent device is requested.」；版本或配置：CDI spec v1.1.0（仓库 tag v1.1.2）。位置 L273。页面须带的限定：原文用 should，上下文指 CDI 设备不存在。 |

## 官方未述与口径

- 普通 CRI 运行时若忽略 CDI 字段而容器照常创建，容器里实际呈现成什么样，官方没有写；页面不写「会空着」这类结果。
- containerd 文档没写 `enable_cdi = false` 时，收到带 CDI 设备名的请求是报错还是静默忽略；页面只写开关的默认值。
- kubelet 如何把 `ContainerAllocateResponse.cdi_devices` 映射成 CRI 的 `CDI_devices`，文档只有「passes this information」一句，没有映射细节。
- 规范没规定多个 `containerEdits` 之间、以及设备级与容器级编辑之间的合并顺序或冲突处理。
- GPU Operator 页面没有一句直接写「禁用 CDI 后必须设置 `runtimeClassName: nvidia`」；它写的是旧版本由 nvidia 容器运行时注入、启用 CDI 与 NRI 后 nvidia 运行时类不再需要，页面据此写成回退到遗留栈与 nvidia 运行时类，并在页脚标为反推。
- 版本口径：CDI 规范取 spec v1.1.0（仓库 tag v1.1.2），不用 main 版面；Kubernetes 取 v1.37（device plugin 页与 CRI、device plugin proto 同版本）；containerd 分别钉 v1.7.30 与 v2.2.0；GPU Operator 取 latest 版面，涉及的默认启用限定为 v25.10.0 起。
- 规范正文说设备级 `containerEdits` 为 OPTIONAL，而同一版仓库的 JSON schema 把它列进设备的 required；页面按规范正文写「可选」，不展开这处不一致。
- 字段清单按规范正文与 schema 的字段名写；`netDevices` 一条的摘录出自规范里的 YAML 示例注释，不当规范条文引用。
- 两级编辑的合并条件、以及「名字是唯一键」这层关系是规范原文，照写；「分配只交出一个名字」是本站对 AllocateResponse 的概括，官方原文把 CDI 名与设备节点、环境变量、挂载并列。
- 设备节点、挂载、环境变量三条直接注入的字段能脱离 CDI 使用，是它们与 CDI 名并列出现的直接含义；「这就是回退路径」是本站的归类。
- 页面不写资源管理与调度（留给 DRA、device plugin 页），不写 NRI 与 CDI 的分工（GPU Operator 页有，另页未立项）。
