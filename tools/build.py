#!/usr/bin/env python3
"""chip-to-cluster 构建脚本：把 src/*.body.html + src/shared/base.css 合成自包含单文件 HTML。

用法:
    python3 -I tools/build.py                 # 全部页面，输出到 public/
    python3 -I tools/build.py 01-overview     # 指定页面（可多个）
    python3 -I tools/build.py --out /tmp/x    # 输出到别处（用于 cmp 校验可复现）

产物自包含：CSS 内联，零 <script>、零外部资源（不取任何站外内容）。页间用相对路径链接。
唯一例外（ADR-0016、ADR-0018）：<a href="https://…"> 出处链接，只是可点击的出处，不加载任何东西；
正文里的站外链接，其网址必须同时出现在本页页脚的 <a href> 里（页脚是总表，正文是它的子集）。
守卫的行为由 tools/test_build.py 钉住（npm test），改守卫先改测试。
src/<页名>.extra.css 存在则内联在 base.css 之后。
路径全部相对本脚本解析；构建不写时间戳、不依赖遍历顺序，输出逐字节可复现。

Cloudflare Workers Builds（Git 集成）的构建命令填 `python3 -I tools/build.py`；
输出目录由 wrangler.jsonc 的 assets.directory 决定。详见 README「部署」。
"""
import sys
import html
import pathlib
import re
from collections import namedtuple
from html.parser import HTMLParser
from xml.sax.saxutils import escape as xml_escape

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / 'src'
SHARED = SRC / 'shared'
DEFAULT_OUT = ROOT / 'public'

# 站点地址：og:url 与后续 sitemap 共用，换域名只改这一处。不得出现在页面正文的 href/src 里。
SITE_URL = 'https://chip-to-cluster.kitsnail87.workers.dev'

# 页面登记处：页名 -> Page(标题, 角色, 父页, 所挂的枝, 一句话, 描述)。这是页面树的唯一事实来源（ADR-0007）。
#   描述：meta description 与 og:description 用，有效值 = desc or blurb；每个已登记页面都必须有（守卫检查）。
#        叶的 blurb 已是「读完能回答什么」，通常不必另写 desc；干、根、辅助页没有 blurb，必须写 desc。
#   角色 root  根：入口页，全站 1 个，无父页。
#        trunk 干：一个领域的全景页，父页是根。
#        leaf  叶：独立知识点页，父页是某个干；枝可暂缺（树上标为待挂接）；
#              必须写一句话「读完能回答什么」，入口页的树在叶名下显示它。
#        aux   辅助页（目录、404）：不入树，无父页。
# 枝是干页上的锚点，登记在下面的 BRANCHES；叶的「所挂的枝」必须在其父干的 BRANCHES 里。
# 顺序仅影响默认构建与报错提示的顺序。
Page = namedtuple('Page', 'title role parent branch blurb desc', defaults=('', ''))

PAGES = {
    '00-index':    Page('chip-to-cluster · 入口', 'root', None, None, '',
                        '从芯片到集群：AI 算力与 Kubernetes 生态的个人技术知识树，按领域分干，干上挂枝与知识点。'),
    '01-overview': Page('训练集群的 Pod 网络：缺口链全貌', 'trunk', '00-index', None, '',
                        '训练 Pod 的网络怎么一步步长出来：每块网卡、每个地址、每条路由各解决上一步留下的哪个缺口。'),
    '02-accelerator': Page('加速器与设备接入：设备进到 Pod，可以分成七道缺口来看', 'trunk', '00-index', None, '',
                        '一块 GPU 或网卡要进到训练 Pod，要过哪几道缺口，每道由哪个机制补上。'),
    '03-scheduling': Page('调度与队列：默认调度器只看单个 Pod，成组的训练任务要过四道缺口', 'trunk', '00-index', None, '',
                        '训练任务要成组地拿到资源：从一组 Pod 起不齐，到多团队共用集群时的份额、让路与隔离，四道缺口各由哪类机制补上。'),
    '04-storage':  Page('存储与数据：从块设备到容器里的文件，要过三道缺口', 'trunk', '00-index', None, '',
                        '训练数据从介质到容器要过哪几道缺口：数据放在哪一层、卷怎么交到 Pod、数据集读与 checkpoint 写对存储各有什么要求。'),
    '05-reliability': Page('可观测与可靠性：设备与节点出问题时，发现、摘除、恢复是三段，各归不同的机制', 'trunk', '00-index', None, '',
                        '设备与节点出问题时，哪些信号能看见、谁把坏的那台摘掉、任务怎样从上次进度接着跑，以及这三段各归哪层机制。'),
    'notes':       Page('知识点', 'aux', None, None, '',
                        '知识点目录已并入入口页的树，本页只为旧链接保留。'),
    'note-sriov':  Page('SR-IOV：一块物理网卡怎么变成很多块', 'leaf', '01-overview', 'd2',
                        '一块物理网卡怎么变成很多块，一个 VF 怎么变成 Pod 里的一块网卡'),
    'note-secondary-nic-cni': Page('附加网卡怎么接进 Pod：Multus 与几种 CNI 插件接在哪一层', 'leaf', '01-overview', 'd2',
                        'Pod 的第二块网卡怎么挂进去、叫什么名字、接在宿主网络栈的哪一层，以及按什么情况挑'),
    'note-address-ipam': Page('附加网卡的地址从哪来：谁发、发哪一段、重建后还是不是原来那个', 'leaf', '01-overview', 'd3',
                        '附加网卡的 IP 谁来发、按什么规则选池、重建后能不能复用原 IP、冲突谁来发现，以及怎么挑'),
    'note-routing': Page('多网卡 Pod 的回包：由哪张路由表、哪条默认路由决定出口', 'leaf', '01-overview', 'd4',
                        '多块网卡时回包怎样选出口、选错时官方写了什么没写什么，以及 Spiderpool 怎么按源地址分表'),
    'note-roce':   Page('训练集群后端网络：InfiniBand、RoCE、普通以太网怎么选', 'leaf', '01-overview', 'backend',
                        '训练集群后端网络三条路各靠什么保证不丢包，怎么按自己的情况挑'),
    'note-overlay-underlay': Page('overlay 还是 underlay：Pod 的包怎么穿过底层网络', 'leaf', '01-overview', 'd1',
                        '底层网络不知道 Pod IP 时，封装（overlay）与让底层直接路由（underlay）各怎么让包过去、各付什么代价、怎么挑'),
    'note-gdr':    Page('GPUDirect RDMA：为什么 GPU 的数据最好别在主机内存里落一脚', 'leaf', '01-overview', 'accept',
                        '网卡怎么直接读写 GPU 显存，什么情况下会悄悄失效'),
    'note-pod-network-perf': Page('Pod 网络的性能数字：单位、口径、配置对上，才能并列', 'leaf', '01-overview', 'accept',
                        '看到一个 Pod 网络性能数字时，怎样看出它测的是什么、能不能和另一个数字并列'),
    'note-pcie-topology': Page('PCIe 拓扑：网卡与 GPU 隔了多远，什么会让数据绕道', 'leaf', '01-overview', 'fabric',
                        '两块设备在 PCIe 树上隔多远怎么判断，ACS、IOMMU、VFIO、ATS 各在哪一步把数据拦到绕道'),
    'note-nccl-collective': Page('NCCL 与集合通信：路径上变量能碰四件事，其中算法与距离上限不设时由 NCCL 自行选择', 'leaf', '01-overview', 'fabric',
                        'AllReduce 这类集合操作在 NCCL 里是什么，环境变量能碰路径上的哪四件事，以及怎样看见 NCCL 选了什么'),
    'note-switch-topology': Page('交换机拓扑：包先上行再下行，路由保证无环的前提一破，等待环就可能出现', 'leaf', '01-overview', 'fabric',
                        'fat-tree 把交换机分成哪几层，节点上的网卡有哪两种接法，up-down 路由为什么不成环、哪些情形会打破它'),
    'note-device-plugin': Page('设备插件：设备先向 kubelet 注册，Pod 才有名字可申请', 'leaf', '02-accelerator', 'dp',
                        '设备插件怎样向 kubelet 注册、kubelet 怎样把设备通告成节点上的名字和数、Pod 申请后设备怎样交到容器、设备坏了可分配数怎样变'),
    'note-dra':    Page('DRA：申请从「要几块」改成「要什么样的」，由申领对象交给 Kubernetes 去匹配', 'leaf', '02-accelerator', 'dra',
                        'device plugin 的整数计数缺什么，DRA 的申领与设备类、驱动报告的资源切片各是什么，官方对它与 device plugin 的关系说了什么'),
    'note-nfd':    Page('节点标签从哪来：检测与改标签分两个组件做，Pod 才能按标签选中节点', 'leaf', '02-accelerator', 'discover',
                        '谁检测节点上的硬件特征、谁把它改成节点标签、内置标签怎么命名、多久更新一次，以及 Pod 怎样按标签选中节点'),
    'note-gpu-operator': Page('GPU Operator 的编排：一套组件由谁装、按什么先后，责任划到哪条线', 'leaf', '02-accelerator', 'driver',
                        'Operator 装了哪些组件、按什么依赖顺序起来，驱动受哪些 OS 与内核约束，以及哪一段责任留给你自己'),
    'note-cdi':    Page('运行时只拿到一个设备名，靠一份描述文件把它换成容器里的节点与挂载', 'leaf', '02-accelerator', 'runtime',
                        '设备描述文件里有哪些必填项、能改容器配置的哪些地方，名字经哪几段字段送到运行时，以及运行时不走 CDI 时回退成什么'),
    'note-gpu-sharing': Page('一块 GPU 给多个任务用：共享做在哪一层，隔离就停在哪一层', 'leaf', '02-accelerator', 'share',
                        '三条共享路线各把共享点放在栈的哪一层、各买到什么隔离，以及这些份数在 Kubernetes 里怎么被数成整数'),
    'note-topology-alignment': Page('CPU、内存与设备落在同一个 NUMA 节点：kubelet 在放行那一刻做对齐', 'leaf', '02-accelerator', 'topo',
                        '三方上报的 NUMA 提示怎么被策略运算收成一个、策略在哪一层拒绝 Pod、对齐之后还剩哪些问题解决不了'),
    'note-quota-preemption': Page('配额、借用与抢占：份额是一笔账，记账的地方在队列这一层', 'leaf', '03-scheduling', 'quota',
                        '份额先写成队列对象，空闲可互借，紧张时按优先级平账，代价落在被抢占的任务身上。'),
    'note-tenant-isolation': Page('多个团队共用一个集群：隔离的边界画在哪一层，机制就只到那一层', 'leaf', '03-scheduling', 'tenant',
                        '控制面与数据面各画了哪几条隔离边界、每条挡住什么又挡不住什么，以及训练的高速网络走的附加网卡为什么不在任何一条边界之内'),
    'note-gang-queue': Page('要让一组 Pod 一起上线，三家把「一起」扣在了三个不同的地方：调度绑定、准入决策、对象字段', 'leaf', '03-scheduling', 'gang',
                        '一组 Pod 凑不齐时为什么整组都不能起，K8s 原生、Kueue 与 Volcano 各用什么对象与最小数把这组扣在一起、判定落在哪一步'),
    'note-storage-terms': Page('存储是一条链：每个词管一段，认出位置才问得出「慢在哪一层」', 'leaf', '04-storage', 'stack',
                        '存储是一条从介质到文件系统的链，每个词对应链上的一环。'),
    'note-csi-shared-fs': Page('CSI 交付一个卷：访问模式划出边界，共享文件系统把边界挪到网络上', 'leaf', '04-storage', 'csi',
                        'CSI 把存储系统接进 Kubernetes，共享文件系统则决定多个 Pod 能否同时读写同一份数据。'),
    'note-dataset-checkpoint': Page('数据集读与 checkpoint 写：压力落在相反的两层，不该按同一块卷规划', 'leaf', '04-storage', 'data',
                        '数据集是持续的小块读，checkpoint 是周期性的大块写，两者对存储的要求不同。'),
    'note-device-observability': Page('卡坏掉的证据离硬件最近，说「该摘了」的那句话离硬件最远', 'leaf', '05-reliability', 'signal',
                        '同一句「某卡不响应」在指标、错误码与节点问题三层各留什么痕迹、读每层各要付什么代价，以及 PCIe 链路错误落在哪一层。'),
    'note-failure-recovery': Page('先挡住新 Pod，再把在跑的搬走，最后让任务从 checkpoint 接着跑', 'leaf', '05-reliability', 'resume',
                        '一次摘除里每一步由谁触发、谁执行、影响范围到哪一层，哪一步只有人能下决心，以及怎么撤回。'),
    '404':         Page('404 · 页面不存在', 'aux', None, None, '',
                        '这一页不存在：链接可能写错，或这一页还没写。'),
}

# 枝：干页名 -> {锚点 id: 枝名}。锚点 id 必须真实存在于该干页正文里（守卫检查）。
BRANCHES = {
    '01-overview': {
        'backend': '起点设定：计算流量走哪种后端网络',
        'd1': 'D1 第一块网卡怎么接',
        'd2': 'D2 要不要附加网卡，加哪一种',
        'd3': 'D3 地址从哪来',
        'd4': 'D4 回包走哪条路，默认路由归谁',
        'fabric': '底子：PCIe 树、交换机分层与 NCCL 集合通信',
        'accept': '验收关：全配好了还可能出什么问题',
    },
    '02-accelerator': {
        'discover': '节点上有什么设备，Pod 怎么选中它',
        'driver': '驱动与设备插件由谁装',
        'dp': 'kubelet 怎么知道有几块（device plugin）',
        'dra': '申请能不能不只数个数（DRA）',
        'topo': '分到的设备与 CPU 对不对齐',
        'runtime': '设备怎么放进容器（CDI）',
        'share': '一块设备几个任务用',
    },
    '03-scheduling': {
        'gang': '一组 Pod 要么一起起来，要么都不起',
        'quota': '谁有资格进入竞争、能分到多少',
        'preempt': '份额不够时谁让路',
        'tenant': '分完资源之后隔到哪一层',
    },
    '04-storage': {
        'stack': '底子：数据放在哪一层',
        'csi': '存储怎么接进来、卷怎么交到 Pod',
        'data': '训练自己的读写模式',
    },
    '05-reliability': {
        'signal': '设备出错时，什么能被看见',
        'isolate': '谁判定不健康，动作又分几档',
        'resume': '摘掉之后，任务怎么接着跑',
    },
}

ROLES = ('root', 'trunk', 'leaf', 'aux')


def check_tree(pages, branches, body_of):
    """检查页面树的规则，返回问题列表；空列表表示通过。

    body_of(页名) 返回该页正文，用来核对枝的锚点是否真实存在。纯函数，便于测试。
    """
    problems = []
    for name, pg in pages.items():
        if pg.role not in ROLES:
            problems.append(f'{name}: 未知角色 {pg.role!r}（可选: {", ".join(ROLES)}）')
    roots = [n for n, pg in pages.items() if pg.role == 'root']
    if len(roots) != 1:
        problems.append(f'树必须有且仅有 1 个根，现有 {len(roots)} 个：{", ".join(roots) or "无"}')
    for name, pg in pages.items():
        parent = pages.get(pg.parent) if pg.parent else None
        if pg.role in ('root', 'aux'):
            if pg.parent:
                problems.append(f'{name}: {pg.role} 页不能有父页（现为 {pg.parent}）')
        elif pg.role == 'trunk':
            if parent is None or parent.role != 'root':
                problems.append(f'{name}: 干的父页必须是根（现为 {pg.parent!r}）')
        elif pg.role == 'leaf':
            if not pg.parent:
                problems.append(f'{name}: 叶没有父页，是孤儿；先决定它挂在哪个干')
            elif parent is None:
                problems.append(f'{name}: 父页 {pg.parent} 未登记')
            elif parent.role != 'trunk':
                problems.append(f'{name}: 叶的父页必须是干（{pg.parent} 是 {parent.role}）')
            elif not pg.blurb.strip():
                problems.append(f'{name}: 叶必须写一句话，说明读完能回答什么')
            elif pg.branch and pg.branch not in branches.get(pg.parent, {}):
                problems.append(f'{name}: 枝 {pg.branch!r} 未在 {pg.parent} 的 BRANCHES 里登记')
    for trunk, bs in branches.items():
        pg = pages.get(trunk)
        if pg is None or pg.role != 'trunk':
            problems.append(f'BRANCHES: {trunk} 不是干页，不能有枝')
            continue
        body = body_of(trunk)
        for bid in bs:
            if not re.search(r'\sid\s*=\s*["\']?' + re.escape(bid) + r'["\'\s>]', body):
                problems.append(f'{trunk}: 枝 {bid} 在正文里找不到 id="{bid}" 锚点')
    return problems


def page_desc(pg):
    """页面的有效描述：desc 优先，叶回退到 blurb。"""
    return (pg.desc or pg.blurb).strip()


def check_descriptions(pages):
    """每个已登记页面（含根、干、辅助页）都必须有描述，返回问题列表；空列表表示通过。"""
    return [f'{name}: 缺少描述（Page 的 desc 字段；叶可用一句话 blurb）'
            for name, pg in pages.items() if not page_desc(pg)]


class _Hrefs(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hrefs = []

    def handle_starttag(self, tag, attrs):
        for k, v in attrs:
            if k == 'href' and v:
                self.hrefs.append(v)


def check_links(pages, body_of):
    """检查站内链接，返回问题列表；空列表表示通过。

    指向 <页名>.html 的链接，目标必须是已登记的页面（入口页输出名 index.html 对应 00-index）；
    带 #锚点 的，锚点必须真实存在于目标页正文。站外、#页内、mailto、空链接不在此检查
    （站外由自包含守卫拦截）。树上不留指向未写页面的占位链接。
    """
    by_out = {OUT_NAME.get(n, n): n for n in pages}
    problems = []
    for name in pages:
        parser = _Hrefs()
        parser.feed(body_of(name))
        parser.close()
        for href in parser.hrefs:
            m = re.fullmatch(r'([A-Za-z0-9_-]+)\.html(?:#(.+))?', href)
            if not m:
                continue
            out_name, anchor = m.groups()
            target = by_out.get(out_name)
            if target is None:
                problems.append(f'{name}: 链接 {href} 指向未登记的页面；写出该页并登记后再链，或去掉链接')
            elif anchor and not re.search(r'\sid\s*=\s*["\']?' + re.escape(anchor) + r'["\'\s>]', body_of(target)):
                problems.append(f'{name}: 链接 {href} 的锚点 #{anchor} 在 {target} 正文里不存在')
    return problems


def _supported_pages(text):
    """研究总结头部「- 支撑页面：」行列出的页名。「暂无」开头或无此行时返回空集合。

    括号说明（全角或半角）先剥掉，不参与拆分；项之间以「、」「，」「,」分隔，去掉反引号与空白。
    """
    for line in text.splitlines():
        if not line.startswith('- 支撑页面：'):
            continue
        value = line[len('- 支撑页面：'):].strip()
        if value.startswith('暂无'):
            return set()
        value = re.split(r'[（(]', value, maxsplit=1)[0]
        return {p.strip().strip('`').strip() for p in re.split(r'[、，,]', value)} - {''}
    return set()


def _split_cells(line):
    """拆 Markdown 表格行；单元格内的转义竖线 \\| 不是列分隔符，拆完还原成 |。"""
    inner = line.strip().strip('|').replace('\\|', '\x00')
    return [c.strip().replace('\x00', '|') for c in inner.split('|')]


def _pending_rows(text):
    """表头含「核对」列的 Markdown 表：返回 [(行号, 核对列单元格)]，只看该列；没有核对列的表不计。

    行里缺这一列时按空单元格返回（空格等于没核对，由调用方判定）。
    """
    rows, lines = [], text.splitlines()
    i = 0
    while i < len(lines):
        if not lines[i].lstrip().startswith('|'):
            i += 1
            continue
        header = _split_cells(lines[i])
        col = header.index('核对') if '核对' in header else None
        i += 1
        if col is None:
            continue
        # 跳过分隔行，取随后连续的表格行
        while i < len(lines) and lines[i].lstrip().startswith('|'):
            cells = _split_cells(lines[i])
            if not all(re.fullmatch(r':?-+:?', c) for c in cells if c):
                rows.append((i + 1, cells[col] if col < len(cells) else ''))
            i += 1
    return rows


def check_research(pages, research_docs):
    """检查叶页的研究总结，返回问题列表；空列表表示通过（ADR-0010，#41）。

    规则：每个 role == 'leaf' 的页面，必须被某份研究总结的「支撑页面」行列出；
    被它引用的研究总结，若「核对」列仍含「待核」或为空（空格等于没核对），则对该叶报错并指出文件与页名。
    干、根、辅助页不适用。research_docs 为 {文件名: 文本}，文件名只用于报错提示。
    """
    supported = {name: _supported_pages(text) for name, text in research_docs.items()}
    pending = {}
    for fname, text in research_docs.items():
        pend = [ln for ln, cell in _pending_rows(text) if '待核' in cell]
        empty = [ln for ln, cell in _pending_rows(text) if not cell.strip()]
        if pend or empty:
            pending[fname] = (pend, empty)
    problems = []
    for name, pg in pages.items():
        if pg.role != 'leaf':
            continue
        docs = [f for f, pages_ in supported.items() if name in pages_]
        if not docs:
            problems.append(f'{name}: 叶页没有研究总结（docs/research 里无「支撑页面」行列出它）')
            continue
        for f in docs:
            if f in pending:
                pend, empty = pending[f]
                if pend:
                    lines = '、'.join(str(n) for n in pend)
                    problems.append(f'{name}: 研究总结 {f} 的「核对」列仍有「待核」（第 {lines} 行）')
                if empty:
                    lines = '、'.join(str(n) for n in empty)
                    problems.append(f'{name}: 研究总结 {f} 的「核对」列为空（第 {lines} 行），空格等于没核对')
    return problems


def load_research_docs(research_dir):
    """读取 docs/research/*.md，排除 template.md（其「支撑页面」是占位，正文「待核」为说明文字）。"""
    return {p.name: read(p) for p in sorted(pathlib.Path(research_dir).glob('*.md'))
            if p.name != 'template.md'}


TREE_PLACEHOLDER = '<!--@tree-->'


def render_tree(pages, branches):
    """从登记处生成入口页的树（HTML 片段）：干 → 枝 → 叶，只含已登记的页，顺序即登记顺序。

    没有挂到枝上的叶列在「待挂接」下，让缺口在树上可见。输出只取决于登记处，逐字节可复现。
    """
    def href(name, anchor=''):
        return f'{OUT_NAME.get(name, name)}.html{anchor}'

    def link(name, text, anchor=''):
        return f'<a href="{href(name, anchor)}">{html.escape(text)}</a>'

    def leaf_li(name, pg):
        return (f'<li>{link(name, pg.title)}'
                f'<span class="blurb">{html.escape(pg.blurb)}</span></li>')

    out = ['<div class="tree">']
    for trunk, tpg in pages.items():
        if tpg.role != 'trunk':
            continue
        leaves = [(n, pg) for n, pg in pages.items() if pg.role == 'leaf' and pg.parent == trunk]
        bs = branches.get(trunk, {})
        out.append('  <div class="trunk">')
        out.append(f'    <h3>{link(trunk, tpg.title)}</h3>')
        out.append(f'    <p class="tree-meta">{len(bs)} 个枝 · {len(leaves)} 篇知识点</p>')
        out.append('    <ul class="branches">')
        for bid, label in bs.items():
            out.append(f'      <li>{link(trunk, label, "#" + bid)}')
            mine = [(n, pg) for n, pg in leaves if pg.branch == bid]
            if mine:
                out.append('        <ul class="leaves">')
                for n, pg in mine:
                    out.append('          ' + leaf_li(n, pg))
                out.append('        </ul>')
            out.append('      </li>')
        loose = [(n, pg) for n, pg in leaves if not pg.branch]
        if loose:
            out.append('      <li class="loose"><span class="pill bad">待挂接</span> <span class="tree-meta">已写成，还没归到某个枝</span>')
            out.append('        <ul class="leaves">')
            for n, pg in loose:
                out.append('          ' + leaf_li(n, pg))
            out.append('        </ul>')
            out.append('      </li>')
        out.append('    </ul>')
        out.append('  </div>')
    out.append('</div>')
    return '\n'.join(out)


# 入口页输出为 index.html。
# 若照原名输出成 00-index.html，Cloudflare 在 / 找不到 index.html，
# 且 / 与 /00-index 会变成两份重复内容。
OUT_NAME = {'00-index': 'index'}

# 根 404.html 存在的意义：Cloudflare 在找不到静态资源和 404.html 时，
# 会把请求回落到根 index.html 并返回 200 —— 坏链会静默「看起来正常」。
# 放了根 404.html 就会关闭这个回落，坏链一眼可见。

# 站点图标：内联 SVG 的 data: URI，每页自带，不发起请求。
# 有 link icon 时浏览器不再请求 /favicon.ico，所以不会再有 404。
# 图案：靛蓝 #4f46e5 圆角方块加白点。百分号编码，避免未编码的 # < > " 冲突。
FAVICON = "data:image/svg+xml,%3Csvg%20xmlns='http://www.w3.org/2000/svg'%20viewBox='0%200%2032%2032'%3E%3Crect%20width='32'%20height='32'%20rx='6'%20fill='%234f46e5'/%3E%3Ccircle%20cx='16'%20cy='16'%20r='5'%20fill='%23fff'/%3E%3C/svg%3E"

TPL = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
{head_meta}
<link rel="icon" href="{favicon}">
<style>
{css}
{extra}</style>
</head>
<body>
<main>
{body}
</main>
</body>
</html>
"""


def head_meta(name, pg):
    """<head> 里的描述与 og: 标签（HTML 片段）。内容转义；URL 只出现在 content 里，不带 .html。"""
    path = '/' if pg.role == 'root' else f'/{name}'
    desc = html.escape(page_desc(pg))
    return '\n'.join([
        f'<meta name="description" content="{desc}">',
        f'<meta property="og:title" content="{html.escape(pg.title)}">',
        f'<meta property="og:description" content="{desc}">',
        '<meta property="og:type" content="website">',
        f'<meta property="og:url" content="{SITE_URL}{path}">',
    ])


# ---- 自包含守卫 -------------------------------------------------------------
# 两层：
#   1. 字面子串：保守，宁可误杀（注释里的也算），是最初的守卫，保留防回退。
#   2. 解析：按浏览器的理解检查属性与 CSS，补上第 1 层写法敏感的漏洞——
#      无引号、等号两侧有空格、协议相对 //、srcset、字符引用、反斜杠、行内 style 等。
# 已知边界：只认 data: 与 mailto: 两种非站内 scheme；CSS 只检查 url()、@import、
# image-set() 里的字符串，不是完整的 CSS 解析器。
#
# 唯一例外（ADR-0016、ADR-0018）：<a href="https://…"> 出处链接，全页允许；
# 但正文里每个站外链接的网址（完整网址精确比较）必须同时出现在本页页脚的 <a href> 里。
# 只放开 a 的 href，只认严格的 https:// 且值里不含空白、反斜杠、引号与尖括号；
# src、ping、样式、http://、协议相对 // 等在页面任何位置照旧拦。

LITERAL_BANNED = ('<script', 'href="http', 'src="http', "href='http", "src='http",
                  'url(http', '@import')

# 整个标签就不该出现：脚本，以及能把另一份文档塞进来的嵌入元素
BANNED_TAGS = {'script', 'iframe', 'frame', 'frameset', 'object', 'embed', 'applet'}

# 值是一个 URL 的属性；srcset 与 ping 是列表，单独处理
URL_ATTRS = {'href', 'src', 'action', 'formaction', 'poster', 'data', 'background',
             'cite', 'longdesc', 'usemap', 'codebase', 'manifest', 'icon'}
SRCSET_ATTRS = {'srcset', 'imagesrcset'}

ALLOWED_SCHEMES = {'data', 'mailto'}
# 出处链接：严格 https://，浏览器与脚本对它的解析不会有分歧
SOURCE_LINK = re.compile(r'https://[^\s\\<>"\'`]+')
# 这些元素里的 <footer> 浏览器不会当页脚（文本、外来元素、惰性内容），词法扫描却看得见标签，
# 所以它们之内出现的 <footer> 不计入页脚（宁可误拦，不可放过）。
# 同理，这些元素里的 <a href> 不算页脚链接。
OPAQUE_TAGS = {'textarea', 'title', 'xmp', 'noembed', 'noframes', 'plaintext', 'noscript',
               'template', 'select', 'svg', 'math'}
# 字面层只抹掉严格形式的 <a href="https://…">（全页），解析层再按结构判页脚与子集
LINK_LITERAL = re.compile(r'(<a\s[^>]*?\bhref\s*=\s*["\'])https://', re.I)
SCHEME = re.compile(r'^([a-z][a-z0-9+.\-]*):')
CSS_URL = re.compile(r'url\(\s*(?:"([^"]*)"|\'([^\']*)\'|([^)]*))\s*\)', re.I)
CSS_IMAGE_SET = re.compile(r'image-set\(([^)]*)\)', re.I)
CSS_STRING = re.compile(r'"([^"]*)"|\'([^\']*)\'')


def is_external(url):
    """浏览器会当作站外资源去取的 URL。站内相对路径、#锚点、data:、mailto: 不算。"""
    # 浏览器解析 URL 时会丢掉制表符与换行，并把 \ 当作 /（对 http 类 URL）
    u = re.sub(r'[\x00-\x20]', '', url).replace('\\', '/').lower()
    if u.startswith('//'):
        return True
    m = SCHEME.match(u)
    return bool(m) and m.group(1) not in ALLOWED_SCHEMES


def css_violations(css):
    """一段 CSS 里的外部引用，返回描述列表。"""
    css = re.sub(r'/\*.*?\*/', '', css, flags=re.S)
    found = []
    if re.search(r'@import', css, re.I):
        found.append('CSS @import')
    for m in CSS_URL.finditer(css):
        arg = next(g for g in m.groups() if g is not None).strip()
        if '\\' in arg:
            found.append(f'CSS url() 含转义，无法判定去向（{arg}）')
        elif is_external(arg):
            found.append(f'CSS url() 指向站外（{arg}）')
    for m in CSS_IMAGE_SET.finditer(css):
        for sm in CSS_STRING.finditer(m.group(1)):
            val = sm.group(1) if sm.group(1) is not None else sm.group(2)
            if is_external(val):
                found.append(f'CSS image-set() 指向站外（{val}）')
    return found


class _Guard(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)  # 属性值已解开字符引用
        self.found = []
        self._style = None  # 正在读取的 <style> 的文本
        self._footer = 0    # 当前嵌套在几层 <footer> 里
        self._opaque = 0    # 当前嵌套在几层 OPAQUE_TAGS 里
        self.footer_urls = set()   # 页脚里 <a href> 的完整网址
        self.body_urls = []        # 页脚外 <a href> 的 (行号, 网址)，页末与 footer_urls 比对

    def _add(self, msg):
        line, _ = self.getpos()
        self.found.append(f'第 {line} 行附近：{msg}')

    def handle_starttag(self, tag, attrs):
        if tag in BANNED_TAGS:
            self._add(f'<{tag}> 标签')
        if tag == 'footer' and self._opaque == 0:
            self._footer += 1
        if tag in OPAQUE_TAGS:
            self._opaque += 1
        if tag == 'style':
            self._style = []
        attrs = [(k, v if v is not None else '') for k, v in attrs]
        names = {k for k, _ in attrs}
        for k, v in attrs:
            if k.startswith('on'):
                self._add(f'事件处理属性 {k}（等同脚本）')
            elif k in URL_ATTRS or k.endswith(':href'):
                if tag == 'a' and k == 'href' and SOURCE_LINK.fullmatch(v):
                    # 出处链接（ADR-0016、ADR-0018）：页脚里的记入页脚总表，其余记为正文链接，待页末比对
                    if self._footer > 0 and self._opaque == 0:
                        self.footer_urls.add(v)
                    else:
                        self.body_urls.append((self.getpos()[0], v))
                elif is_external(v):
                    self._add(f'<{tag} {k}> 指向站外或可执行的 URL（{v}）')
            elif k in SRCSET_ATTRS:
                for cand in v.split(','):
                    parts = cand.split()
                    if parts and is_external(parts[0]):
                        self._add(f'<{tag} {k}> 指向站外（{parts[0]}）')
            elif k == 'ping':
                for u in v.split():
                    if is_external(u):
                        self._add(f'<{tag} ping> 指向站外（{u}）')
            elif k == 'style':
                for msg in css_violations(v):
                    self._add(f'行内 style：{msg}')
        if tag == 'meta' and 'http-equiv' in names:
            kv = dict(attrs)
            if kv.get('http-equiv', '').lower() == 'refresh':
                m = re.search(r'url\s*=\s*[\'"]?([^\'"]*)', kv.get('content', ''), re.I)
                if m and is_external(m.group(1)):
                    self._add(f'<meta refresh> 跳往站外（{m.group(1)}）')

    def handle_data(self, data):
        if self._style is not None:
            self._style.append(data)

    def handle_endtag(self, tag):
        if tag == 'footer':
            self._footer = max(0, self._footer - 1)
        if tag in OPAQUE_TAGS:
            self._opaque = max(0, self._opaque - 1)
        if tag == 'style' and self._style is not None:
            for msg in css_violations(''.join(self._style)):
                self._add(f'<style>：{msg}')
            self._style = None


def find_violations(page_html):
    """返回违反自包含约束的描述列表；空列表表示通过。"""
    # 第 1 层字面子串：<a href="https:// 的出处链接先抹掉再查（全页，ADR-0018），其余写法照旧；
    # 第 2 层的解析会按真实的 <footer> 与子集关系再判一次，所以这里抹多了也放不过不该放的。
    masked = LINK_LITERAL.sub(r'\1#', page_html)
    low = masked.lower()
    found = [f'含字面量 {pat}' for pat in LITERAL_BANNED if pat in low]
    guard = _Guard()
    guard.feed(page_html)
    guard.close()
    # 子集检查：正文外链的完整网址必须逐字出现在页脚的出处链接里（不做前缀或片段比较）
    subset = [f'第 {line} 行附近：正文链接 {url} 不在页脚「来源与口径」里（正文外链须为页脚外链的子集，ADR-0018）'
              for line, url in guard.body_urls if url not in guard.footer_urls]
    return found + guard.found + subset


def read(path):
    # 显式 utf-8、保持原换行，避免平台差异影响字节
    with open(path, encoding='utf-8', newline='') as f:
        return f.read()


def render(name):
    """合成单个页面的完整 HTML 字节串。"""
    title = PAGES[name].title
    body = read(SRC / f'{name}.body.html').rstrip('\n')
    css = read(SHARED / 'base.css').rstrip('\n')
    extra_path = SRC / f'{name}.extra.css'
    extra = (read(extra_path).rstrip('\n') + '\n') if extra_path.exists() else ''
    if TREE_PLACEHOLDER in body:
        body = body.replace(TREE_PLACEHOLDER, render_tree(PAGES, BRANCHES))
    if re.search(r'<main[\s>]', body, re.I):
        sys.exit(f'{name}: 正文已含 <main>；模板会统一包一层，每页须恰好 1 个 main 地标')
    out = TPL.format(title=html.escape(title), head_meta=head_meta(name, PAGES[name]), favicon=FAVICON,
                     css=css, extra=extra, body=body)

    # 守卫：自包含约束在构建期就拦住
    problems = find_violations(out)
    if problems:
        sys.exit(f'{name}: 违反自包含约束：' + '；'.join(problems))
    return out


SITEMAP_NS = 'http://www.sitemaps.org/schemas/sitemap/0.9'


def sitemap_xml(pages):
    """sitemap.xml 全文：所有非辅助页，顺序即登记顺序。只写 loc，不写时间戳，逐字节可复现。

    入口页是 SITE_URL + '/'，其余是 SITE_URL + '/' + 页名（不带 .html，与线上规范 URL 一致）。
    sitemap 不是 HTML 页，不经自包含守卫。
    """
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', f'<urlset xmlns="{SITEMAP_NS}">']
    for name, pg in pages.items():
        if pg.role == 'aux':
            continue
        path = '/' if pg.role == 'root' else f'/{name}'
        lines.append(f'  <url><loc>{xml_escape(SITE_URL + path)}</loc></url>')
    lines.append('</urlset>')
    return '\n'.join(lines) + '\n'


def main(argv):
    outdir = DEFAULT_OUT
    names, i = [], 0
    while i < len(argv):
        if argv[i] == '--out':
            if i + 1 >= len(argv):
                sys.exit('--out 需要一个目录参数')
            outdir = pathlib.Path(argv[i + 1]).resolve()
            i += 2
            continue
        names.append(argv[i])
        i += 1
    if not names:
        names = list(PAGES)
    for n in names:
        if n not in PAGES:
            sys.exit(f'未知页面: {n}（可选: {", ".join(PAGES)}）')
        if not (SRC / f'{n}.body.html').exists():
            sys.exit(f'缺少源文件: src/{n}.body.html')
    problems = check_tree(PAGES, BRANCHES, lambda n: read(SRC / f'{n}.body.html'))
    problems += check_links(PAGES, lambda n: read(SRC / f'{n}.body.html'))
    problems += check_descriptions(PAGES)
    problems += check_research(PAGES, load_research_docs(ROOT / 'docs' / 'research'))
    if problems:
        sys.exit('页面树不合规：\n  ' + '\n  '.join(problems))
    outdir.mkdir(parents=True, exist_ok=True)
    for n in names:
        out = render(n)
        dst = outdir / f'{OUT_NAME.get(n, n)}.html'
        with open(dst, 'w', encoding='utf-8', newline='') as f:
            f.write(out)
        rel = dst.relative_to(ROOT) if ROOT in dst.parents else dst
        print(f'{rel}  {len(out.encode("utf-8"))} B')
    # 响应头规则：原样复制，与页面一样逐字节可复现。不做任何改写。
    with open(SRC / '_headers', 'rb') as f:
        (outdir / '_headers').write_bytes(f.read())
    # sitemap 只依赖登记处，与页面集合无关，每次都写到输出目录
    sm = sitemap_xml(PAGES)
    with open(outdir / 'sitemap.xml', 'w', encoding='utf-8', newline='') as f:
        f.write(sm)
    print(f'sitemap.xml  {len(sm.encode("utf-8"))} B')


if __name__ == '__main__':
    main(sys.argv[1:])
