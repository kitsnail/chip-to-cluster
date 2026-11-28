# 参与贡献

这是 kitsnail 的个人技术研究总结，由维护者与 AI Agent 一起编写。欢迎指出错误、提出问题和建议。

## 发现内容错误

请用 [勘误表单](https://github.com/kitsnail/chip-to-cluster/issues/new?template=erratum.yml) 开 issue，写明页面、哪句话不对、你的依据或出处。
本站的论断都要有出处，没有出处的指正我会先去核实，核实后才会修改。

## 想改内容或提建议

请先开 issue 讨论，再动手。本站的口径很严（数字须带来源实测、论断不超出证据、通用性、
零 `<script>` 与零外链），先对齐口径比事后改一遍省事。PR 的要求见 [AGENTS.md](AGENTS.md)：
一个问题一个 PR、Conventional Commits、正文里写动机、范围和验证证据，并标明已验证 / 未验证。

## 本地构建

```bash
npm ci
npm test                # 守卫与构建脚本的测试
npm run build           # src/ → public/
npm run check:deploy    # 构建 + wrangler deploy --dry-run
```

## 许可

提交即同意你的贡献按 [CC BY 4.0](LICENSE) 授权。
