# 节点或设备坏了之后：谁判定、动作分几档、谁让任务接着跑

- 支撑页面：`note-failure-recovery`
- 取用日期：2026-12-01（本文件全部出处均为当日抓取，落盘在本地 scratch，不入库）
- 上游版本：Kubernetes 文档 v1.37（页面版本选择器当前版）；PyTorch 文档 v2.15（文档站版本选择器）；NVSentinel 文档 Latest · v1.34.0（页面自标）
- 中心问题：一个节点的设备坏了之后，从有人判定它坏了、到任务在别的节点上接着跑，每一步由谁触发、由谁编排、哪一步非人工不可？
- 逻辑线：缺口链。枢纽：「自动化的每一步都停在『谁有资格改这个对象』的边界上——判定写进 Node 条件，改条件的却是控制器；隔离改的是可分配数与 taint，能挡新 Pod 却赶不走正在跑的；把在跑的搬走要靠 Eviction API 与 Job 控制器，还要 PDB 放行；最后『接着跑』只有训练脚本自己能做」。节序照这条链：谁判定 → 判定怎么变成调度决定 → 动作分几档、各挡到哪 → 摘除执行面 → 谁重建 → 谁续跑 → 人工卡在哪。

本文件只作依据，不发布。页面论断变了，同一个 PR 里同步改这里。

## 问题

训练跑在几十个节点上，一个节点坏了，整个任务通常要停。没有自动摘除与恢复，人工处理要花小时级，GPU 空转。读者知道 checkpoint 是哪回事，但不清楚从检测到隔离到恢复每一步由谁触发、谁编排。本页要把这条链上的执行者、判定权与影响范围逐个说清，并指出哪一步没有组件能替人做。

边界：信号归 `note-device-observability`；checkpoint 的存放与读写归 `note-dataset-checkpoint`；抢占导致的中断只引 `note-quota-preemption`；配置层静默降级归 `01-overview`。

问题清单（S3 覆盖检查：每一问至少有一条「支持」的论断）：

1. 健康检查由谁执行，结果如何变成调度决定？——判定写在 Node 的 `.status` 里，写的是 kubelet（第 1 行）；控制器把不可达的 Ready 置成 Unknown（第 5、6 行）并等 5 分钟才发第一个驱逐请求（第 7 行）；控制面按 condition 自动补上对应 taint（第 3、8、20 行）；调度器做决定时只看 taint、不看 condition（第 10、19 行）。设备那一层由设备插件报不健康，kubelet 只下调可分配数（第 54、55 行）。
2. 隔离的动作有哪些，各自的影响范围？——三种 effect 作用面不同：NoExecute 立即赶走不容忍的 Pod（第 11、15 行），带 tolerationSeconds 的只在时限内保持绑定（第 12 行），NoSchedule 只挡新 Pod（第 13 行），PreferNoSchedule 是软的、不保证（第 14 行）；`drain` 先标不可调度、再走 Eviction API（第 32、33 行），不加 `--ignore-daemonsets` 就不继续（第 34 行）；设备层只降可分配数、已分出去的 Pod 仍留在坏设备上（第 55、57 行）；节点已关机时靠 `out-of-service` 这条 taint 跳过优雅终止并立即 detach 卷（第 68、70、71 行）。
3. 从 checkpoint 恢复，编排的是哪个组件，哪些步骤仍要人工？——Pod 失败由 Job 控制器另起新 Pod（第 75 行），容器失败由 kubelet 在同一个 Pod 里重跑（第 76、86 行），而 Pod 本身永远不会被重新调度到别的节点（第 89 行）；torchrun 在 worker 失败时停掉全部 worker 再重生（第 93 行），agent 失败只算本地 worker 组失败、整个 job 失败还是换节点交给上层 job manager（第 94、95 行），存盘必须自己做（第 98 行）；checkpoint 的读也要应用自己调（第 101、102 行）。人工不可替代的部分：加 `out-of-service` 前先核实节点确实已关机（第 73 行）、`--force` 与 `--delete-emptydir-data` 各放开一段风险（第 36、37 行）。

覆盖结果：三问都有「支持」的论断。

## 结论

1. 判定和执行是两只手，中间隔着一层对象。kubelet 只负责把状态写进 `.status`（第 1 行）；把「不可达」变成「不再收 Pod」的是节点控制器：它置 Unknown（第 6 行）、等 5 分钟（第 7 行）、加 taint（第 8 行），调度器只看 taint（第 10、19 行）。所以「谁看见了」和「谁签字」不是同一个组件，页面按这个分工写每一步的触发者。
2. 动作按影响范围分档，档位写在 effect 上，不写在命令上。NoSchedule 只挡新 Pod、在跑的不动（第 13 行）；NoExecute 立刻赶人（第 11、15 行），配 tolerationSeconds 才是「宽限」而不是「豁免」（第 12 行）；系统给 not-ready 与 unreachable 自动加 300 秒（第 18 行）。挑档就是挑「谁被赶走」。
3. 设备那一层的自动动作比节点层轻一档：只下调可分配数（第 55 行），capacity 不变（第 56 行），已经分给坏设备的 Pod 仍算在它头上（第 57 行）。也就是说设备坏掉不会自动把那台机器上在跑的任务搬走，得靠节点层的动作或人。
4. 搬走在跑的 Pod 是 drain 的事：先标不可调度（第 32 行），再走 Eviction API（第 33 行），PDB 不放行就一直重试（第 47 行），预算写到零则节点永远 drain 不完（第 50 行）。几个标志各自放开一段：`--ignore-daemonsets` 跳过会被立刻重建的 DaemonSet Pod（第 30、34 行），`--force` 放开无控制器的 Pod（第 36 行），`--delete-emptydir-data` 放开 emptyDir 的本地数据（第 37 行），`--disable-eviction` 直接跳过 PDB 检查（第 38 行）。mirror pod 赶不掉（第 35 行），收工要 `uncordon`（第 31 行）。
5. 节点已经不在了要用另一档：`out-of-service` 这条 taint 由人手工加（第 68、74 行），加之前必须确认真的关机或断电（第 73 行），之后 Pod 被强删、卷立即 detach（第 70、71 行），两阶段里的第一阶段只处理不容忍的 Pod（第 72 行）。
6. 重建归控制器，续跑归脚本。Job 控制器在 Pod 失败时另起新 Pod（第 75 行），退避 10s/20s/40s、封顶十分钟（第 78 行），backoffLimit 默认 6（第 77 行），到限就把 Job 标失败并终止在跑的 Pod（第 79 行）；torchrun 失败时杀掉所有存活的 worker（第 98 行），所以每轮都得从 checkpoint 读回来，而读是应用自己的代码（第 101、102 行）。官方在这一点上把话说明白了：存多勤由作业能承受丢多少决定（第 98 行），弹性下 WORLD_SIZE 还会变（第 99 行）。
7. 整条链可以串起来，但那是另一个组件的事。NVSentinel 把检测接到 cordon（第 111、117 行）、drain（第 112 行）、维护 CR（第 113 行），执行交给外部 operator（第 118 行）、由 janitor 动手（第 114 行），还用熔断器防集群级事故时批量隔离（第 111 行）。它替掉的是「谁来串」，替不掉的是「档位选哪个、checkpoint 存不存」。

## 论断与出处

全表共 118 条，逐条（论断｜类型｜出处｜取用日期｜版本或配置｜原文文件｜原文摘录｜位置｜核对）见 `scratch/topics/failure-recovery/notes.md`（本地，不入库）。核对结果：107 条「支持」、11 条「部分」、0 条「不确定」；11 条「部分」先补摘录或收窄论断后复审，最终只剩第 107 行（`FileSystemWriter` 是文件 IO 的基础写实现）仍为「部分」，页面按基础实现写、不写排他。

出处 URL 汇总（页面页脚据此写，只用 https）：

- https://kubernetes.io/docs/reference/node/node-status/
- https://kubernetes.io/docs/concepts/architecture/nodes/
- https://kubernetes.io/docs/concepts/scheduling-eviction/taint-and-toleration/
- https://kubernetes.io/docs/reference/kubectl/generated/kubectl_cordon/
- https://kubernetes.io/docs/reference/kubectl/generated/kubectl_drain/
- https://kubernetes.io/docs/tasks/administer-cluster/safely-drain-node/
- https://kubernetes.io/docs/concepts/workloads/pods/disruptions/
- https://kubernetes.io/docs/tasks/run-application/configure-pdb/
- https://kubernetes.io/docs/concepts/extend-kubernetes/compute-storage-net/device-plugins/
- https://kubernetes.io/docs/concepts/scheduling-eviction/node-pressure-eviction/
- https://kubernetes.io/docs/concepts/cluster-administration/node-shutdown/
- https://kubernetes.io/docs/concepts/workloads/controllers/job/
- https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/
- https://docs.pytorch.org/docs/2.15/elastic/run.html
- https://docs.pytorch.org/docs/2.15/distributed.checkpoint.html
- https://docs.nvidia.com/nvsentinel/v1.34.0/getting-started/overview
- https://docs.nvidia.com/nvsentinel/v1.34.0/architecture/data-flow

## 官方未述与口径

- **drain 页正文没有 `static pod` 字样**（对落盘原文 grep `static pod` 与 `StaticPod` 均为 0），只写 mirror pod 无法经 API server 删除。页面因此写 mirror pod，不写静态 Pod。
- **v1.37 的 node-shutdown 页不给 `out-of-service` 的 taint 值**（全文只有 taint 名与 effect，grep `nodeshutdown` 为 0）。页面只写名与 effect，不写 `=nodeshutdown`。
- **torchrun 页不给 `max_restarts` 的默认值**，也没有标志参考节；只有示例把 `--max-restarts=3` 解释成「容忍 3 次失败」（第 100 行）。页面只写「受 max_restarts 限制」，不写默认值。
- **PDB 只管自愿中断**，非自愿中断拦不住、但计入预算（第 46 行）。所以「有 PDB 就安全」不成立，页面把这一条写在动作分档处。
- **设备侧没有「赶走在跑的」这个动作**：只有降可分配数与 capacity 不变（第 55、56 行）；「已分配的 Pod 不从计数里剔除」是否定论断，已对落盘原文 grep 复核（第 57 行）。
- **层级与「谁签字」这条线是本站归纳**。官方没有把条件、taint、drain、Job、checkpoint 并列成一条链，官方口吻散在各自页面里；串成一条链是这里的编排。
- **NVSentinel 是一家厂商的整套栈，不是 Kubernetes 核心**。它的组件名、CEL 规则与熔断器都是该文档自己的说法，换别家名字会变；页面用它回答「谁来串」，不当作标准。
- **零实测**。所有数字都来自官方：50 秒宽限、5 分钟等待、300 秒自动容忍、10s/20s/40s 与十分钟封顶、300 秒容器重启封顶与 10 分钟复位、backoffLimit 默认 6。本页没有跑过任何实验，也没有测量配置。
- **第 107 行判「部分」**：原文另有 HuggingFace 写实现，「内置只有一种写实现」不成立。页面按「基础写实现」写。
- 位置列是抓取当日快照的行号，上游改动后会偏；v1.37 与 v2.15 之外没有回测旧版。
