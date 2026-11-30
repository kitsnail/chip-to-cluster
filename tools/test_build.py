#!/usr/bin/env python3
"""tools/build.py 的自包含守卫测试。只用标准库。

用法:
    python3 -I tools/test_build.py          # 或 npm test

守卫是「零 <script>、零外部资源」承诺的执行者（ADR-0016、ADR-0018：https 出处链接是唯一例外，正文外链须是页脚外链的子集），
所以这里的每个反例都是一种「看起来没写外链、实际会让浏览器去取外部资源」的写法。反例漏拦即测试失败。
"""
import importlib.util
import pathlib
import re
import tempfile
import unittest
import xml.etree.ElementTree as ET

TOOLS = pathlib.Path(__file__).resolve().parent
REPO = TOOLS.parent

# python3 -I 不把脚本目录放进 sys.path，所以按路径加载 build.py。
_spec = importlib.util.spec_from_file_location('c2c_build', TOOLS / 'build.py')
build = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build)

# 一律拿已登记的 404 页做载体，不污染真实页面表。
PAGE = '404'


class GuardCase(unittest.TestCase):
    """把 build.SRC / build.SHARED 指向临时目录，对真实的 render() 路径做测试。"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = pathlib.Path(tmp.name)
        (root / 'shared').mkdir()
        self._patch(build, 'SRC', root)
        self._patch(build, 'SHARED', root / 'shared')
        self.root = root

    def _patch(self, obj, name, value):
        old = getattr(obj, name)
        setattr(obj, name, value)
        self.addCleanup(setattr, obj, name, old)

    def render(self, body='<p>ok</p>', base_css='p{margin:0}', extra_css=None):
        (self.root / f'{PAGE}.body.html').write_text(body, encoding='utf-8')
        (self.root / 'shared' / 'base.css').write_text(base_css, encoding='utf-8')
        extra = self.root / f'{PAGE}.extra.css'
        if extra_css is None:
            extra.unlink(missing_ok=True)
        else:
            extra.write_text(extra_css, encoding='utf-8')
        return build.render(PAGE)

    def assertBlocked(self, **kw):
        with self.assertRaises(SystemExit) as cm:
            self.render(**kw)
        self.assertIn(PAGE, str(cm.exception))  # 报错须指出是哪一页


class BodyBlocked(GuardCase):
    """正文里的外部引用与脚本必须被拦下。"""

    CASES = {
        # 原守卫已覆盖，防回退
        'script 标签': '<script>1</script>',
        'script 大写': '<SCRIPT src="a.js"></SCRIPT>',
        '带引号的 http href': '<a href="http://x.example/">x</a>',
        '带引号的 https src': '<img src="https://x.example/a.png">',
        # 原守卫的漏洞：只认 href=" / src=" 紧跟 http 的字面写法
        '无引号 href': '<a href=http://x.example/>x</a>',
        '无引号 https src': '<img src=https://x.example/a.png>',
        '等号两侧有空格': '<a href = "http://x.example/">x</a>',
        '单引号后加空格': "<a href=\t'https://x.example/'>x</a>",
        '协议相对 src': '<img src="//x.example/a.png">',
        '协议相对 href': '<a href="//x.example/">x</a>',
        '大写协议': '<a href="HTTPS://x.example/">x</a>',
        '属性值里的字符引用': '<a href="&#104;ttp://x.example/">x</a>',
        '字符引用拆开协议里的空白': '<a href="ht&#9;tp://x.example/">x</a>',
        '反斜杠被浏览器当作斜杠': '<a href="\\\\x.example/">x</a>',
        'srcset': '<img src="a.png" srcset="b.png 1x, http://x.example/c.png 2x">',
        'srcset 协议相对': '<img srcset="//x.example/c.png 2x">',
        'poster': '<video poster="https://x.example/p.png"></video>',
        'form action': '<form action="https://x.example/post"></form>',
        'object data': '<object data="https://x.example/a.svg"></object>',
        'iframe': '<iframe src="https://x.example/"></iframe>',
        'link 样式表': '<link rel="stylesheet" href="https://x.example/a.css">',
        'meta refresh 外跳': '<meta http-equiv="refresh" content="0; url=https://x.example/">',
        'ftp 链接': '<a href="ftp://x.example/f">f</a>',
        # 行内 style
        '行内 style 的 url': '<div style="background:url(http://x.example/a.png)">x</div>',
        '行内 style 带引号 url': "<div style=\"background:url('//x.example/a.png')\">x</div>",
        '行内 style 的 @import': '<div style="@import url(a.css)">x</div>',
        # 正文里夹的 <style>
        '<style> 里的 url': '<style>p{background:url("https://x.example/a.png")}</style>',
        '<style> 里的 @import': '<style>@import "a.css";</style>',
        # 脚本的另一种入口
        'javascript: 链接': '<a href="javascript:alert(1)">x</a>',
        '事件处理属性': '<a href="a.html" onclick="alert(1)">x</a>',
        '事件处理属性大写': '<body ONLOAD="alert(1)"></body>',
    }

    def test_each_case_is_blocked(self):
        for label, body in self.CASES.items():
            with self.subTest(label):
                self.assertBlocked(body=body)


def footer(inner):
    """页脚「来源与口径」的最小骨架，链接放在里面。"""
    return f'<footer><h4>来源与口径</h4><ul><li>{inner}</li></ul></footer>'


class FooterLinks(GuardCase):
    """ADR-0016：页脚内的 https 出处链接可以指向站外；其余外部引用照旧拦。正文外链的子集规则见 BodySourceLinks（ADR-0018）。"""

    ALLOWED = {
        '页脚内 https 链接': footer('<a href="https://kubernetes.io/docs/a/">《A》</a>'),
        '页脚内多条链接': footer('<a href="https://a.example/x">A</a>；<a href="https://b.example/y#z">B</a>'),
        '页脚内带 rel': footer('<a href="https://a.example/x" rel="noopener noreferrer">A</a>'),
        '页脚内无引号 href': footer('<a href=https://a.example/x>A</a>'),
        '页脚内标签大写': '<FOOTER><A HREF="https://a.example/x">A</A></FOOTER>',
        '页脚内站内链接照常': footer('<a href="note-roce.html">r</a>'),
        '页脚内纯文本网址': footer('<code>https://a.example/x</code>'),
        '页脚内有已闭合的 svg 后接链接': footer('<svg role="img"><title>t</title></svg><a href="https://a.example/x">A</a>'),
    }

    BLOCKED = {
        '页脚外的 https 链接': '<p><a href="https://a.example/x">A</a></p>',
        '页脚关闭之后的链接': footer('<a href="a.html">a</a>') + '<p><a href="https://a.example/x">A</a></p>',
        '页脚前的链接': '<p><a href="https://a.example/x">A</a></p>' + footer('x'),
        '页脚里的 http 链接': footer('<a href="http://a.example/x">A</a>'),
        '页脚里的协议相对链接': footer('<a href="//a.example/x">A</a>'),
        '页脚里的 javascript 链接': footer('<a href="javascript:alert(1)">A</a>'),
        '页脚里的 ftp 链接': footer('<a href="ftp://a.example/x">A</a>'),
        '页脚里大写协议 http': footer('<a href="HTTP://a.example/x">A</a>'),
        '页脚里 https 夹制表符': footer('<a href="htt\tps://a.example/x">A</a>'),
        '页脚里 https 开头带空格': footer('<a href=" https://a.example/x">A</a>'),
        '页脚里 https 用反斜杠': footer('<a href="https:\\\\a.example/x">A</a>'),
        '页脚里的 img src': footer('<img src="https://a.example/a.png" alt="">'),
        '页脚里的 link': footer('<link rel="stylesheet" href="https://a.example/a.css">'),
        '页脚里的 area href': footer('<area href="https://a.example/x">'),
        '页脚里的 form action': footer('<form action="https://a.example/post"></form>'),
        '页脚里的 ping': footer('<a href="https://a.example/x" ping="https://b.example/p">A</a>'),
        '页脚里的 srcset': footer('<img src="a.png" srcset="https://a.example/c.png 2x">'),
        '页脚里的 iframe': footer('<iframe src="https://a.example/"></iframe>'),
        '页脚里的 script': footer('<script>1</script>'),
        '页脚里的事件处理属性': footer('<a href="https://a.example/x" onclick="alert(1)">A</a>'),
        '页脚里的行内 style url': footer('<a href="https://a.example/x" style="background:url(https://b.example/a.png)">A</a>'),
        '页脚里的 meta refresh': footer('<meta http-equiv="refresh" content="0; url=https://a.example/">'),
        '页脚里的 svg use 外链': footer('<svg><use href="https://a.example/i.svg#x"></use></svg>'),
        '页脚里的 xlink:href 外链': footer('<svg><use xlink:href="https://a.example/i.svg#x"></use></svg>'),
        # 审查发现的绕过：这些元素里的 <footer> 浏览器不当页脚，词法扫描却会当成页脚
        **{f'{tag} 里的 footer 不算页脚':
           f'<{tag}><footer></{tag}><p><a href="https://a.example/x">A</a></p></footer>'
           for tag in ('textarea', 'title', 'noscript', 'xmp', 'noembed', 'noframes',
                       'template', 'select', 'svg', 'math')},
        'template 里关闭又在外面开': '<template><footer></template><p><a href="https://a.example/x">A</a></p></footer>',
    }

    def test_footer_https_links_pass(self):
        for label, body in self.ALLOWED.items():
            with self.subTest(label):
                out = self.render(body=body)
                self.assertIn(body, out)

    def test_everything_else_is_still_blocked(self):
        for label, body in self.BLOCKED.items():
            with self.subTest(label):
                self.assertBlocked(body=body)

    def test_css_cannot_use_the_footer_exception(self):
        # 样式表里的外部引用与页脚是否有链接无关，照旧拦
        self.assertBlocked(body=footer('<a href="https://a.example/x">A</a>'),
                           base_css='p{background:url(https://b.example/a.png)}')

    def test_templates_keep_footer_without_external_links(self):
        # 模板里的页脚注释只是说明，模板自己不带外链
        for path in sorted((REPO / 'src' / '_templates').glob('*.body.html')):
            with self.subTest(path.name):
                text = re.sub(r'<!--.*?-->', '', path.read_text(encoding='utf-8'), flags=re.S)
                self.assertEqual(build.find_violations(text), [])


class BodySourceLinks(GuardCase):
    """ADR-0018：正文可以挂出处链接，但正文的每个站外 https 链接网址都必须出现在页脚的 <a href> 里（按完整网址精确比较）。"""

    URL = 'https://a.example/x'
    F = footer(f'<a href="{URL}">A</a>')  # 页脚里有同一个网址

    ALLOWED = {
        '正文链接的网址在页脚有': '<p><a href="https://a.example/x">A</a></p>' + F,
        '页脚在正文之前': F + '<p><a href="https://a.example/x">A</a></p>',
        '正文链接大写标签': '<P><A HREF="https://a.example/x">A</A></P>' + F,
        '正文链接单引号属性': "<p><a href='https://a.example/x'>A</a></p>" + F,
        '正文链接无引号': '<p><a href=https://a.example/x>A</a></p>' + F,
        '正文链接等号两侧有空白': '<p><a  href = "https://a.example/x" >A</a></p>' + F,
        '正文链接带 rel': '<p><a href="https://a.example/x" rel="noopener">A</a></p>' + F,
        '正文两个链接都在页脚': '<p><a href="https://a.example/x">A</a><a href="https://b.example/y">B</a></p>'
                              + footer('<a href="https://a.example/x">A</a>；<a href="https://b.example/y">B</a>'),
        '页脚独有的链接照常': F + '<p>正文没有链接</p>',
        '正文站内链接照常': '<p><a href="note-roce.html">r</a></p>' + F,
        '正文提到网址的文字': '<p>出处见页脚，网址 https://a.example/x 不作链接</p>' + F,
    }

    BLOCKED = {
        '正文链接不在页脚（页脚为空）': ('<p><a href="https://a.example/x">A</a></p>', 'https://a.example/x'),
        '正文链接不在页脚（页脚另有网址）': ('<p><a href="https://a.example/x">A</a></p>'
                                       + footer('<a href="https://b.example/y">B</a>'), 'https://a.example/x'),
        '正文网址是页脚网址的前缀': ('<p><a href="https://a.example/x">A</a></p>'
                                  + footer('<a href="https://a.example/x/y">Y</a>'), 'https://a.example/x'),
        '页脚网址是正文网址的前缀': ('<p><a href="https://a.example/x/y">Y</a></p>'
                                  + footer('<a href="https://a.example/x">A</a>'), 'https://a.example/x/y'),
        '正文网址只差片段': ('<p><a href="https://a.example/x#top">A</a></p>' + F, 'https://a.example/x#top'),
        '正文链接在页脚关闭之后': (footer('<a href="a.html">a</a>') + F + '<p><a href="https://b.example/y">B</a></p>', 'https://b.example/y'),
        # 伪造的 <footer>：浏览器不把这些元素里的 footer 当页脚，所以里面的链接不算页脚链接
        **{f'{tag} 里的伪造 footer 不算页脚':
           (f'<{tag}><footer><a href="https://a.example/x">A</a></footer></{tag}>'
            f'<p><a href="https://a.example/x">A</a></p>', 'https://a.example/x')
           for tag in ('textarea', 'title', 'noscript', 'xmp', 'noembed', 'noframes',
                       'template', 'select', 'svg', 'math')},
        'textarea 里未闭合的伪造 footer 不影响真页脚判定': (
            '<textarea><footer></textarea>' + F + '<p><a href="https://b.example/y">B</a></p>', 'https://b.example/y'),
        '伪造 footer 不能让正文链接算作页脚': (
            '<svg><footer></svg>' + '<p><a href="https://b.example/y">B</a></p>' + footer('<a href="https://a.example/x">A</a>'), 'https://b.example/y'),
        '正文 http 链接（即使页脚有）': ('<p><a href="http://a.example/x">A</a></p>' + F, 'http://a.example/x'),
        '正文协议相对链接': ('<p><a href="//a.example/x">A</a></p>' + F, '//a.example/x'),
        '正文 img src': ('<img src="https://a.example/a.png" alt="">' + F, 'https://a.example/a.png'),
        '正文 link': ('<link rel="stylesheet" href="https://a.example/a.css">' + F, 'https://a.example/a.css'),
        '正文 iframe': ('<iframe src="https://a.example/"></iframe>' + F, None),
        '正文 script': ('<script>1</script>' + F, None),
        '正文行内 style url': ('<p style="background:url(https://a.example/a.png)">x</p>' + F, None),
        '正文 form action': ('<form action="https://a.example/post"></form>' + F, 'https://a.example/post'),
        '正文 ping': ('<p><a href="https://a.example/x" ping="https://b.example/p">A</a></p>' + F, 'https://b.example/p'),
        '正文 javascript 链接': ('<p><a href="javascript:alert(1)">A</a></p>' + F, None),
        '正文 meta refresh': ('<meta http-equiv="refresh" content="0; url=https://a.example/">' + F, 'https://a.example/'),
    }

    def test_allowed(self):
        for label, body in self.ALLOWED.items():
            with self.subTest(label):
                self.assertIn(body, self.render(body=body))

    def test_blocked_names_page_and_url(self):
        for label, (body, url) in self.BLOCKED.items():
            with self.subTest(label):
                with self.assertRaises(SystemExit) as cm:
                    self.render(body=body)
                self.assertIn(PAGE, str(cm.exception))
                if url is not None:
                    self.assertIn(url, str(cm.exception))


class CssBlocked(GuardCase):
    """base.css 与 <页名>.extra.css 是内联进产物的，同样要拦。"""

    CASES = {
        'url 带引号': 'p{background:url("https://x.example/a.png")}',
        'url 无引号': 'p{background:url(https://x.example/a.png)}',
        'url 协议相对': 'p{background:url(//x.example/a.png)}',
        'url 内有空白': 'p{background:url(  "http://x.example/a.png"  )}',
        'url 大写': 'p{background:URL(HTTP://x.example/a.png)}',
        'url 里的 CSS 转义': 'p{background:url(\\68ttp://x.example/a.png)}',
        '@import 字符串': '@import "https://x.example/a.css";',
        '@import url': '@import url(a.css);',
        'image-set 字符串': 'p{background:image-set("https://x.example/a.png" 1x)}',
        'font-face src': '@font-face{font-family:f;src:url(https://x.example/f.woff2)}',
    }

    def test_base_css(self):
        for label, css in self.CASES.items():
            with self.subTest(label):
                self.assertBlocked(base_css=css)

    def test_extra_css(self):
        for label, css in self.CASES.items():
            with self.subTest(label):
                self.assertBlocked(extra_css=css)


class Allowed(GuardCase):
    """守卫不能误杀：自包含的写法必须照常通过。"""

    CASES = {
        '站内相对链接': '<a href="30-glossary.html">术语</a>',
        '根路径链接': '<a href="/">首页</a>',
        '页内锚点': '<a href="#top">top</a>',
        '空 href': '<a href="">x</a>',
        '正文提到 URL 的文字': '<p>官方文档地址是 https://example.org/doc ，见出处页</p>',
        '<code> 里的 URL': '<code>curl http://127.0.0.1:8000/</code>',
        '非 URL 属性里的 URL 文字': '<p title="参考 https://example.org/">x</p>',
        'data: 内联图片': '<img src="data:image/png;base64,AAAA" alt="">',
        '内联 SVG 引用片段': '<svg><use href="#icon"></use></svg>',
        '行内 style 无外链': '<div style="margin:0;color:#333">x</div>',
        '正文 <style> 无外链': '<style>p{background:url(#grad)}</style>',
        'mailto 链接': '<a href="mailto:a@example.org">m</a>',
        '名字里带 on 的普通属性': '<a href="a.html" data-one="1" content="x">x</a>',
    }

    def test_each_case_passes(self):
        for label, body in self.CASES.items():
            with self.subTest(label):
                out = self.render(body=body)
                self.assertIn(body, out)

    def test_css_without_external_refs_passes(self):
        out = self.render(
            base_css='p{background:url(#g)} a{color:red}',
            extra_css='.x{background:url(data:image/png;base64,AAAA)}',
        )
        self.assertIn('url(#g)', out)
        self.assertIn('.x{background', out)


class LinkRules(unittest.TestCase):
    """站内链接必须指向已登记的页面；带锚点的，锚点必须真实存在。树上不留死链。"""

    P = build.Page
    PAGES = {
        'idx': P('入口', 'root', None, None),
        'tr': P('干', 'trunk', 'idx', None),
        'ax': P('辅助', 'aux', None, None),
    }
    BODIES = {'idx': '<p>x</p>', 'tr': '<h3 id="b1">x</h3>', 'ax': '<p>x</p>'}

    def check(self, **bodies):
        b = dict(self.BODIES, **bodies)
        return build.check_links(self.PAGES, lambda n: b[n])

    def test_valid_links_pass(self):
        self.assertEqual(self.check(idx='<a href="tr.html">a</a><a href="tr.html#b1">b</a><a href="ax.html">c</a>'), [])

    def test_link_to_unregistered_page(self):
        problems = self.check(tr='<a href="ghost.html">x</a>')
        self.assertTrue(problems)
        self.assertIn('tr', problems[0])
        self.assertIn('ghost.html', problems[0])

    def test_index_html_means_the_root_page(self):
        pages = {'00-index': self.P('入口', 'root', None, None)}
        self.assertEqual(build.check_links(pages, lambda n: '<a href="index.html">x</a>'), [])
        self.assertTrue(build.check_links(pages, lambda n: '<a href="00-index.html">x</a>'))

    def test_missing_anchor_in_target(self):
        problems = self.check(idx='<a href="tr.html#nope">x</a>')
        self.assertTrue(problems)
        self.assertIn('#nope', problems[0])

    def test_unquoted_href_is_checked_too(self):
        self.assertTrue(self.check(idx='<a href=ghost.html>x</a>'))

    def test_non_page_hrefs_are_ignored(self):
        self.assertEqual(self.check(idx='<a href="#top">a</a><a href="">b</a><a href="mailto:a@b.c">c</a><a href="/">d</a>'), [])

    def test_real_pages_have_no_dead_links(self):
        problems = build.check_links(build.PAGES, lambda n: build.read(build.SRC / f'{n}.body.html'))
        self.assertEqual(problems, [])


class TreeRender(unittest.TestCase):
    """render_tree：从登记处生成入口页的树，只含已登记的页，按登记顺序，输出确定。"""

    P = build.Page
    PAGES = {
        'idx': P('入口', 'root', None, None),
        'tr': P('领域甲：全景', 'trunk', 'idx', None),
        'l1': P('叶一', 'leaf', 'tr', 'b2', '读完能回答一'),
        'l2': P('叶二 <特殊&符号>', 'leaf', 'tr', 'b2', '问 <b>&答'),
        'l3': P('叶三', 'leaf', 'tr', None, '读完能回答三'),
        'ax': P('辅助', 'aux', None, None),
    }
    BRANCHES = {'tr': {'b1': '枝一', 'b2': '枝二'}}

    def tree(self, pages=None, branches=None):
        return build.render_tree(pages or self.PAGES, branches if branches is not None else self.BRANCHES)

    def test_links_trunk_branches_and_leaves(self):
        out = self.tree()
        self.assertIn('<a href="tr.html">领域甲：全景</a>', out)
        self.assertIn('<a href="tr.html#b1">枝一</a>', out)
        self.assertIn('<a href="tr.html#b2">枝二</a>', out)
        self.assertIn('<a href="l1.html">叶一</a>', out)

    def test_leaf_sits_under_its_branch(self):
        out = self.tree()
        b2 = out.index('#b2')
        self.assertLess(b2, out.index('l1.html'))
        self.assertLess(b2, out.index('l2.html'))
        self.assertLess(out.index('#b1'), b2)  # 枝按登记顺序

    def test_unattached_leaf_is_marked(self):
        out = self.tree()
        self.assertIn('待挂接', out)
        self.assertIn('已写成，还没归到某个枝', out)  # 标记自带说明，入口页不再需要固定提示块
        self.assertGreater(out.index('l3.html'), out.index('待挂接'))
        self.assertNotIn('待挂接', self.tree(pages={k: v for k, v in self.PAGES.items() if k != 'l3'}))

    def test_aux_and_root_not_in_tree(self):
        out = self.tree()
        self.assertNotIn('ax.html', out)
        self.assertNotIn('idx.html', out)
        self.assertNotIn('index.html', out)

    def test_titles_are_escaped(self):
        out = self.tree()
        self.assertIn('叶二 &lt;特殊&amp;符号&gt;', out)
        self.assertNotIn('<特殊', out)

    def test_blurb_shown_and_escaped(self):
        out = self.tree()
        self.assertIn('<span class="blurb">读完能回答一</span>', out)
        self.assertIn('问 &lt;b&gt;&amp;答', out)
        self.assertNotIn('<b>', out)

    def test_counts(self):
        self.assertIn('2 个枝', self.tree())
        self.assertIn('3 篇知识点', self.tree())

    def test_deterministic_and_self_contained(self):
        self.assertEqual(self.tree(), self.tree())
        self.assertEqual(build.find_violations(self.tree()), [])

    def test_root_link_uses_output_name(self):
        pages = dict(self.PAGES)
        pages['00-index'] = self.P('入口', 'root', None, None)
        del pages['idx']
        pages['tr'] = self.P('领域甲：全景', 'trunk', '00-index', None)
        self.assertNotIn('00-index.html', self.tree(pages=pages))


class TreePlaceholder(GuardCase):
    """正文里的 <!--@tree--> 在构建时替换为生成的树。"""

    def test_placeholder_is_replaced_by_real_tree(self):
        out = self.render(body='<div><!--@tree--></div>')
        self.assertNotIn('@tree', out)
        for name, pg in build.PAGES.items():
            if pg.role == 'trunk':
                self.assertIn(f'href="{name}.html"', out)

    def test_page_without_placeholder_is_untouched(self):
        self.assertIn('<p>ok</p>', self.render(body='<p>ok</p>'))


class RealSources(unittest.TestCase):
    """仓库里真实的页面必须全部通过守卫，且构建输出可复现。"""

    def test_every_registered_page_renders(self):
        for name in build.PAGES:
            with self.subTest(name):
                self.assertTrue(build.render(name).startswith('<!DOCTYPE html>'))

    def test_render_is_deterministic(self):
        for name in build.PAGES:
            with self.subTest(name):
                self.assertEqual(build.render(name), build.render(name))


class TreeRules(unittest.TestCase):
    """页面树的守卫：每页在树上有角色与位置，孤儿与错位构建失败（ADR-0007）。"""

    P = build.Page

    def pages(self, **over):
        pages = {
            'idx': self.P('入口', 'root', None, None),
            'tr': self.P('干', 'trunk', 'idx', None),
            'lf': self.P('叶', 'leaf', 'tr', 'b1', '读完能回答甲'),
            'ax': self.P('辅助', 'aux', None, None),
        }
        pages.update(over)
        return pages

    BRANCHES = {'tr': {'b1': '枝一', 'b2': '枝二'}}
    BODY = {'tr': '<h3 id="b1">x</h3><h3 id="b2">y</h3>'}

    def check(self, pages=None, branches=None, body=None):
        return build.check_tree(
            pages if pages is not None else self.pages(),
            branches if branches is not None else self.BRANCHES,
            lambda n: (body if body is not None else self.BODY).get(n, ''),
        )

    def assertProblem(self, problems, *needles):
        text = '；'.join(problems)
        self.assertTrue(problems, '应当报错但没有')
        for n in needles:
            self.assertIn(n, text)

    def test_valid_tree_passes(self):
        self.assertEqual(self.check(), [])

    def test_leaf_without_branch_is_allowed(self):
        # 暂未归枝的叶允许存在（树上标为待挂接），但父干必须有
        self.assertEqual(self.check(self.pages(lf=self.P('叶', 'leaf', 'tr', None, '读完能回答甲'))), [])

    def test_leaf_without_blurb(self):
        # 并入树之后，「读完能回答什么」只存在于登记处，叶必须写
        self.assertProblem(self.check(self.pages(lf=self.P('叶', 'leaf', 'tr', 'b1'))), 'lf', '一句话')
        self.assertProblem(self.check(self.pages(lf=self.P('叶', 'leaf', 'tr', 'b1', '  '))), 'lf', '一句话')

    def test_unknown_role(self):
        self.assertProblem(self.check(self.pages(lf=self.P('叶', 'twig', 'tr', None, '读完能回答甲'))), 'lf', 'twig')

    def test_no_root(self):
        pages = self.pages()
        del pages['idx']
        pages['tr'] = self.P('干', 'trunk', None, None)
        pages['lf'] = self.P('叶', 'leaf', 'tr', None, '读完能回答甲')
        self.assertProblem(self.check(pages), '根')

    def test_two_roots(self):
        self.assertProblem(self.check(self.pages(r2=self.P('根二', 'root', None, None))), '根')

    def test_trunk_must_hang_on_root(self):
        self.assertProblem(self.check(self.pages(tr=self.P('干', 'trunk', 'lf', None))), 'tr', '根')

    def test_trunk_without_parent(self):
        self.assertProblem(self.check(self.pages(tr=self.P('干', 'trunk', None, None))), 'tr')

    def test_leaf_without_parent_is_orphan(self):
        self.assertProblem(self.check(self.pages(lf=self.P('叶', 'leaf', None, None, '读完能回答甲'))), 'lf', '孤儿')

    def test_leaf_parent_missing(self):
        self.assertProblem(self.check(self.pages(lf=self.P('叶', 'leaf', 'ghost', None, '读完能回答甲'))), 'lf', 'ghost')

    def test_leaf_parent_must_be_trunk(self):
        # 叶不能挂在叶或根上，层级不跳、不叠
        self.assertProblem(self.check(self.pages(l2=self.P('叶二', 'leaf', 'lf', None, '答'))), 'l2', '干')
        self.assertProblem(self.check(self.pages(l2=self.P('叶二', 'leaf', 'idx', None, '答'))), 'l2', '干')

    def test_aux_must_not_have_parent(self):
        self.assertProblem(self.check(self.pages(ax=self.P('辅助', 'aux', 'tr', None))), 'ax')

    def test_leaf_branch_must_be_declared(self):
        self.assertProblem(self.check(self.pages(lf=self.P('叶', 'leaf', 'tr', 'zz', '读完能回答甲'))), 'lf', 'zz')

    def test_branches_of_non_trunk(self):
        self.assertProblem(self.check(branches={'lf': {'x': 'x'}}), 'lf', '干')

    def test_declared_branch_needs_anchor_in_trunk_body(self):
        self.assertProblem(self.check(body={'tr': '<h3 id="b1">x</h3>'}), 'tr', 'b2')

    def test_anchor_must_be_real_id_attribute(self):
        # 正文里只是提到 id="b2" 的文字（如 code 内）不算锚点：这里用相近但不同的写法
        self.assertProblem(self.check(body={'tr': '<h3 id="b1">x</h3><h3 data-id="b2">y</h3>'}), 'b2')

    def test_real_tree_is_valid(self):
        problems = build.check_tree(build.PAGES, build.BRANCHES,
                                    lambda n: build.read(build.SRC / f'{n}.body.html'))
        self.assertEqual(problems, [])


class PageDescription(unittest.TestCase):
    """每个已登记页面都要有描述（meta description 与 og:description 共用）：desc 优先，叶回退到 blurb。"""

    P = build.Page

    def test_root_trunk_aux_without_desc_are_reported_by_name(self):
        for role in ('root', 'trunk', 'aux'):
            with self.subTest(role):
                problems = build.check_descriptions({'pg-x': self.P('标题', role, None, None)})
                self.assertEqual(len(problems), 1)
                self.assertIn('pg-x', problems[0])

    def test_desc_field_satisfies_the_rule(self):
        self.assertEqual(build.check_descriptions({'pg-x': self.P('标题', 'aux', None, None, '', '一句话')}), [])

    def test_leaf_falls_back_to_blurb(self):
        self.assertEqual(build.check_descriptions({'pg-x': self.P('标题', 'leaf', 'tr', None, '读完能回答')}), [])

    def test_whitespace_only_counts_as_missing(self):
        self.assertTrue(build.check_descriptions({'pg-x': self.P('标题', 'aux', None, None, '', '  ')}))

    def test_real_pages_all_have_description(self):
        self.assertEqual(build.check_descriptions(build.PAGES), [])


class HeadMeta(unittest.TestCase):
    """<head> 里的描述与 og: 标签：内容转义，URL 只出现在 content 里，路径不带 .html。"""

    P = build.Page
    PG = P('标题 <甲>', 'trunk', 'x', None, '', '读完能回答"乙" & 丙')

    def test_description_meta_is_escaped(self):
        out = build.head_meta('01-overview', self.PG)
        self.assertIn('<meta name="description" content="读完能回答&quot;乙&quot; &amp; 丙">', out)

    def test_og_tags(self):
        out = build.head_meta('01-overview', self.PG)
        self.assertIn('<meta property="og:title" content="标题 &lt;甲&gt;">', out)
        self.assertIn('<meta property="og:description" content="读完能回答&quot;乙&quot; &amp; 丙">', out)
        self.assertIn('<meta property="og:type" content="website">', out)
        self.assertIn(f'<meta property="og:url" content="{build.SITE_URL}/01-overview">', out)

    def test_index_url_is_site_root(self):
        out = build.head_meta('00-index', self.P('入口', 'root', None, None, '', '描述'))
        self.assertIn(f'<meta property="og:url" content="{build.SITE_URL}/">', out)

    def test_og_url_has_no_html_suffix(self):
        self.assertNotIn('.html', build.head_meta('01-overview', self.PG))

    def test_no_canonical_no_image(self):
        out = build.head_meta('01-overview', self.PG)
        self.assertNotIn('canonical', out)
        self.assertNotIn('og:image', out)

    def test_site_url_is_one_https_origin_without_trailing_slash(self):
        self.assertTrue(build.SITE_URL.startswith('https://'))
        self.assertFalse(build.SITE_URL.endswith('/'))

    def test_url_only_appears_inside_meta_content(self):
        out = build.render('00-index')
        hits = list(re.finditer(re.escape(build.SITE_URL), out))
        self.assertTrue(hits)
        for m in hits:
            self.assertEqual(out[m.start() - len('content="'):m.start()], 'content="')

    def test_every_real_page_has_description_and_og(self):
        for name in build.PAGES:
            with self.subTest(name):
                out = build.render(name)
                self.assertEqual(out.count('name="description"'), 1)
                for prop in ('og:title', 'og:description', 'og:type', 'og:url'):
                    self.assertEqual(out.count(f'property="{prop}"'), 1)


class MainLandmark(GuardCase):
    """每页恰好 1 个 <main> 地标：模板统一包一层，正文不得自带。"""

    def test_body_is_wrapped_in_one_main(self):
        out = self.render(body='<p>ok</p>')
        self.assertEqual(out.count('<main>'), 1)
        self.assertEqual(out.count('</main>'), 1)
        self.assertIn('<main>\n<p>ok</p>\n</main>', out)

    def test_body_with_its_own_main_is_blocked(self):
        self.assertBlocked(body='<main><p>x</p></main>')
        self.assertBlocked(body='<MAIN id="m"><p>x</p></MAIN>')



class RealMain(unittest.TestCase):
    """真实页面：每页恰好 1 个 <main> 地标。"""

    def test_every_real_page_has_exactly_one_main(self):
        for name in build.PAGES:
            with self.subTest(name):
                out = build.render(name)
                self.assertEqual(len(re.findall(r'<main[\s>]', out)), 1)
                self.assertEqual(out.count('</main>'), 1)


class SitemapTests(unittest.TestCase):
    """sitemap.xml 由 PAGES 生成：非辅助页、登记顺序、规范 URL、逐字节可复现。"""

    NS = '{http://www.sitemaps.org/schemas/sitemap/0.9}'

    def locs(self, xml_text):
        root = ET.fromstring(xml_text)
        self.assertEqual(root.tag, self.NS + 'urlset')
        return [u.find(self.NS + 'loc').text for u in root.findall(self.NS + 'url')]

    def test_contains_exactly_the_non_aux_pages_in_registration_order(self):
        expected = [build.SITE_URL + ('/' if pg.role == 'root' else '/' + name)
                    for name, pg in build.PAGES.items() if pg.role != 'aux']
        self.assertEqual(self.locs(build.sitemap_xml(build.PAGES)), expected)

    def test_excludes_404_and_notes(self):
        locs = self.locs(build.sitemap_xml(build.PAGES))
        self.assertFalse(any(u.endswith('/404') or u.endswith('/notes') for u in locs), locs)

    def test_every_loc_starts_with_site_url(self):
        for u in self.locs(build.sitemap_xml(build.PAGES)):
            self.assertTrue(u.startswith(build.SITE_URL + '/'), u)

    def test_root_entry_is_slash_and_pages_have_no_html_suffix(self):
        locs = self.locs(build.sitemap_xml(build.PAGES))
        self.assertEqual(locs[0], build.SITE_URL + '/')
        for u in locs[1:]:
            self.assertNotIn('.html', u)

    def test_same_input_gives_identical_bytes(self):
        self.assertEqual(build.sitemap_xml(build.PAGES), build.sitemap_xml(build.PAGES))

    def test_no_timestamps(self):
        text = build.sitemap_xml(build.PAGES)
        self.assertNotIn('lastmod', text)
        self.assertNotIn('<changefreq', text)

    def test_header_and_trailing_newline(self):
        text = build.sitemap_xml(build.PAGES)
        self.assertTrue(text.startswith('<?xml version="1.0" encoding="UTF-8"?>\n'))
        self.assertTrue(text.endswith('</urlset>\n'))
        self.assertIn('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">', text)

    def test_new_registered_page_adds_one_entry(self):
        before = self.locs(build.sitemap_xml(build.PAGES))
        pages = dict(build.PAGES)
        pages['note-new'] = build.Page('新页', 'leaf', '01-overview', None, '读完能回答一件事')
        after = self.locs(build.sitemap_xml(pages))
        self.assertEqual(after, before + [build.SITE_URL + '/note-new'])

    def test_loc_is_xml_escaped(self):
        pages = {'00-index': build.PAGES['00-index'],
                 'note-a&b': build.Page('x', 'leaf', '01-overview', None, '一句话')}
        text = build.sitemap_xml(pages)
        self.assertIn('/note-a&amp;b</loc>', text)
        self.assertEqual(self.locs(text)[1], build.SITE_URL + '/note-a&b')

    def test_main_writes_sitemap_into_out_dir(self):
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as tmp:
            with contextlib.redirect_stdout(io.StringIO()):
                build.main(['--out', tmp])
            written = pathlib.Path(tmp, 'sitemap.xml').read_text(encoding='utf-8')
        self.assertEqual(written, build.sitemap_xml(build.PAGES))


class NotFoundCopy(unittest.TestCase):
    """404 页的文案须符合现状：入口页已是知识树，不再有「章节状态表」。"""

    STALE = ('骨架阶段', '章节状态表')

    def test_404_copy_has_no_stale_phrases(self):
        html = build.render('404')
        for phrase in self.STALE:
            self.assertNotIn(phrase, html)

    def test_404_keeps_root_absolute_home_link(self):
        # 见 src/404.body.html 注释：必须根绝对，否则深层坏链会再次 404
        self.assertIn('href="/"', build.render('404'))


class Favicon(unittest.TestCase):
    """每页恰好一个 rel="icon"，且是 data: 的 SVG（不发起请求，不产生控制台 404）。"""

    LINK = re.compile(r'<link\s[^>]*rel="icon"[^>]*>', re.I)

    def test_every_real_page_has_exactly_one_icon_link(self):
        for name in build.PAGES:
            with self.subTest(name):
                out = build.render(name)
                links = self.LINK.findall(out)
                self.assertEqual(len(links), 1, links)

    def test_icon_is_inline_svg_data_uri(self):
        for name in build.PAGES:
            with self.subTest(name):
                link = self.LINK.findall(build.render(name))[0]
                m = re.search(r'href="([^"]*)"', link)
                self.assertTrue(m and m.group(1).startswith('data:image/svg+xml,'), link)

    def test_icon_data_uri_has_no_unencoded_delimiters(self):
        for name in build.PAGES:
            with self.subTest(name):
                href = re.search(r'href="([^"]*)"', self.LINK.findall(build.render(name))[0]).group(1)
                payload = href[len('data:image/svg+xml,'):]
                for ch in '#<>"':
                    self.assertNotIn(ch, payload)

    def test_icon_is_guarded_as_self_contained(self):
        self.assertEqual(build.find_violations(build.render('404')), [])


class SecurityHeaders(unittest.TestCase):
    """src/_headers 原样复制到输出目录，且含四个安全响应头；它不是页面，不进 HTML 守卫。"""

    NAMES = ('X-Content-Type-Options', 'Referrer-Policy', 'X-Frame-Options', 'Content-Security-Policy')

    def _build_to(self, outdir):
        build.main(['--out', str(outdir)])

    def test_headers_file_is_copied_byte_for_byte(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._build_to(tmp)
            copied = pathlib.Path(tmp, '_headers').read_bytes()
        self.assertEqual(copied, (REPO / 'src' / '_headers').read_bytes())

    def test_headers_file_has_the_four_security_headers_on_all_paths(self):
        text = (REPO / 'src' / '_headers').read_text(encoding='utf-8')
        self.assertTrue(text.startswith('/*\n'), 'rules must start with the /* block')
        for name in self.NAMES:
            with self.subTest(name):
                self.assertRegex(text, r'(?m)^  ' + re.escape(name) + r': ')

    def test_headers_file_is_within_cloudflare_limits(self):
        lines = (REPO / 'src' / '_headers').read_text(encoding='utf-8').splitlines()
        rules = [ln for ln in lines if ln and not ln.startswith(' ')]
        self.assertLessEqual(len(rules), 100)  # 官方：最多 100 条规则（Headers 页，dateModified 2026-11-12）
        for line in lines:
            self.assertLessEqual(len(line), 2000)

    def test_headers_is_not_treated_as_a_page(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._build_to(tmp)
            names = sorted(p.name for p in pathlib.Path(tmp).iterdir())
        self.assertIn('_headers', names)
        self.assertFalse(any(n == '_headers.html' for n in names))
        self.assertFalse(any(n.endswith('.html') and n.startswith('_') for n in names))

    def test_headers_is_copied_when_building_a_subset(self):
        with tempfile.TemporaryDirectory() as tmp:
            build.main(['--out', tmp, '404'])
            self.assertTrue(pathlib.Path(tmp, '_headers').is_file())


class ResearchRules(unittest.TestCase):
    """叶页必须有研究总结（头部「支撑页面」行列出它），且被引用的研究总结「核对」列无「待核」（ADR-0010）。"""

    P = build.Page
    PAGES = {
        'idx': P('入口', 'root', None, None, '', '根的描述'),
        'tr': P('干', 'trunk', 'idx', None, '', '干的描述'),
        'ax': P('辅助', 'aux', None, None, '', '辅助的描述'),
        'note-a': P('叶甲', 'leaf', 'tr', None, '读完能回答甲'),
    }
    OK_DOC = '# 话题\n\n- 支撑页面：`note-a`\n\n## 论断与出处\n\n| 论断 | 类型 | 核对 |\n|---|---|---|\n| x | 官方文档 | 支持 |\n'

    def check(self, **docs):
        return build.check_research(self.PAGES, docs)

    def test_pending_is_caught_when_claim_has_escaped_pipe(self):
        # 论断里的 \\| 不是列分隔符；裸 split('|') 会让列号右移，把「待核」漏掉。
        doc = ('- 支撑页面：`note-a`\n\n| 论断 | 类型 | 核对 |\n|---|---|---|\n'
               '| 命令 a \\| b | 官方文档 | 待核 |\n')
        problems = self.check(topic=doc)
        self.assertEqual(len(problems), 1)
        self.assertIn('待核', problems[0])

    def test_escaped_pipe_row_with_support_passes(self):
        doc = ('- 支撑页面：`note-a`\n\n| 论断 | 类型 | 核对 |\n|---|---|---|\n'
               '| 命令 a \\| b | 官方文档 | 支持 |\n')
        self.assertEqual(self.check(topic=doc), [])

    def test_leaf_without_research_is_reported_by_name(self):
        problems = self.check()
        self.assertEqual(len(problems), 1)
        self.assertIn('note-a', problems[0])

    def test_leaf_listed_by_research_passes(self):
        self.assertEqual(self.check(topic=self.OK_DOC), [])

    def test_filename_need_not_match_page_name(self):
        self.assertEqual(self.check(**{'sriov-rdma': self.OK_DOC}), [])

    def test_one_doc_may_list_several_pages(self):
        pages = dict(self.PAGES, **{'note-b': self.P('叶乙', 'leaf', 'tr', None, '读完能回答乙')})
        doc = '- 支撑页面：`note-a`、`note-b`，`tr`\n'
        self.assertEqual(build.check_research(pages, {'multi': doc}), [])

    def test_bare_page_names_are_accepted(self):
        doc = '- 支撑页面：note-a\n'
        self.assertEqual(self.check(bare=doc), [])

    def test_placeholder_none_means_not_covered(self):
        doc = '- 支撑页面：暂无（slug 预留，页面写成后与之同名）\n'
        problems = self.check(pending=doc)
        self.assertEqual(len(problems), 1)
        self.assertIn('note-a', problems[0])

    def test_parenthetical_text_is_not_a_page_name(self):
        doc = '- 支撑页面：`tr`（参见 note-a，不算）\n'
        problems = self.check(paren=doc)
        self.assertEqual(len(problems), 1)
        self.assertIn('note-a', problems[0])

    def test_pending_in_verification_column_is_reported_with_file_and_page(self):
        doc = ('- 支撑页面：`note-a`\n\n'
               '| 论断 | 类型 | 核对 |\n|---|---|---|\n'
               '| x | 官方文档 | 支持 |\n| y | 二手 | **待核** |\n')
        problems = self.check(roce=doc)
        self.assertEqual(len(problems), 1)
        self.assertIn('roce', problems[0])
        self.assertIn('note-a', problems[0])

    def test_empty_verification_cell_is_reported_like_pending(self):
        # 空格等于没核对：守卫不能只认「待核」两个字，否则漏填的行会悄悄放行。
        doc = ('- 支撑页面：`note-a`\n\n'
               '| 论断 | 类型 | 核对 |\n|---|---|---|\n'
               '| x | 官方文档 | 支持 |\n| y | 二手 |  |\n')
        problems = self.check(roce=doc)
        self.assertEqual(len(problems), 1)
        self.assertIn('roce', problems[0])
        self.assertIn('note-a', problems[0])
        self.assertIn('为空', problems[0])

    def test_pending_word_in_prose_is_not_reported(self):
        doc = self.OK_DOC + '\n说明：「待核」表示尚未核对，本文件无此取值。\n'
        self.assertEqual(self.check(prose=doc), [])

    def test_table_without_verification_column_is_not_checked(self):
        doc = ('- 支撑页面：`note-a`\n\n'
               '| 论断 | 备注 |\n|---|---|\n| y | 待核 |\n')
        self.assertEqual(self.check(five=doc), [])

    def test_non_leaf_pages_need_no_research(self):
        self.assertEqual(self.check(topic=self.OK_DOC), [])
        pages = {'idx': self.PAGES['idx'], 'tr': self.PAGES['tr'], 'ax': self.PAGES['ax']}
        self.assertEqual(build.check_research(pages, {}), [])

    def test_template_is_excluded_from_research_docs(self):
        docs = build.load_research_docs(REPO / 'docs' / 'research')
        self.assertNotIn('template.md', docs)
        self.assertIn('roce.md', docs)

    def test_real_leaves_have_research(self):
        docs = build.load_research_docs(REPO / 'docs' / 'research')
        self.assertEqual(build.check_research(build.PAGES, docs), [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
