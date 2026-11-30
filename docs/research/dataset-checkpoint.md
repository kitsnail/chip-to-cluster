# 数据集读与 checkpoint 写：两条相反的 I/O 各把压力压到哪一层

- 支撑页面：note-dataset-checkpoint
- 取用日期：2026-11-30
- 上游版本：PyTorch 2.15 文档版面（`stable` 别名本次解析到 2.15）；Kubernetes v1.37；man-pages 6.19；Linux 内核文档与 Ceph 文档为滚动版面，无冻结版本标记
- 中心问题：数据集持续的小块读与 checkpoint 周期性的大块写，各自把压力压到存储链的哪一层？为什么这两条方向相反的路径不该按同一块卷规划？
- 逻辑线：缺口链接选型对比。枢纽是「压力落在哪一层」——读要把延迟藏起来（压力交给缓存、预读与并行），写要在每轮结束前把一大块搬走（压力交给带宽与容量）；两条方向相反，同一块卷上互相挤兑，于是分叉成「同卷还是分卷」的取舍。
- 来源：2026-11-30 按 ADR-0010 取证，14 份原文全部当日抓取并落盘在本地 `scratch/`（不入库）；S2 逐字校验 `tools/verify_sources.py` 通过（123 条）；S3 语义核对分两段由两个子代理新会话独立完成，123 条全部「支持」，0 部分、0 不确定。

## 问题

训练一边要持续读数据集（小块、高频、一旦供不上 GPU 就空等），一边要周期性写 checkpoint（大块、突发、写慢就拖长每轮）。这两条 I/O 方向相反，读者对它们各自把压力压到哪一层没有系统认识。本页要回答的是：压力分别落在哪、为什么不能按同一个卷规划、同卷与分卷各付什么代价。

问题清单（S3 覆盖检查：每一问至少有一条「支持」的论断）：

1. 数据集读取的访问模式与缓存如何影响 GPU 利用率？——第 1 至 46 行。
2. checkpoint 的写出频率与大小如何影响存储选型？——第 47 至 76 行。
3. 两者放同一个卷还是分开，有什么取舍？——第 77 至 135 行（内核回写/调度与 NFS/Ceph 网络层、访问模式与同卷用法）。

覆盖结果：三问都有「支持」的论断，无缺口。卷怎么交付、多个 Pod 怎么共享一卷属 `note-csi-shared-fs`，本页只链接不重讲；checkpoint 的恢复与自愈流程属 3.D3，本页不写。

## 结论

1. 读这一侧的压力不落在「更快读」上，落在「把延迟藏起来」的能力上。DataLoader 默认在主进程同步加载，主训练进程必须等数据到位才能继续（第 1 行）；官方给的出路是用独立 worker 子进程异步加载、让加载与训练重叠（第 2、3 行），并按负载/CPU/GPU/数据位置调 worker 数（第 4 行），再配合固定内存让主机到 GPU 拷贝更快且异步（第 5、6 行）。到内核这一层，压力交给预读与缓存：预读让后续读命中缓存、不再阻塞磁盘（第 21、22 行），应用可用 `posix_fadvise` 的 SEQUENTIAL/NOREUSE/WILLNEED/DONTNEED 通告访问模式、预读或释放缓存（第 29 至 36 行）。分布式下若某设备批次较长，所有设备都等最慢的 worker，数据不均就变成 GPU 空等（第 8 行）。
2. 写这一侧的压力落在「一次搬走一大块」的量上。checkpoint 送出的是整份参数：官方推荐只存 state dict（第 50 行），`torch.save` 自 1.6.0 默认写未压缩 ZIP64、`data/` 每个 storage 一文件、本地头按 64 字节对齐（第 51、53、54 行），小张量会带出整块共享 storage（第 49 行）；分布式检查点每个 checkpoint 产出多个文件、至少每 rank 一个（第 58 行），是原地操作（第 59 行），异步保存要先在内存里拷出整份 state_dict 作「训练安全」的副本再另行写出（第 62、65 行），只有与计算重叠才有收益（第 66 行）。所以写是周期性的突发大块，压力是带宽、容量与单轮时长。
3. 两条路方向相反，同一块卷上互相挤兑，机制在两侧都成立。本地与内核侧：大量脏页到阈值会触发回写，写者自身被节流、流式写变慢（第 77 至 86 行）；块层调度器优先读、但要靠 `writes_starved` 防写被读无限饿死（第 87 至 94 行）。共享网络文件系统侧：NFS 的读写都走网络 RPC（第 115 行），客户端还会滞写应用写入、缓存文件属性（第 116、125 行）；Ceph 客户端直接向 OSD 发请求、读写都经 public 网络，OSD 还要代客户端复制、给同一网络加负载（第 126、132 行）。写入的突发会抬高读的延迟，读的抢占又会拖慢回写，两者在同一卷上抢的是同一条链路带宽与同一个页缓存池（页缓存是整机的，不随卷分开）。
4. 访问模式本身不替你把读写隔开。访问模式只参与 PVC 与 PV 的匹配、有时约束挂载位置，挂载后并不强制写保护（第 114 行）；RWO 也允许同一节点上的多个 Pod 读写（第 109 行）。同一个 Pod 里可以把一个卷用 `subPath` 分给多处不同用途（第 102 行），只读挂载不影响其他容器仍以读写方式挂同一卷（第 104 行）。也就是说「同卷分子目录」在集群里做得到，但分的只是路径，底下的带宽与缓存仍共用。
5. 取舍因此很直接：分卷（尤其换到不同后端）才把链路带宽与回写目标分开、也分开故障域，页缓存池仍是整机共用；代价是两份存储、两份容量规划与多一层申请。同卷省一份申请与容量，代价是读的延迟随写突发抖动、写也被读抢占。倾向是把 checkpoint 写到与数据集读路径不同的物理层（不同卷、最好不同后端），非共用不可时至少分目录/`subPath`、把写突发控制住。

## 论断与出处

下表由脚本从 `scratch/topics/dataset-checkpoint/notes.md` 的登记表转换生成（`#` 即登记表行号，与 `tools/gen_s3_tables.py` 印出的核对编号一致），未手打。逐字摘录与原文文件留在登记表里（`scratch/` 不入库），本表用「范围与口径」列给出回查所需的文件与行号。核对列取值见 ADR-0010；123 条全部为「支持」，页面只用这些行。

| # | 论断 | 类型 | 出处 | 取用日期 | 核对 | 范围与口径 |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | DataLoader 默认 num_workers=0，此时数据加载同步、在主进程内完成，主训练进程必须等数据到位才能继续 | 官方文档 | https://pytorch.org/tutorials/recipes/recipes/tuning_guide.html | 2026-11-30 | 支持 | PyTorch 教程 stable 版面，2026-11-30 抓取；位置 L334-337（pytorch-tuning-guide.txt） |
| 2 | DataLoader 借助独立的 worker 子进程做异步数据加载与增强 | 官方文档 | https://pytorch.org/tutorials/recipes/recipes/tuning_guide.html | 2026-11-30 | 支持 | PyTorch 教程 stable 版面，2026-11-30 抓取；位置 L332-334（pytorch-tuning-guide.txt） |
| 3 | 设 num_workers > 0 可让数据加载与训练重叠进行 | 官方文档 | https://pytorch.org/tutorials/recipes/recipes/tuning_guide.html | 2026-11-30 | 支持 | PyTorch 教程 stable 版面，2026-11-30 抓取；位置 L338-339（pytorch-tuning-guide.txt） |
| 4 | num_workers 该按工作负载、CPU、GPU 与训练数据所在位置来调 | 官方文档 | https://pytorch.org/tutorials/recipes/recipes/tuning_guide.html | 2026-11-30 | 支持 | PyTorch 教程 stable 版面，2026-11-30 抓取；位置 L339-340（pytorch-tuning-guide.txt） |
| 5 | DataLoader 有 pin_memory 参数，默认 False | 官方文档 | https://pytorch.org/tutorials/recipes/recipes/tuning_guide.html | 2026-11-30 | 支持 | PyTorch 教程 stable 版面，2026-11-30 抓取；位置 L341（pytorch-tuning-guide.txt） |
| 6 | 用 GPU 时应设 pin_memory=True，让 DataLoader 使用固定内存，从而把主机到 GPU 的拷贝变得更快且异步 | 官方文档 | https://pytorch.org/tutorials/recipes/recipes/tuning_guide.html | 2026-11-30 | 支持 | PyTorch 教程 stable 版面，2026-11-30 抓取；位置 L342-344（pytorch-tuning-guide.txt） |
| 7 | 应避免不必要的同步，让 CPU 尽量跑在加速器前面，使加速器的工作队列里积压足够多的操作 | 官方文档 | https://pytorch.org/tutorials/recipes/recipes/tuning_guide.html | 2026-11-30 | 支持 | PyTorch 教程 stable 版面，2026-11-30 抓取；位置 L518-520（pytorch-tuning-guide.txt） |
| 8 | 分布式下若某设备拿到的批次比其余设备长，所有设备都会等最后完成的那个 worker，即数据不均会让设备空等 | 官方文档 | https://pytorch.org/tutorials/recipes/recipes/tuning_guide.html | 2026-11-30 | 支持 | PyTorch 教程 stable 版面，2026-11-30 抓取；位置 L620-624（pytorch-tuning-guide.txt） |
| 9 | readahead 系统调用的作用是把文件数据预读进页缓存 | 官方文档 | https://man7.org/linux/man-pages/man2/readahead.2.html | 2026-11-30 | 支持 | man-pages 6.19，2026-11-30 抓取；位置 L12（kernel-readahead-man.txt） |
| 10 | 预读的目的是让之后对同一文件的读命中缓存、不再阻塞在磁盘 I/O 上，前提是预读发起得够早且期间缓存页没被系统其他活动刷掉 | 官方文档 | https://man7.org/linux/man-pages/man2/readahead.2.html | 2026-11-30 | 支持 | man-pages 6.19，2026-11-30 抓取；位置 L21-25（kernel-readahead-man.txt） |
| 11 | 调用参数由一个文件描述符、一个起始偏移与一个字节数构成 | 官方文档 | https://man7.org/linux/man-pages/man2/readahead.2.html | 2026-11-30 | 支持 | man-pages 6.19，2026-11-30 抓取；位置 L26-29（kernel-readahead-man.txt） |
| 12 | I/O 以整页为单位进行：偏移向下取整到页边界，字节数读到不小于 offset+count 的下一个页边界 | 官方文档 | https://man7.org/linux/man-pages/man2/readahead.2.html | 2026-11-30 | 支持 | man-pages 6.19，2026-11-30 抓取；位置 L29-31（kernel-readahead-man.txt） |
| 13 | readahead 不会读过文件末尾 | 官方文档 | https://man7.org/linux/man-pages/man2/readahead.2.html | 2026-11-30 | 支持 | man-pages 6.19，2026-11-30 抓取；位置 L32（kernel-readahead-man.txt） |
| 14 | 调用不会改变该文件描述符所指打开文件描述的当前文件偏移 | 官方文档 | https://man7.org/linux/man-pages/man2/readahead.2.html | 2026-11-30 | 支持 | man-pages 6.19，2026-11-30 抓取；位置 L32-34（kernel-readahead-man.txt） |
| 15 | readahead 试图把读调度到后台并立即返回 | 官方文档 | https://man7.org/linux/man-pages/man2/readahead.2.html | 2026-11-30 | 支持 | man-pages 6.19，2026-11-30 抓取；位置 L56-57（kernel-readahead-man.txt） |
| 16 | 但它读取定位所需文件系统元数据时仍可能阻塞，ext[234] 大文件的间接块场景会让调用看起来一直阻塞到数据读完 | 官方文档 | https://man7.org/linux/man-pages/man2/readahead.2.html | 2026-11-30 | 支持 | man-pages 6.19，2026-11-30 抓取；位置 L57-61（kernel-readahead-man.txt） |
| 17 | 应用可以调用 posix_fadvise 向内核预告今后将以某种特定模式访问文件数据，好让内核做相应优化 | 官方文档 | https://man7.org/linux/man-pages/man2/posix_fadvise.2.html | 2026-11-30 | 支持 | man-pages 6.19，2026-11-30 抓取；位置 L23-25（kernel-fadvise-man.txt） |
| 18 | 这些建议对内核没有约束力，只是应用一侧的预期 | 官方文档 | https://man7.org/linux/man-pages/man2/posix_fadvise.2.html | 2026-11-30 | 支持 | man-pages 6.19，2026-11-30 抓取；位置 L28-30（kernel-fadvise-man.txt） |
| 19 | POSIX_FADV_SEQUENTIAL 表示应用预期顺序访问指定数据，即先读低偏移再读高偏移 | 官方文档 | https://man7.org/linux/man-pages/man2/posix_fadvise.2.html | 2026-11-30 | 支持 | man-pages 6.19，2026-11-30 抓取；位置 L37-38（kernel-fadvise-man.txt） |
| 20 | POSIX_FADV_NOREUSE 表示指定数据只会被访问一次 | 官方文档 | https://man7.org/linux/man-pages/man2/posix_fadvise.2.html | 2026-11-30 | 支持 | man-pages 6.19，2026-11-30 抓取；位置 L41-42（kernel-fadvise-man.txt） |
| 21 | 自 Linux 6.3 起 POSIX_FADV_NOREUSE 才生效，让页替换算法可以忽略被该标志标记的映射页缓存，例如在流式读取大文件时有用（此前从 2.6.18 到 6.2 该标志是空操作） | 官方文档 | https://man7.org/linux/man-pages/man2/posix_fadvise.2.html | 2026-11-30 | 支持 | man-pages 6.19，2026-11-30 抓取；位置 L46-49（kernel-fadvise-man.txt） |
| 22 | POSIX_FADV_WILLNEED 表示数据即将被访问，会发起一次非阻塞读把指定区间读进页缓存，读取量可随虚拟内存负载被内核缩减，几兆字节通常能全部满足、再多很少有用 | 官方文档 | https://man7.org/linux/man-pages/man2/posix_fadvise.2.html | 2026-11-30 | 支持 | man-pages 6.19，2026-11-30 抓取；位置 L52-56（kernel-fadvise-man.txt） |
| 23 | POSIX_FADV_DONTNEED 表示数据近期不再被访问，会尝试释放该区间的缓存页；应用可周期性地让内核释放已用过的缓存数据，以免更有用的缓存页被挤掉 | 官方文档 | https://man7.org/linux/man-pages/man2/posix_fadvise.2.html | 2026-11-30 | 支持 | man-pages 6.19，2026-11-30 抓取；位置 L59-64（kernel-fadvise-man.txt） |
| 24 | 丢弃部分页（非页对齐）的请求会被忽略；若应用确实希望数据可被丢弃，offset 与 size 必须按页对齐 | 官方文档 | https://man7.org/linux/man-pages/man2/posix_fadvise.2.html | 2026-11-30 | 支持 | man-pages 6.19，2026-11-30 抓取；位置 L65-68（kernel-fadvise-man.txt） |
| 25 | CephFS 的缓存用于降低元数据访问延迟，并让客户端能安全（一致地）修改元数据状态 | 官方文档 | https://docs.ceph.com/en/latest/cephfs/cache-configuration/ | 2026-11-30 | 支持 | Ceph 文档 latest 版面，2026-11-30 抓取；位置 L81-83（cephfs-cache-config.txt） |
| 26 | MDS 发放 capability 与目录项租约，指明客户端可缓存什么状态、可执行哪些操作（如写文件） | 官方文档 | https://docs.ceph.com/en/latest/cephfs/cache-configuration/ | 2026-11-30 | 支持 | Ceph 文档 latest 版面，2026-11-30 抓取；位置 L83-84（cephfs-cache-config.txt） |
| 27 | MDS 缓存大小不是硬上限；MDS 始终允许客户端 lookup 新元数据并载入缓存，以避免客户端请求死锁 | 官方文档 | https://docs.ceph.com/en/latest/cephfs/cache-configuration/ | 2026-11-30 | 支持 | Ceph 文档 latest 版面，2026-11-30 抓取；位置 L86-90（cephfs-cache-config.txt） |
| 28 | 缓存过大时 MDS 会回收客户端状态，使缓存项解绑、可被丢弃；且只有无客户端引用该元数据时才能丢弃 | 官方文档 | https://docs.ceph.com/en/latest/cephfs/cache-configuration/ | 2026-11-30 | 支持 | Ceph 文档 latest 版面，2026-11-30 抓取；位置 L91-93（cephfs-cache-config.txt） |
| 29 | 用 mds_cache_memory_limit 以字节数设置 MDS 缓存的目标内存上限，是限制 MDS 内存的主要可调项 | 官方文档 | https://docs.ceph.com/en/latest/cephfs/cache-configuration/ | 2026-11-30 | 支持 | Ceph 文档 latest 版面，2026-11-30 抓取；位置 L98-102（cephfs-cache-config.txt） |
| 30 | MDS 靠裁剪缓存中的未用元数据、回收客户端缓存中的项，力争把占用压在保留线（默认 95%）以下；客户端回收慢时 MDS 仍可能超出该上限 | 官方文档 | https://docs.ceph.com/en/latest/cephfs/cache-configuration/ | 2026-11-30 | 支持 | Ceph 文档 latest 版面，2026-11-30 抓取；位置 L102-106（cephfs-cache-config.txt） |
| 31 | 一旦动用缓存保留额，MDS 会持续回收客户端状态，直到缓存缩回、保留额恢复；(1 - 该值) 即开始回收客户端 caps 的缓存水位线 | 官方文档 | https://docs.ceph.com/en/latest/cephfs/cache-configuration/ | 2026-11-30 | 支持 | Ceph 文档 latest 版面，2026-11-30 抓取；位置 L118-122（cephfs-cache-config.txt） |
| 32 | 客户端释放状态过慢时，会报 “failing to respond to cache pressure” 或 MDS_HEALTH_CLIENT_RECALL 告警 | 官方文档 | https://docs.ceph.com/en/latest/cephfs/cache-configuration/ | 2026-11-30 | 支持 | Ceph 文档 latest 版面，2026-11-30 抓取；位置 L229-231（cephfs-cache-config.txt） |
| 33 | 客户端会话闲置、不使用其 capability 时，MDS 即便没有缓存压力也会开始回收该会话的状态 | 官方文档 | https://docs.ceph.com/en/latest/cephfs/cache-configuration/ | 2026-11-30 | 支持 | Ceph 文档 latest 版面，2026-11-30 抓取；位置 L307-313（cephfs-cache-config.txt） |
| 34 | MDS 限制单个客户端持有的 capability 上限（mds_max_caps_per_client，默认 1Mi），以免某些情况下恢复耗时过长；文档不建议设到 5M 以上，但某些工作负载下可能有用 | 官方文档 | https://docs.ceph.com/en/latest/cephfs/cache-configuration/ | 2026-11-30 | 支持 | Ceph 文档 latest 版面，2026-11-30 抓取；位置 L356-370（cephfs-cache-config.txt） |
| 35 | torch.save 保存张量时，storage 对象与张量元数据是分开写的 | 官方文档 | https://docs.pytorch.org/docs/2.15/notes/serialization.html | 2026-11-30 | 支持 | PyTorch 2.15 文档，2026-11-30 抓取；位置 L492-493（pytorch-serialization.txt） |
| 36 | 有些情况下保存当前 storage 对象没必要，并且会造出大得离谱的文件 | 官方文档 | https://docs.pytorch.org/docs/2.15/notes/serialization.html | 2026-11-30 | 支持 | PyTorch 2.15 文档，2026-11-30 抓取；位置 L497-499（pytorch-serialization.txt） |
| 37 | 保存张量小于其 storage 时，写出的是整块 storage：5 个元素的小张量带出共享 storage 的 999 个值 | 官方文档 | https://docs.pytorch.org/docs/2.15/notes/serialization.html | 2026-11-30 | 支持 | PyTorch 2.15 文档，2026-11-30 抓取；位置 L506-507（pytorch-serialization.txt） |
| 38 | 出于兼容性，官方推荐不直接保存 module，只保存它的 state dict | 官方文档 | https://docs.pytorch.org/docs/2.15/notes/serialization.html | 2026-11-30 | 支持 | PyTorch 2.15 文档，2026-11-30 抓取；位置 L542-544（pytorch-serialization.txt） |
| 39 | 自 PyTorch 1.6.0 起，torch.save 默认产出未压缩的 ZIP64 归档 | 官方文档 | https://docs.pytorch.org/docs/2.15/notes/serialization.html | 2026-11-30 | 支持 | PyTorch 2.15 文档，2026-11-30 抓取；位置 L577-578（pytorch-serialization.txt） |
| 40 | data.pkl 只放对象本身 pickle 的结果，排除其中包含的 Storage 对象 | 官方文档 | https://docs.pytorch.org/docs/2.15/notes/serialization.html | 2026-11-30 | 支持 | PyTorch 2.15 文档，2026-11-30 抓取；位置 L590-591（pytorch-serialization.txt） |
| 41 | 归档里的 data/ 目录放对象中所有 storage，每个 storage 是独立文件 | 官方文档 | https://docs.pytorch.org/docs/2.15/notes/serialization.html | 2026-11-30 | 支持 | PyTorch 2.15 文档，2026-11-30 抓取；位置 L593（pytorch-serialization.txt） |
| 42 | 保存时每个文件的本地文件头会填充到 64 字节的整数倍，使各文件偏移 64 字节对齐 | 官方文档 | https://docs.pytorch.org/docs/2.15/notes/serialization.html | 2026-11-30 | 支持 | PyTorch 2.15 文档，2026-11-30 抓取；位置 L595-597（pytorch-serialization.txt） |
| 43 | XLA 等设备上的张量按 numpy 数组 pickle，storage 不写出，此时归档里可能没有 data/ 目录 | 官方文档 | https://docs.pytorch.org/docs/2.15/notes/serialization.html | 2026-11-30 | 支持 | PyTorch 2.15 文档，2026-11-30 抓取；位置 L599-601（pytorch-serialization.txt） |
| 44 | skip_data 让 torch.save 留出数据字节的空位，数据之后再写入，实现两趟写 | 官方文档 | https://docs.pytorch.org/docs/2.15/notes/serialization.html | 2026-11-30 | 支持 | PyTorch 2.15 文档，2026-11-30 抓取；位置 L606-609（pytorch-serialization.txt） |
| 45 | DCP 支持从多个 rank 并行加载和保存模型 | 官方文档 | https://pytorch.org/docs/2.15/distributed.checkpoint.html | 2026-11-30 | 支持 | PyTorch 2.15 文档，2026-11-30 抓取；位置 L3832（pytorch-dcp.txt） |
| 46 | DCP 与 torch.save 的显著区别之一：每个 checkpoint 产出多个文件，至少每个 rank 一个 | 官方文档 | https://pytorch.org/docs/2.15/distributed.checkpoint.html | 2026-11-30 | 支持 | PyTorch 2.15 文档，2026-11-30 抓取；位置 L3835（pytorch-dcp.txt） |
| 47 | DCP 是原地操作：模型须先分配数据，DCP 直接使用那块存储 | 官方文档 | https://pytorch.org/docs/2.15/distributed.checkpoint.html | 2026-11-30 | 支持 | PyTorch 2.15 文档，2026-11-30 抓取；位置 L3836（pytorch-dcp.txt） |
| 48 | DCP 的 save 按 SPMD 方式让每个 rank 只保存本地分片，这是它与 torch.save 的区别 | 官方文档 | https://pytorch.org/docs/2.15/distributed.checkpoint.html | 2026-11-30 | 支持 | PyTorch 2.15 文档，2026-11-30 抓取；位置 L3935-3936（pytorch-dcp.txt） |
| 49 | save_state_dict 用集合通信在各 rank 之间协调写 | 官方文档 | https://pytorch.org/docs/2.15/distributed.checkpoint.html | 2026-11-30 | 支持 | PyTorch 2.15 文档，2026-11-30 抓取；位置 L3989（pytorch-dcp.txt） |
| 50 | async_save 是 save 的异步版本：先把 state_dict 卸到暂存存储（默认 CPU 内存），再在独立线程里执行保存 | 官方文档 | https://pytorch.org/docs/2.15/distributed.checkpoint.html | 2026-11-30 | 支持 | PyTorch 2.15 文档，2026-11-30 抓取；位置 L3996-3997（pytorch-dcp.txt） |
| 51 | async_save 可选择在独立线程还是独立进程中做 checkpoint | 官方文档 | https://pytorch.org/docs/2.15/distributed.checkpoint.html | 2026-11-30 | 支持 | PyTorch 2.15 文档，2026-11-30 抓取；位置 L4017（pytorch-dcp.txt） |
| 52 | async_save 返回一个持有保存所得 Metadata 的 future | 官方文档 | https://pytorch.org/docs/2.15/distributed.checkpoint.html | 2026-11-30 | 支持 | PyTorch 2.15 文档，2026-11-30 抓取；位置 L4030（pytorch-dcp.txt） |
| 53 | 暂存的目的就是造出对训练安全的副本：默认在 CPU 内存里拷贝整份 state_dict，使训练可继续而不危及正在序列化的数据 | 官方文档 | https://pytorch.org/docs/2.15/distributed.checkpoint.html | 2026-11-30 | 支持 | PyTorch 2.15 文档，2026-11-30 抓取；位置 L4125-4129（pytorch-dcp.txt） |
| 54 | 异步暂存在模型计算能与暂存操作重叠时性能最佳 | 官方文档 | https://pytorch.org/docs/2.15/distributed.checkpoint.html | 2026-11-30 | 支持 | PyTorch 2.15 文档，2026-11-30 抓取；位置 L4170-4171（pytorch-dcp.txt） |
| 55 | 分布式训练中参数与梯度本就分片在各训练进程上，且续训时可用的训练进程数会变，因此 checkpoint 本身是难题 | 官方文档 | https://pytorch.org/tutorials/recipes/distributed_checkpoint_recipe.html | 2026-11-30 | 支持 | PyTorch 教程 stable 版面，2026-11-30 抓取；位置 L312（pytorch-dcp-recipe.txt） |
| 56 | DCP 支持任意数量的 rank 并行保存，并在加载时跨不同集群拓扑重分片 | 官方文档 | https://pytorch.org/tutorials/recipes/distributed_checkpoint_recipe.html | 2026-11-30 | 支持 | PyTorch 教程 stable 版面，2026-11-30 抓取；位置 L316-317（pytorch-dcp-recipe.txt） |
| 57 | DCP 与 torch.save 的显著区别之一：每个 checkpoint 产出多个文件，且每个 rank 至少一个 | 官方文档 | https://pytorch.org/tutorials/recipes/distributed_checkpoint_recipe.html | 2026-11-30 | 支持 | PyTorch 教程 stable 版面，2026-11-30 抓取；位置 L322（pytorch-dcp-recipe.txt） |
| 58 | DCP 就地操作：模型先分配数据存储，DCP 直接复用该存储 | 官方文档 | https://pytorch.org/tutorials/recipes/distributed_checkpoint_recipe.html | 2026-11-30 | 支持 | PyTorch 教程 stable 版面，2026-11-30 抓取；位置 L323（pytorch-dcp-recipe.txt） |
| 59 | 保存时用常量给出一个 checkpoint 目录，作为 dcp.save 的 checkpoint_id | 官方文档 | https://pytorch.org/tutorials/recipes/distributed_checkpoint_recipe.html | 2026-11-30 | 支持 | PyTorch 教程 stable 版面，2026-11-30 抓取；位置 L341,L395（pytorch-dcp-recipe.txt） |
| 60 | 教程称检查 checkpoint 目录会看到与设备数相同的文件数，例如 8 个设备对应 8 个文件 | 官方文档 | https://pytorch.org/tutorials/recipes/distributed_checkpoint_recipe.html | 2026-11-30 | 支持 | PyTorch 教程 stable 版面，2026-11-30 抓取；位置 L406（pytorch-dcp-recipe.txt） |
| 61 | 可在与原保存相同或不同的 world size 下加载 | 官方文档 | https://pytorch.org/tutorials/recipes/distributed_checkpoint_recipe.html | 2026-11-30 | 支持 | PyTorch 教程 stable 版面，2026-11-30 抓取；位置 L408（pytorch-dcp-recipe.txt） |
| 62 | 加载复用的是 model state_dict 已预先分配的存储，传入的 state_dict 在加载期间被就地更新 | 官方文档 | https://pytorch.org/tutorials/recipes/distributed_checkpoint_recipe.html | 2026-11-30 | 支持 | PyTorch 教程 stable 版面，2026-11-30 抓取；位置 L412（pytorch-dcp-recipe.txt） |
| 63 | 默认按 SPMD 风格保存与加载；未初始化进程组时 DCP 推断为非分布式，全部在当前进程内完成 | 官方文档 | https://pytorch.org/tutorials/recipes/distributed_checkpoint_recipe.html | 2026-11-30 | 支持 | PyTorch 教程 stable 版面，2026-11-30 抓取；位置 L488-489（pytorch-dcp-recipe.txt） |
| 64 | DCP 保存的格式与 torch.save 生成的格式本质不同，作者记为一项尚未提到的缺点 | 官方文档 | https://pytorch.org/tutorials/recipes/distributed_checkpoint_recipe.html | 2026-11-30 | 支持 | PyTorch 教程 stable 版面，2026-11-30 抓取；位置 L521（pytorch-dcp-recipe.txt） |
| 65 | /proc/sys/vm 下的文件用于调优内核虚拟内存子系统以及把脏数据写回磁盘 | 官方文档 | https://docs.kernel.org/admin-guide/sysctl/vm.html | 2026-11-30 | 支持 | Linux 内核文档，滚动版面，2026-11-30 抓取；位置 L73-75（kernel-vm-sysctl.txt） |
| 66 | dirty_background_bytes 定义后台内核 flusher 线程开始回写的脏内存量 | 官方文档 | https://docs.kernel.org/admin-guide/sysctl/vm.html | 2026-11-30 | 支持 | Linux 内核文档，滚动版面，2026-11-30 抓取；位置 L186-188（kernel-vm-sysctl.txt） |
| 67 | dirty_background_ratio 以可用内存（含空闲页与可回收页）的百分比表示，达到该页数时后台 flusher 线程开始写出脏数据 | 官方文档 | https://docs.kernel.org/admin-guide/sysctl/vm.html | 2026-11-30 | 支持 | Linux 内核文档，滚动版面，2026-11-30 抓取；位置 L194-197（kernel-vm-sysctl.txt） |
| 68 | dirty_bytes 定义产生磁盘写的进程自身开始回写的脏内存量 | 官方文档 | https://docs.kernel.org/admin-guide/sysctl/vm.html | 2026-11-30 | 支持 | Linux 内核文档，滚动版面，2026-11-30 抓取；位置 L199-201（kernel-vm-sysctl.txt） |
| 69 | dirty_ratio 以可用内存（含空闲页与可回收页）的百分比表示，达到该页数时正在产生磁盘写的进程自身开始写出脏数据 | 官方文档 | https://docs.kernel.org/admin-guide/sysctl/vm.html | 2026-11-30 | 支持 | Linux 内核文档，滚动版面，2026-11-30 抓取；位置 L214-217（kernel-vm-sysctl.txt） |
| 70 | 在内存中已脏超过 dirty_expire_centisecs 间隔的数据，会在 flusher 线程下次唤醒时被写出 | 官方文档 | https://docs.kernel.org/admin-guide/sysctl/vm.html | 2026-11-30 | 支持 | Linux 内核文档，滚动版面，2026-11-30 抓取；位置 L212-213（kernel-vm-sysctl.txt） |
| 71 | 内核 flusher 线程会周期性唤醒并把旧数据写出到磁盘 | 官方文档 | https://docs.kernel.org/admin-guide/sysctl/vm.html | 2026-11-30 | 支持 | Linux 内核文档，滚动版面，2026-11-30 抓取；位置 L229-230（kernel-vm-sysctl.txt） |
| 72 | 该参数控制高内存是否计入脏写者的节流；默认为否，lowmem 耗尽时写者可能过早被节流、流式写会变得很慢 | 官方文档 | https://docs.kernel.org/admin-guide/sysctl/vm.html | 2026-11-30 | 支持 | Linux 内核文档，滚动版面，2026-11-30 抓取；位置 L297-302（kernel-vm-sysctl.txt） |
| 73 | 允许更多内存变脏可让写者写更多数据、更有效地刷到存储 | 官方文档 | https://docs.kernel.org/admin-guide/sysctl/vm.html | 2026-11-30 | 支持 | Linux 内核文档，滚动版面，2026-11-30 抓取；位置 L303-305（kernel-vm-sysctl.txt） |
| 74 | zone reclaim 会在 zone 填满时写出脏页，从而有效节流进程；但这会降低单个进程性能，因为它不能再拿全部系统内存缓冲向外写 | 官方文档 | https://docs.kernel.org/admin-guide/sysctl/vm.html | 2026-11-30 | 支持 | Linux 内核文档，滚动版面，2026-11-30 抓取；位置 L884-890（kernel-vm-sysctl.txt） |
| 75 | deadline 调度器的目标是为请求尽量保证一个起始服务时间，且主要关注读延迟，因此把该值做成可调参数 | 官方文档 | https://docs.kernel.org/block/deadline-iosched.html | 2026-11-30 | 支持 | Linux 内核文档，滚动版面，2026-11-30 抓取；位置 L67-69（kernel-deadline-sched.txt） |
| 76 | 读请求一进入调度器就被赋予一个过期时间，值为当前时间加 read_expire 毫秒 | 官方文档 | https://docs.kernel.org/block/deadline-iosched.html | 2026-11-30 | 支持 | Linux 内核文档，滚动版面，2026-11-30 抓取；位置 L69-71（kernel-deadline-sched.txt） |
| 77 | 写请求同样有对应的过期时间 write_expire | 官方文档 | https://docs.kernel.org/block/deadline-iosched.html | 2026-11-30 | 支持 | Linux 内核文档，滚动版面，2026-11-30 抓取；位置 L73（kernel-deadline-sched.txt） |
| 78 | 请求按读或写方向分成批，批内按扇区升序服务；为减少额外寻道，过期只在批与批之间检查 | 官方文档 | https://docs.kernel.org/block/deadline-iosched.html | 2026-11-30 | 支持 | Linux 内核文档，滚动版面，2026-11-30 抓取；位置 L75-77（kernel-deadline-sched.txt） |
| 79 | fifo_batch 控制每批允许的最大请求数 | 官方文档 | https://docs.kernel.org/block/deadline-iosched.html | 2026-11-30 | 支持 | Linux 内核文档，滚动版面，2026-11-30 抓取；位置 L77-78（kernel-deadline-sched.txt） |
| 80 | 该参数在单请求延迟与聚合吞吐之间取舍：低延迟优先时取小，取 1 即先来先服务；增大通常提升吞吐但会让延迟波动变大 | 官方文档 | https://docs.kernel.org/block/deadline-iosched.html | 2026-11-30 | 支持 | Linux 内核文档，滚动版面，2026-11-30 抓取；位置 L79-82（kernel-deadline-sched.txt） |
| 81 | 把请求从调度器队列搬到块设备派发队列时总是优先读，但也不希望写被无限期饿死 | 官方文档 | https://docs.kernel.org/block/deadline-iosched.html | 2026-11-30 | 支持 | Linux 内核文档，滚动版面，2026-11-30 抓取；位置 L84-86（kernel-deadline-sched.txt） |
| 82 | writes_starved 控制优先读多少次，达到该次数后按与读相同的标准派发一些写 | 官方文档 | https://docs.kernel.org/block/deadline-iosched.html | 2026-11-30 | 支持 | Linux 内核文档，滚动版面，2026-11-30 抓取；位置 L86-89（kernel-deadline-sched.txt） |
| 83 | 卷的用途之一是让同一 Pod 里两个不同容器共享一个文件系统 | 官方文档 | https://kubernetes.io/docs/concepts/storage/volumes/ | 2026-11-30 | 支持 | Kubernetes 文档 v1.37，2026-11-30 抓取；位置 L955（k8s-volumes.txt） |
| 84 | 同一 Pod 里多个容器需要共享文件时，搭建并访问一个共用的文件系统是有难度的 | 官方文档 | https://kubernetes.io/docs/concepts/storage/volumes/ | 2026-11-30 | 支持 | Kubernetes 文档 v1.37，2026-11-30 抓取；位置 L971-973（k8s-volumes.txt） |
| 85 | 临时卷的生命周期绑定在具体 Pod 上，持久卷则存在时间超过任一 Pod | 官方文档 | https://kubernetes.io/docs/concepts/storage/volumes/ | 2026-11-30 | 支持 | Kubernetes 文档 v1.37，2026-11-30 抓取；位置 L982-984（k8s-volumes.txt） |
| 86 | Pod 一旦不存在，Kubernetes 销毁临时卷，但不销毁持久卷 | 官方文档 | https://kubernetes.io/docs/concepts/storage/volumes/ | 2026-11-30 | 支持 | Kubernetes 文档 v1.37，2026-11-30 抓取；位置 L984-985（k8s-volumes.txt） |
| 87 | 用卷要在 .spec.volumes 里声明卷，再在容器的 .spec.containers[*].volumeMounts 里声明挂载点 | 官方文档 | https://kubernetes.io/docs/concepts/storage/volumes/ | 2026-11-30 | 支持 | Kubernetes 文档 v1.37，2026-11-30 抓取；位置 L991-992（k8s-volumes.txt） |
| 88 | Pod 内每个容器都必须各自单独指定要挂载的卷和位置 | 官方文档 | https://kubernetes.io/docs/concepts/storage/volumes/ | 2026-11-30 | 支持 | Kubernetes 文档 v1.37，2026-11-30 抓取；位置 L1000-1001（k8s-volumes.txt） |
| 89 | 引用外部位置的卷数据在 Pod 被移除后仍存在，且 hostPath、nfs 等类型可用于 Pod 或 PV | 官方文档 | https://kubernetes.io/docs/concepts/storage/volumes/ | 2026-11-30 | 支持 | Kubernetes 文档 v1.37，2026-11-30 抓取；位置 L1036-1037（k8s-volumes.txt） |
| 90 | 有时在一个 Pod 里把同一个卷共享给多处用途是有用的，用 subPath 指向卷内的子路径 | 官方文档 | https://kubernetes.io/docs/concepts/storage/volumes/ | 2026-11-30 | 支持 | Kubernetes 文档 v1.37，2026-11-30 抓取；位置 L1079-1081（k8s-volumes.txt） |
| 91 | 挂载传播可让容器挂载的卷对其所在 Pod 的其他容器、甚至同节点的其他 Pod 可见 | 官方文档 | https://kubernetes.io/docs/concepts/storage/volumes/ | 2026-11-30 | 支持 | Kubernetes 文档 v1.37，2026-11-30 抓取；位置 L1324-1325（k8s-volumes.txt） |
| 92 | 把挂载设为只读不影响卷本身，Pod 里的其他容器仍可以读写方式挂载同一个卷 | 官方文档 | https://kubernetes.io/docs/concepts/storage/volumes/ | 2026-11-30 | 支持 | Kubernetes 文档 v1.37，2026-11-30 抓取；位置 L1363-1365（k8s-volumes.txt） |
| 93 | PVC 是用户对存储的请求，可以请求特定的大小与访问模式 | 官方文档 | https://kubernetes.io/docs/concepts/storage/persistent-volumes/ | 2026-11-30 | 支持 | Kubernetes 文档 v1.37，2026-11-30 抓取；位置 L988-992（k8s-pv.txt） |
| 94 | 用 claim 作为卷时，支持多种访问模式的卷由用户指定想要的那一种 | 官方文档 | https://kubernetes.io/docs/concepts/storage/persistent-volumes/ | 2026-11-30 | 支持 | Kubernetes 文档 v1.37，2026-11-30 抓取；位置 L1041-1043（k8s-pv.txt） |
| 95 | PV 能怎么挂取决于存储提供方，每个 PV 的访问模式记录的是该 PV 自身的能力 | 官方文档 | https://kubernetes.io/docs/concepts/storage/persistent-volumes/ | 2026-11-30 | 支持 | Kubernetes 文档 v1.37，2026-11-30 抓取；位置 L1428-1431（k8s-pv.txt） |
| 96 | RWO 指卷可以被单个节点以读写方式挂载 | 官方文档 | https://kubernetes.io/docs/concepts/storage/persistent-volumes/ | 2026-11-30 | 支持 | Kubernetes 文档 v1.37，2026-11-30 抓取；位置 L1436（k8s-pv.txt） |
| 97 | RWO 下同节点上的多个 Pod 仍可读写该卷，单 Pod 独占要用 RWOP | 官方文档 | https://kubernetes.io/docs/concepts/storage/persistent-volumes/ | 2026-11-30 | 支持 | Kubernetes 文档 v1.37，2026-11-30 抓取；位置 L1436-1438（k8s-pv.txt） |
| 98 | ROX 指卷可以被多个节点以只读方式挂载 | 官方文档 | https://kubernetes.io/docs/concepts/storage/persistent-volumes/ | 2026-11-30 | 支持 | Kubernetes 文档 v1.37，2026-11-30 抓取；位置 L1439-1440（k8s-pv.txt） |
| 99 | RWX 指卷可以被多个节点以读写方式挂载 | 官方文档 | https://kubernetes.io/docs/concepts/storage/persistent-volumes/ | 2026-11-30 | 支持 | Kubernetes 文档 v1.37，2026-11-30 抓取；位置 L1441-1442（k8s-pv.txt） |
| 100 | RWOP 指卷只能被单个 Pod 以读写方式挂载，用于确保全集群只有一个 Pod 读写该 PVC | 官方文档 | https://kubernetes.io/docs/concepts/storage/persistent-volumes/ | 2026-11-30 | 支持 | Kubernetes 文档 v1.37，2026-11-30 抓取；位置 L1446-1448（k8s-pv.txt） |
| 101 | 访问模式在 CLI 中缩写为 RWO、ROX、RWX、RWOP | 官方文档 | https://kubernetes.io/docs/concepts/storage/persistent-volumes/ | 2026-11-30 | 支持 | Kubernetes 文档 v1.37，2026-11-30 抓取；位置 L1459-1462（k8s-pv.txt） |
| 102 | 访问模式参与 PVC 与 PV 的匹配，有时也约束 PV 能被挂载到哪里；但挂载后并不强制写保护，只有 RWOP 会约束 | 官方文档 | https://kubernetes.io/docs/concepts/storage/persistent-volumes/ | 2026-11-30 | 支持 | Kubernetes 文档 v1.37，2026-11-30 抓取；位置 L1464-1470（k8s-pv.txt） |
| 103 | NFS 客户端通过远程过程调用（RPC）向服务端发请求，RPC 请求与回复都经由网络传输 | 官方文档 | https://man7.org/linux/man-pages/man5/nfs.5.html | 2026-11-30 | 支持 | man-pages 6.19，2026-11-30 抓取；位置 L683-688（nfs-man.txt） |
| 104 | 为提升性能，NFS 客户端会缓存文件属性，并每隔几秒向服务端检查各文件属性是否有更新 | 官方文档 | https://man7.org/linux/man-pages/man5/nfs.5.html | 2026-11-30 | 支持 | man-pages 6.19，2026-11-30 抓取；位置 L174-176（nfs-man.txt） |
| 105 | ac/n oac 选项决定客户端是否缓存文件属性；两者都不指定（或指定 ac）时客户端缓存文件属性 | 官方文档 | https://man7.org/linux/man-pages/man5/nfs.5.html | 2026-11-30 | 支持 | man-pages 6.19，2026-11-30 抓取；位置 L171-173（nfs-man.txt） |
| 106 | acregmin 规定客户端在向服务端请求最新属性前，缓存普通文件属性的最短时间，默认 3 秒 | 官方文档 | https://man7.org/linux/man-pages/man5/nfs.5.html | 2026-11-30 | 支持 | man-pages 6.19，2026-11-30 抓取；位置 L194-199（nfs-man.txt） |
| 107 | acregmax 规定缓存普通文件属性的最长时间，默认 60 秒 | 官方文档 | https://man7.org/linux/man-pages/man5/nfs.5.html | 2026-11-30 | 支持 | man-pages 6.19，2026-11-30 抓取；位置 L201-206（nfs-man.txt） |
| 108 | actimeo 一次性把 acregmin、acregmax、acdirmin、acdirmax 设为同一个值 | 官方文档 | https://man7.org/linux/man-pages/man5/nfs.5.html | 2026-11-30 | 支持 | man-pages 6.19，2026-11-30 抓取；位置 L222-224（nfs-man.txt） |
| 109 | fsc/n ofsc 选项启用或禁用用 FS-Cache 把（只读）数据页缓存到本地磁盘，默认 nofsc | 官方文档 | https://man7.org/linux/man-pages/man5/nfs.5.html | 2026-11-30 | 支持 | man-pages 6.19，2026-11-30 抓取；位置 L355-360（nfs-man.txt） |
| 110 | noac 挂载选项只阻止客户端缓存文件元数据，客户端与服务端之间仍可能出现数据缓存不一致 | 官方文档 | https://man7.org/linux/man-pages/man5/nfs.5.html | 2026-11-30 | 支持 | man-pages 6.19，2026-11-30 抓取；位置 L882-885（nfs-man.txt） |
| 111 | 应用可以用 O_DIRECT 标志打开文件，完全禁用数据缓存 | 官方文档 | https://man7.org/linux/man-pages/man5/nfs.5.html | 2026-11-30 | 支持 | man-pages 6.19，2026-11-30 抓取；位置 L889-890（nfs-man.txt） |
| 112 | nconnect 允许在 TCP 这类面向连接的协议上建立多条客户端与服务端之间的连接，以分摊负载，上限 16 条 | 官方文档 | https://man7.org/linux/man-pages/man5/nfs.5.html | 2026-11-30 | 支持 | man-pages 6.19，2026-11-30 抓取；位置 L246-255（nfs-man.txt） |
| 113 | 未指定 sync 也未指定 async（或指定 async）时，客户端推迟把应用写入发往服务端，直到若干事件发生 | 官方文档 | https://man7.org/linux/man-pages/man5/nfs.5.html | 2026-11-30 | 支持 | man-pages 6.19，2026-11-30 抓取；位置 L960-963（nfs-man.txt） |
| 114 | Ceph 不代客户端做请求路由，客户端把请求直接发给 OSD；OSD 反过来代客户端做数据复制，给网络加负载。 | 官方文档 | https://docs.ceph.com/en/latest/rados/configuration/network-config-ref/ | 2026-11-30 | 支持 | Ceph 文档 latest 版面，2026-11-30 抓取；位置 L69-72（ceph-net-config.txt） |
| 115 | 未配置 cluster 网络时，Ceph 默认只有一张 public 网络；多数部署、尤其 25GE 及以上链路，只靠 public 网络也能正常工作。 | 官方文档 | https://docs.ceph.com/en/latest/rados/configuration/network-config-ref/ | 2026-11-30 | 支持 | Ceph 文档 latest 版面，2026-11-30 抓取；位置 L74-77（ceph-net-config.txt） |
| 116 | 客户端流量大的集群，增配一张私有网络可显著改善韧性与性能。 | 官方文档 | https://docs.ceph.com/en/latest/rados/configuration/network-config-ref/ | 2026-11-30 | 支持 | Ceph 文档 latest 版面，2026-11-30 抓取；位置 L77-79（ceph-net-config.txt） |
| 117 | 可以跑两张网：public 是客户端、前端网，cluster 是私有、复制、后端网。 | 官方文档 | https://docs.ceph.com/en/latest/rados/configuration/network-config-ref/ | 2026-11-30 | 支持 | Ceph 文档 latest 版面，2026-11-30 抓取；位置 L80-82（ceph-net-config.txt） |
| 118 | 网络按现代标准偏慢时（如 1GE，或密集盘、SSD 节点的 10GE），可考虑绑多两条链路补吞吐，或上专用复制网络。 | 官方文档 | https://docs.ceph.com/en/latest/rados/configuration/network-config-ref/ | 2026-11-30 | 支持 | Ceph 文档 latest 版面，2026-11-30 抓取；位置 L84-86（ceph-net-config.txt） |
| 119 | 上专用复制网络，每个节点就得多一块网卡或一个 VLAN。 | 官方文档 | https://docs.ceph.com/en/latest/rados/configuration/network-config-ref/ | 2026-11-30 | 支持 | Ceph 文档 latest 版面，2026-11-30 抓取；位置 L96-98（ceph-net-config.txt） |
| 120 | cluster 网络是可选的；没有它，包括 OSD 复制、恢复和心跳在内的全部流量都走 public 网络。 | 官方文档 | https://docs.ceph.com/en/latest/rados/configuration/network-config-ref/ | 2026-11-30 | 支持 | Ceph 文档 latest 版面，2026-11-30 抓取；位置 L99-101（ceph-net-config.txt） |
| 121 | 配了 cluster 网络，也只有 OSD 用它；Monitor、MDS、Manager 和客户端都经 public 网络到 OSD。 | 官方文档 | https://docs.ceph.com/en/latest/rados/configuration/network-config-ref/ | 2026-11-30 | 支持 | Ceph 文档 latest 版面，2026-11-30 抓取；位置 L101-102（ceph-net-config.txt） |
| 122 | 分开两网时，防火墙规则两边都要加，因为客户端走 public 连、其他 OSD 走 cluster 连。 | 官方文档 | https://docs.ceph.com/en/latest/rados/configuration/network-config-ref/ | 2026-11-30 | 支持 | Ceph 文档 latest 版面，2026-11-30 抓取；位置 L157-160（ceph-net-config.txt） |
| 123 | 每个 OSD 最多可用四个端口：一个对客户端和 Monitor，一个给其他 OSD 发数据，两个在每个接口上做心跳。 | 官方文档 | https://docs.ceph.com/en/latest/rados/configuration/network-config-ref/ | 2026-11-30 | 支持 | Ceph 文档 latest 版面，2026-11-30 抓取；位置 L150-153（ceph-net-config.txt） |

## 官方未述与口径

- 这 14 份原文里，没有一份把「数据集读」与「checkpoint 写」并列成一张选型对比表，也没有给出「必须分开」的定论（对落盘原文 grep：含「checkpoint」的只有 PyTorch 文档，且是各自主题下的导航或独立小节，未与数据加载对照；「separate volume」仅 `k8s-volumes` 出现一处、说的是卷不能嵌套）。把内核回写、块层调度、NFS/Ceph 网络层三段拼成「同一卷混放读写会互抢」这条因果链，是本站归纳，页面须标明属归纳、不写成官方并列的结论。
- 「页缓存是整机共享、分卷并不各得一份缓存」是机制推断，官方原文只说回写与节流的阈值按整机内存算，没有按卷分页缓存的表述；页面的「分卷才分开带宽与回写目标」据此，不外推为分卷也隔开缓存。
- 异步保存的「与计算重叠」官方只说此时性能最佳（第 66 行），不是非得重叠才可用；页面按「性能最佳」写，不写成「必须重叠」。
- 本页没有任何带测量配置的实测数字，只写定性。文档里的数值（`nconnect` 上限 16、`acregmin` 默认 3 秒、`acregmax` 默认 60 秒、Ceph 的 25GE、`mds_max_caps_per_client` 默认 1Mi）都是规定或默认值，不是实测。
- 「数据读取慢、checkpoint 写大」对训练的影响，官方分别描述（空等、区域拖长），但没有把两者放进同一次实验度量，页面不写任何加速比或耗时数字。
- CephFS 的缓存页取自 MDS 缓存配置页，讲的是元数据缓存与延迟，不涉及文件数据页的读缓存；数据页能否缓存、怎么缓存，本页只用 NFS 的 `fsc`/`O_DIRECT`（第 121、123 行）说明路径存在，不外推到 CephFS。
- 检查点格式差异：`torch.save` 与分布式检查点（DCP）格式本质不同（第 76 行），页面默认写「按官方建议只存 state dict」；迁移旧 checkpoint 到 DCP 不在本页范围。
- 范围：版本见头部；内核与 Ceph 为滚动文档，上游随时可能改版，回查以落盘 sha256 为准。
