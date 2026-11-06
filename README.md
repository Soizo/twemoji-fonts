# twemoji-fonts

每周自动将社区维护的 Twemoji 构建为 TTF、OTF、WOFF 和 WOFF2，并清理普通字符映射。

上游使用 [jdecked/twemoji](https://github.com/jdecked/twemoji) 的最新正式发布，
不跟踪 X 的仓库。字体名称为 **Twemoji Clean**，便于与原版共存。

## 安装

从本仓库 [Releases](https://github.com/soizo/twemoji-fonts/releases/latest) 下载字体或完整压缩包。

```text
系统使用：下载 TwemojiClean.ttf 或 TwemojiClean.otf → 双击 → 安装。
网页使用：下载 TwemojiClean.woff2，放入网站的 fonts 目录。
```

TTF 是 TrueType 轮廓，OTF 是 CFF 轮廓；WOFF、WOFF2 是 TTF 的网页封装。
四种格式都使用 COLRv0/CPAL 彩色图层，应用需支持对应彩色字体格式。
只需安装 TTF 或 OTF 中的一种。已打开的应用可能需要重启。

## 使用

```css
@font-face {
  font-family: "Twemoji Clean";
  src: url("fonts/TwemojiClean.woff2") format("woff2"),
       url("fonts/TwemojiClean.woff") format("woff");
}
body {
  font-family: system-ui, "Twemoji Clean", sans-serif;
}
.emoji {
  font-family: "Twemoji Clean", system-ui, sans-serif;
}
```

系统可能优先使用自己的 emoji 字体。若要指定 Twemoji，在需要的文本上使用 `.emoji`。

### 本地构建

需要 Python 3.13、Git 和网络连接：

```sh
python3.13 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python scripts/upstream.py
python scripts/build.py
python -m pytest
```

结果位于 `dist/` 和 `TwemojiClean.zip`。`plan.json` 锁定上游版本和提交，
`dist/manifest.json` 记录来源、依赖版本和验证结果。

## 字符规则

- 普通空格、数字 `0–9`、`#`、`*` 不占用任何普通字符映射。
- 通过 cmap format 14 的非默认 emoji 变体映射识别 `1️⃣` 等 12 种键帽组合。
- 缺少 U+FE0F 的旧式键帽写法（例如 `1⃣`）不保证支持。
- 保留正常 emoji、组合所需的连接符、标签字符及变体选择符。
- 保留旧 SoftBank 表情「涩谷 109」U+E50A。
- 其他直接映射仅允许 Unicode Emoji 或 Emoji_Component 字符。

删除的是字符映射，不是把字形画为空白。内部字形可保留供组合使用。
字体选择和回退依赖应用；macOS CoreText 已验证该方案，其他引擎需按应用验证。

## 自动更新

每周一北京时间 10:23（UTC 02:23）检查上游正式发布，也可在 Actions 手动运行。
上游提交及构建脚本、依赖、工作流均未变化时跳过构建；变化时重新构建并发布。
每个发布附四种字体、完整 ZIP、校验文件和来源清单。无需自建服务器或个人令牌。

发布前逐一检查 Unicode emoji 测试序列（上述旧式键帽除外）和上游图案的字形组合，
检查普通字符不再映射，并验证四种文件格式和压缩后的字体内容。
失败时不发布，错误保留在 Actions 日志中。

## 致谢

图案来自 [jdecked/twemoji](https://github.com/jdecked/twemoji)，
构建使用 [googlefonts/nanoemoji](https://github.com/googlefonts/nanoemoji)、FontTools 和 HarfBuzz。
上游署名和修改说明见 [NOTICE.md](NOTICE.md)。

## 贡献

问题请提交到本仓库的 [Issues](https://github.com/soizo/twemoji-fonts/issues)。
这是个人自动构建仓库，外部 PR 的接纳政策尚未设定。

## 许可证

Twemoji 图案归 Twitter, Inc. 及贡献者所有，采用 **CC-BY-4.0**；
上游代码采用 MIT。发布包附上游原始许可全文。
本仓库原创构建代码由仓库所有者持有，目前 **UNLICENSED**。
详见 [NOTICE.md](NOTICE.md)。
