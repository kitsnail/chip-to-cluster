# 设备侧看什么信号：GPU 的监控指标、错误码与节点问题检测

- 支撑页面：`note-device-observability`
- 取用日期：2026-12-01（本文件全部出处均为当日抓取，落盘在本地 scratch，不入库）
- 上游版本：Kubernetes 文档 v1.37（页面版本选择器当前版）；NVIDIA《Working with Xid Errors》《Analyzing Xid Errors with the Xid Catalog》两页页脚标 Last updated on Nov 20, 2026；DCGM《Health Monitoring》页脚标 Last updated 2026-11-12；DCGM《Fields and Watches》、DCGM Exporter 命令行参考、nvidia-smi 文档、node-problem-detector 的 README 与配置文件官方都没有版本标记（NPD 取 master 分支）
- 中心问题：一张卡出问题时，痕迹先落在哪一层、各要付什么代价才读得到，哪一条足以让人把卡摘掉、哪一条只够让人去看？
- 逻辑线：缺口链。枢纽：「坏掉的东西自己不会举手，而记录它的深浅正好相反——越靠近硬件的层越先出现、越碎、越需要一份目录才读得懂；越往上越接近判定，也越迟、越笼统」。节序按 issue 给的三层：指标 → 错误码 → 节点问题检测，之后专节回答 PCIe 链路错误落在哪一层，末尾一张「摘还是看」的分层总表。

本文件只作依据，不发布。页面论断变了，同一个 PR 里同步改这里。

## 问题

训练报错「某卡不响应」，读者分不出是驱动、硬件、温度还是 PCIe 链路。设备侧的观测分散在监控指标、内核日志、驱动错误码与节点问题检测器里，读者不知道各自说明什么，也不知道哪一条够格动手、哪一条只够去看一眼。issue 给定的一句话是本页的结论骨架：设备侧信号分三层，指标看趋势，错误码看事件，节点问题检测把它们汇成节点状态。

问题清单（S3 覆盖检查：每一问至少有一条「支持」的论断）：

1. 指标、错误码、节点问题各自的粒度与时效？——指标层是可按间隔重复取的字段样本（第 15、19、20、21、22、24、25 行），错误码层是驱动写进内核日志的离散事件（第 26、27、28、29 行），节点检测层按调用间隔检查、把问题分流成 Event 与 NodeCondition（第 1、2、3、5 行）。
2. 哪些信号提示「坏了要摘掉」，哪些只提示「需要看」？——三层各有一套分界词：指标的 warning 与 failure（第 13、14 行）、Xid 目录的 In-Operation 与 Investigatory 两列（第 32、33、34 行）、节点层的 Event 与 NodeCondition（第 1、2、3 行）；掉总线在三层都有专名（第 19、30、35 行）。
3. PCIe 链路与拓扑相关的错误，在哪一层出现？——在错误码层，形态是总线或 fabric 相关的 Xid 与 PCIe replay（第 18、30、36 行）；指标层把这两类挂进 PCIe 系统的失败条件（第 17、18、19 行）；节点层的默认规则只覆盖 `[Hardware Error]` 的 severity，没有 NVRM/Xid 规则（第 6、7 行）。

覆盖结果：三问都有「支持」的论断。

## 结论

1. 三层的粒度与时效方向相反，这正是它们不能互相替代的原因。指标层按可设的间隔重复采样、样本只留在主机内存（第 15、19、21、22、24、25 行）；错误码层不采样，它只在事件发生时由驱动往内核日志里写一行（第 26、27、28、29 行）；节点检测层按规则间隔去查，再按问题的永久与否分流成 Event 或 NodeCondition（第 1、2、3、5 行）。想连成趋势只能靠第一层，想拿到「是哪张卡的第几条」只能靠第二层。
2. 三层都写了「看」与「摘」的分界线，但各自用的词不同，读数前得先知道自己在哪一层。指标层是 warning（不阻止当前工作，但该查）与 failure（当前工作很可能受损，通常要终止作业）（第 13、14 行）；错误码层是 In-Operation（恢复或继续运行）与 Investigatory（进一步调查或上报）两列动作，动作再落成 RESET_GPU、RESTART_APP、CONTACT_SUPPORT 这样的键（第 32、33、34 行）；节点层是 Event 与 NodeCondition（第 1、2、3 行）。
3. 越靠近事件的层越贵，贵在读它之前要先付手续。要拿到全部 Xid 得先按 `NVRM: Xid` 去 grep，而第一条之前那行才写着卡的身份（第 27、28、29 行）；编号本身不解自明，得查目录、还要按优先级取第一条匹配规则（第 34、36 行）；消息里报的严重度与条件本身的严重度是两个字段（第 31 行）。
4. 指标层的每个读数都自带折扣，不能当判决用。字段清单只是元数据目录不是探测、样本缓存会丢、host engine 一退出就没了、Healthy 只表示没规则在保留数据里报事故（第 10、11、12、20、21 行）；当前 PCIe 代数与宽度在不使用时还会被降下来，得跟 Max 一起看（第 37、38、42 行）。
5. PCIe 链路错误不是拓扑问题，它落在错误码层。形态是总线或 fabric 相关的 Xid，以及 PCIe replay 计数（连续 4 次 replay 会滚转一次并重训链路）（第 18、30、36 行）；掉总线有专门的事件与返回码（第 30、35 行）。指标层把这两类挂成 PCIe 系统的失败条件（第 17、18、19 行）；节点层的默认配置没有 Xid 规则，只有 `[Hardware Error]` 的 severity 三条（第 6、7 行）。
6. 本页停在「这条信号足以让人动手」，摘与恢复的动作归 #72。

## 论断与出处

核对列取值见 ADR-0010：支持、部分、不确定、待核；留空等于没核对。第 N 行即表中第 N 条论断。

| 论断 | 类型 | 出处 | 取用日期 | 核对 | 范围与口径 |
| --- | --- | --- | --- | --- | --- |
| NPD 把让节点对 Pod 不可用的永久性问题报成 NodeCondition | 官方文档 | https://raw.githubusercontent.com/kubernetes/node-problem-detector/master/README.md | 2026-12-01 | 支持 | 逐字：「`NodeCondition`: Permanent problem that makes the node unavailable for pods should be reported as `NodeCondition`.」（L33）；NPD 取 master 分支 |
| NPD 把影响有限但仍有信息量的临时问题报成 Event | 官方文档 | https://raw.githubusercontent.com/kubernetes/node-problem-detector/master/README.md | 2026-12-01 | 支持 | 逐字：「`Event`: Temporary problem that has limited impact on pod but is informative should be reported as `Event`.」（L35） |
| NPD 的 Kubernetes exporter 把临时问题报成 Events、永久问题报成 Node Conditions | 官方文档 | https://raw.githubusercontent.com/kubernetes/node-problem-detector/master/README.md | 2026-12-01 | 支持 | 逐字：「temporary problems get reported as Events, and permanent problems get reported as Node Conditions」（L63） |
| NPD 的用途是让节点问题对上层可见，否则 Kubernetes 会继续往坏节点排 Pod | 官方文档 | https://raw.githubusercontent.com/kubernetes/node-problem-detector/master/README.md | 2026-12-01 | 支持 | 逐字：「Currently, these problems are invisible to the upstream layers in the cluster management」（L24） |
| NPD 的自定义插件按 invoke_interval 指定的间隔被调用 | 官方文档 | https://raw.githubusercontent.com/kubernetes/node-problem-detector/master/docs/custom_plugin_monitor.md | 2026-12-01 | 支持 | 逐字：「`invoke_interval`: Interval at which custom plugins will be invoked.」（L8）；规则级的值覆盖全局值（L16） |
| NPD 内置的 kmsg 规则里有三条按内核日志 `[Hardware Error]` 一行的 severity 匹配，fatal 那条报成 CperHardwareErrorFatal 条件 | 官方文档 | https://raw.githubusercontent.com/kubernetes/node-problem-detector/master/config/kernel-monitor.json | 2026-12-01 | 支持 | 逐字：「"pattern": ".*\\[Hardware Error\\]: event severity: fatal$"」（L95）；同页 corrected、recoverable 两行同构（L84、L89）；其余规则并非硬件错误（见下一行） |
| NPD 的内置 kernel-monitor 规则里没有匹配 NVRM 或 Xid 的规则 | 官方文档 | https://raw.githubusercontent.com/kubernetes/node-problem-detector/master/config/kernel-monitor.json | 2026-12-01 | 支持 | 否定论断；核对者与本人各对落盘原文 grep 一次，`NVRM`、`Xid`/`xid` 均 0 命中；摘录取文件头 `"plugin": "kmsg"`（L6） |
| Ready 为 Unknown，指控制面在过去 node-monitor-grace-period（默认 50 秒）内没听到该节点的消息 | 官方文档 | https://kubernetes.io/docs/reference/node/node-status/ | 2026-12-01 | 支持 | 逐字：「Unknown if the node controller has not heard from the node in the last node-monitor-grace-period (default is 50 seconds)」（L961）；Kubernetes 文档 v1.37 |
| Ready 保持 Unknown 或 False 超过 NodeMonitorGracePeriod（默认 50 秒）会打上 unreachable 或 not-ready taint | 官方文档 | https://kubernetes.io/docs/reference/node/node-status/ | 2026-12-01 | 支持 | 逐字：「remains Unknown or False for longer than the kube-controller-manager's NodeMonitorGracePeriod」（L989） |
| DCGM 健康模块用被动字段 watch 评估子系统健康，不跑专属负载 | 官方文档 | https://docs.nvidia.com/datacenter/dcgm/latest/learn/modules/health-monitoring.html | 2026-12-01 | 支持 | 逐字：「It uses passive field watches to assess」（L125） |
| 健康模块只解释已保留的字段样本，不加负载证明 GPU 能跑 | 官方文档 | https://docs.nvidia.com/datacenter/dcgm/latest/learn/modules/health-monitoring.html | 2026-12-01 | 支持 | 逐字：「The module interprets retained field samples; it does not apply load to prove」（L140） |
| Healthy 只表示没有启用的健康规则在保留数据里找到事故，不表示每个子系统都被看过 | 官方文档 | https://docs.nvidia.com/datacenter/dcgm/latest/learn/modules/health-monitoring.html | 2026-12-01 | 支持 | 逐字：「A Healthy result means that no enabled health rule found an incident in the retained data.」（L141） |
| DCGM 把 Warning 定义为不阻止当前工作完成、但该查且将来该处理 | 官方文档 | https://docs.nvidia.com/datacenter/dcgm/latest/learn/modules/health-monitoring.html | 2026-12-01 | 支持 | 逐字：「Warning - an issue has been detected that won’t prevent current work from completing」（L196） |
| DCGM 把 Failure 定义为关键问题、当前工作很可能受损或中断，通常意味着终止作业并做健康分析 | 官方文档 | https://docs.nvidia.com/datacenter/dcgm/latest/learn/modules/health-monitoring.html | 2026-12-01 | 支持 | 逐字：「Failure - a critical issue has been detected and the current work is likely compromised or interrupted.」（L198） |
| 后台健康检查是被动的，可以在作业运行期间一直开着 | 官方文档 | https://docs.nvidia.com/datacenter/dcgm/latest/learn/modules/health-monitoring.html | 2026-12-01 | 支持 | 逐字：「Background health checks are passive and can remain enabled while jobs」（L178） |
| DCGM 诊断跑主动测试，前提是硬件能从日常服务里摘出来 | 官方文档 | https://docs.nvidia.com/datacenter/dcgm/latest/learn/modules/health-monitoring.html | 2026-12-01 | 支持 | 逐字：「Diagnostics run active tests when the target hardware can be taken out of」（L150） |
| p 是健康检查里 PCIe watch 的开关字母 | 官方文档 | https://docs.nvidia.com/datacenter/dcgm/latest/learn/modules/health-monitoring.html | 2026-12-01 | 支持 | 逐字：「p - PCIe watches」（L205） |
| PCIe 系统有一条失败条件 DCGM_FR_PCI_REPLAY_RATE：上一分钟 replay 多于 8 次 | 官方文档 | https://docs.nvidia.com/datacenter/dcgm/latest/learn/modules/health-monitoring.html | 2026-12-01 | 支持 | 逐字：「There were more than 8 PCIe replays in the last minute.」（L264） |
| PCIe 系统下的 DCGM_FR_XID_ERROR 报的是与总线或 fabric 错误相关的 Xid | 官方文档 | https://docs.nvidia.com/datacenter/dcgm/latest/learn/modules/health-monitoring.html | 2026-12-01 | 支持 | 逐字：「One or more XIDs associated with bus or fabric errors were reported.」（L267） |
| GPU 掉总线被单列成失败条件 DCGM_FR_FALLEN_OFF_BUS | 官方文档 | https://docs.nvidia.com/datacenter/dcgm/latest/learn/modules/health-monitoring.html | 2026-12-01 | 支持 | 逐字：「A GPU has fallen off the bus.」（L241） |
| DCGM 的字段清单是元数据目录，不是硬件探测 | 官方文档 | https://docs.nvidia.com/datacenter/dcgm/latest/learn/core-services/fields-and-watches.html | 2026-12-01 | 支持 | 逐字：「It is a metadata catalogue, not a hardware probe.」（L155） |
| DCGM 的样本缓存在主机内存，受 watch 上限约束、会丢老样本，host engine 一退出就没了 | 官方文档 | https://docs.nvidia.com/datacenter/dcgm/latest/learn/core-services/fields-and-watches.html | 2026-12-01 | 支持 | 逐字：「The cache is held in host memory. It is bounded by watch limits, can discard」（L213） |
| DCGM 建议间隔按操作者能多快响应来定，不只看最快可接受值 | 官方文档 | https://docs.nvidia.com/datacenter/dcgm/latest/learn/core-services/fields-and-watches.html | 2026-12-01 | 支持 | 逐字：「Choose a cadence based on how quickly an operator can」（L206） |
| dcgm-exporter 在 /metrics 提供 Prometheus 指标，默认监听 :9400 | 官方文档 | https://docs.nvidia.com/datacenter/dcgm/latest/reference/command-line-reference/dcgm-exporter.html | 2026-12-01 | 支持 | 逐字：「metrics at /metrics. The default listener is :9400.」（L134） |
| dcgm-exporter 采哪些指标由一份三列 collector CSV 选定 | 官方文档 | https://docs.nvidia.com/datacenter/dcgm/latest/reference/command-line-reference/dcgm-exporter.html | 2026-12-01 | 支持 | 逐字：「Select a three-column collector CSV.」（L168） |
| dcgm-exporter 的 -c 设置默认采集间隔，默认 30000 毫秒 | 官方文档 | https://docs.nvidia.com/datacenter/dcgm/latest/reference/command-line-reference/dcgm-exporter.html | 2026-12-01 | 支持 | 逐字：「Set the default DCGM collection interval.」（L180）；30000 出自同页默认值列 |
| Linux 上 Xid 先写内核日志缓冲区，再按发行版进 journal 并落到 messages 或 syslog 这类文件 | 官方文档 | https://docs.nvidia.com/deploy/xid-errors/working-with-xid-errors.html | 2026-12-01 | 支持 | 逐字：「Under Linux, the Xid error messages are logged in the kernel log buffer」（L30）；该页 Last updated 2026-11-20 |
| 官方给的找全部 Xid 消息的办法是 grep「NVRM: Xid」 | 官方文档 | https://docs.nvidia.com/deploy/xid-errors/working-with-xid-errors.html | 2026-12-01 | 支持 | 逐字：「Grep for “NVRM: Xid” to find all the Xid messages.」（L31） |
| 日志里第一条 Xid 之前有一行写着该卡的 GPU GUID 与设备 ID | 官方文档 | https://docs.nvidia.com/deploy/xid-errors/working-with-xid-errors.html | 2026-12-01 | 支持 | 逐字：「The first Xid in the log file is preceded by a line that contains the GPU GUID and device IDs.」（L35） |
| Xid 行里 0000:03:00 是 PCI 总线设备功能 ID，14 是 Xid 标识符，其后是该 Xid 专有数据 | 官方文档 | https://docs.nvidia.com/deploy/xid-errors/working-with-xid-errors.html | 2026-12-01 | 支持 | 逐字：「“14” is the Xid error identifier.」（L41）；总线与功能 ID、专有数据两句在相邻行 |
| nvidia-bug-report.sh 收集内核日志与驱动自己的日志，输出用于报给 NVIDIA | 官方文档 | https://docs.nvidia.com/deploy/xid-errors/working-with-xid-errors.html | 2026-12-01 | 支持 | 逐字：「It collects debug logs and command outputs from the system, including kernel logs and logs collected by the NVIDIA driver itself.」（L48） |
| Xid 目录用 Xid 79 作示例，原文消息是 GPU 掉总线 | 官方文档 | https://docs.nvidia.com/deploy/xid-errors/analyzing-xid-catalog.html | 2026-12-01 | 支持 | 逐字：「NVRM: Xid (PCI:0000:5a:00): 79, GPU has fallen off the bus.」（L43）；Step 1 |
| 目录要求把 Reported Severity 与 Severity 分开看：前者是消息报出的严重度，后者是条件本身的严重度与影响 | 官方文档 | https://docs.nvidia.com/deploy/xid-errors/analyzing-xid-catalog.html | 2026-12-01 | 支持 | 逐字：「Review Reported Severity separately from Severity: the former describes severity reported in the message, while the latter describes the condition’s severity and impact.」（L49） |
| 目录给租户两列动作：In-Operation 用于恢复或继续运行，Investigatory 用于进一步调查或上报 | 官方文档 | https://docs.nvidia.com/deploy/xid-errors/analyzing-xid-catalog.html | 2026-12-01 | 支持 | 逐字：「The public catalog provides guidance for tenants through the Tenant In-Operation Action and Tenant Investigatory Action columns.」（L32） |
| 目录把动作写成 RESET_GPU、RESTART_APP、CONTACT_SUPPORT 这样的抽象键，定义在 Guidance Classes 表里 | 官方文档 | https://docs.nvidia.com/deploy/xid-errors/analyzing-xid-catalog.html | 2026-12-01 | 支持 | 逐字：「Action keys such as RESET_GPU, RESTART_APP, and CONTACT_SUPPORT are defined in the Guidance Classes worksheet.」（L59）；Step 4 |
| 同时出现多条 Xid 时按解析策略表的优先级取第一条满足条件的规则 | 官方文档 | https://docs.nvidia.com/deploy/xid-errors/analyzing-xid-catalog.html | 2026-12-01 | 支持 | 逐字：「Evaluate rules in Priority Order and use the first rule whose conditions are satisfied.」（L51）；Step 3 |
| nvidia-smi 返回码 15 表示 GPU 掉总线或已不可访问 | 官方文档 | https://docs.nvidia.com/deploy/nvidia-smi/index.html | 2026-12-01 | 支持 | 逐字：「Return code 15 - The GPU has fallen off the bus or has otherwise」（L544）；nvidia-smi 文档无版本标记 |
| 连续 4 次 replay 之后会发生一次 replay 计数 rollover，并导致重新训练链路 | 官方文档 | https://docs.nvidia.com/deploy/nvidia-smi/index.html | 2026-12-01 | 支持 | 逐字：「A replay number rollover occurs after 4 consecutive replays and results in retraining the link.」（L909 至 L911） |
| 当前 PCIe 代数与宽度在 GPU 不使用时可能被降下来 | 官方文档 | https://docs.nvidia.com/deploy/nvidia-smi/index.html | 2026-12-01 | 支持 | 逐字：「The current link generation and width. These may be reduced when the」（L889） |
| ECC 的 volatile 计数从上次驱动加载起算，aggregate 是终身计数 | 官方文档 | https://docs.nvidia.com/deploy/nvidia-smi/index.html | 2026-12-01 | 支持 | 逐字：「Aggregate error counts persist indefinitely and thus act as a lifetime counter.」（L1124） |
| Linux 上没有活跃客户端时，volatile 计数在每次运行计算程序时被重置 | 官方文档 | https://docs.nvidia.com/deploy/nvidia-smi/index.html | 2026-12-01 | 支持 | 逐字：「volatile counts are reset each time a compute app is」（L1131） |
| Max 报的是本 GPU 与这套系统配置能到的最大链路代数与宽度；GPU 支持的代数高于系统时，这一项报的是系统的代数 | 官方文档 | https://docs.nvidia.com/deploy/nvidia-smi/index.html | 2026-12-01 | 支持 | 逐字：「The maximum link generation and width possible with this GPU and system configuration.」（L891 至 L892） |
| 官方示例配置里全局 invoke_interval 写成 30s、单条规则写成 7s | 官方文档 | https://raw.githubusercontent.com/kubernetes/node-problem-detector/master/docs/custom_plugin_monitor.md | 2026-12-01 | 支持 | 逐字：「"invoke_interval": "30s"」（L29）；规则级那条 7s 在同一示例块的 L53 |
| problem daemon 是 NPD 的子守护进程，监控特定种类的节点问题并报给 NPD | 官方文档 | https://raw.githubusercontent.com/kubernetes/node-problem-detector/master/README.md | 2026-12-01 | 支持 | 逐字：「A problem daemon is a sub-daemon of node-problem-detector. It monitors specific」（L38-39） |
| 当前 problem daemon 作为 goroutine 跑在 NPD 的二进制里 | 官方文档 | https://raw.githubusercontent.com/kubernetes/node-problem-detector/master/README.md | 2026-12-01 | 支持 | 逐字：「Currently, a problem daemon is running as a goroutine in the node-problem-detector」（L43-44）；官方另写明将来会拆成不同容器 |
| `dcgmi health --fetch` 只确认启用了哪些检查、不评估健康；`--check` 才报总体严重度与每个受影响的实体与子系统 | 官方文档 | https://docs.nvidia.com/datacenter/dcgm/latest/learn/modules/health-monitoring.html | 2026-12-01 | 支持 | 逐字：「--fetch confirms what is enabled; it does not assess health. --check」（L166-167） |
| 有些 watch 要攒约 60 秒的样本，所以立刻做的第一次 check 可能没有意义 | 官方文档 | https://docs.nvidia.com/datacenter/dcgm/latest/learn/modules/health-monitoring.html | 2026-12-01 | 支持 | 逐字：「Some watches require approximately 60 seconds of samples, so an immediate first check may not be meaningful.」（L168-169） |
| 同页的示例输出里，PCIe replay 过量的报告是 Warning 级，不是 Failure | 官方文档 | https://docs.nvidia.com/datacenter/dcgm/latest/learn/modules/health-monitoring.html | 2026-12-01 | 支持 | 逐字：「PCIe system: Warning - Detected more than 8 PCIe」（L228）；整组健康也是 Warning，Failure 只出现在其后的章节标题 |
| 内置 kernel-monitor 规则除三条 `[Hardware Error]` 的 severity 规则外，还有 OOMKilling、TaskHung、KernelOops 等并非硬件错误的规则 | 官方文档 | https://raw.githubusercontent.com/kubernetes/node-problem-detector/master/config/kernel-monitor.json | 2026-12-01 | 支持 | 逐字：「"reason": "OOMKilling"」（L32；TaskHung L37、KernelOops L47）；另有 UnregisterNetDevice、Ext4Error、Ext4Warning、IOError、DockerHung |
| kubectl 可以查看节点状态与细节，命令是 kubectl describe node，输出每一段都有说明，Conditions 是其中一段 | 官方文档 | https://kubernetes.io/docs/reference/node/node-status/ | 2026-12-01 | 支持 | 逐字：「kubectl describe node <insert-node-name-here>」（L946）；「Each section of the output is described below.」（L947）、Node Condition 表头 L956 |

## 官方未述与口径

- 三层这个分法本身是本站的编排，issue 给定的一句话是骨架，官方没有把「指标 / 错误码 / 节点问题检测」并列成一组。层内每一条都是官方原话。
- 官方没给「哪条信号该摘、哪条只该看」的总表。三层的分界词都是原文（warning/failure、In-Operation/Investigatory、Event/NodeCondition），但把它们并成一条判断线是本站归纳。
- replay 过量这一条在 DCGM 的「Failure Conditions」表里，但同页示例输出把它报成 Warning 级；页面按示例判成「只看」，这处口径不一致照原文留着，不替官方调和。
- 门限基本官方不给：只有 PCIe replay 有一条写死的失败条件（一分钟多于 8 次），其余指标的门限属监控系统配置，页面不写。
- PCIe 链路错误出现在错误码层，是据「总线或 fabric 错误对应的 Xid」与 Xid 79 掉总线两处推出的层位；官方没有写「PCIe 链路错误属于第几层」。
- 「默认 NPD 规则里没有 Xid 规则」是对 master 分支那份配置文件的否定论断，会随上游增补而变，页面按取用日期写。
- 摘掉之后的动作（cordon、drain、GPU 复位、换卡）一律归 #72，本页只在需要时点到。
- nvidia-smi 文档与 DCGM 的《Fields and Watches》、Exporter 命令行参考都没有版本标记，页脚只写取用日期。
- 指标层的读数全部来自官方文档的字段与输出示例，本页没有实测；具体数字只有官方写死的三个（8 次 replay/分钟、4 次 rollover、30000 毫秒默认间隔）。
