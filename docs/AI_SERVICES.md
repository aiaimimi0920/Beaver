# AI 服务接入

## 两种服务来源，一个本机执行位置

自配模式的六个能力有各自 Base URL、模型和 Key；平台模式共用平台 Base URL/令牌，模型仍按能力选择。媒体路径目前共用能力级路径设置。切换服务来源不会切换成远程桌面或云 Godot。

编码、review 和翻译要求 Responses API；图像和语音使用对应的兼容媒体端点。不要把供应商的网页 URL 或只提供 Chat Completions 的地址当作 Responses API。

Base URL 例如 `https://provider.example/v1`；不能内嵌用户名、密码、查询或 fragment。明文 HTTP 仅允许 localhost/127.0.0.1/IPv6 loopback。Key 保存时留空表示保留已有值；本机免鉴权服务可以不填 Key。

## 从本机 Codex 补齐

自配模式下点击“从本机 Codex 补齐”，显式保存当前设置，并读取当前进程 `CODEX_HOME`（未指定时为用户 `.codex`）中的 API 地址、模型和静态 API Key。只补齐编程、审查、翻译的空白项；不同服务地址、已有模型、已有 Key 和当前输入的新 Key 均不被来源配置覆盖。图像、语音、音乐和平台凭据不自动套用文本服务。

支持 `config.toml` 的模型与 provider、`CODEX_PROFILE` 或配置内 profile，以及 provider 声明的 `env_key`、显式 provider bearer key、`OPENAI_API_KEY` 环境变量和 `auth.json` 的 `OPENAI_API_KEY`。这些是显式静态凭据导入，不是完整 Codex 配置加载器；不复制 `auth.json.tokens` 中的 OAuth 登录信息，不执行凭据命令，不复制个人 MCP、skills、会话或历史。字段语义参考 [Codex 官方配置参考](https://learn.chatgpt.com/docs/config-file/config-reference)。命令动态刷新、其他凭据管理器和额外供应商 headers 需要手动配置兼容网关。

Key 只经主进程写入系统安全存储加密的凭据槽；渲染器收到 `hasKey`，不会收到导入的明文。解析错误不回显配置原文。应用启动不会静默扫描个人配置，也没有内置共享测试 Key。当前开发机按照用户明确请求单独补齐了本机设置，不随发布包传播。

## Codex

Beaver 通过 app-server JSONL 传递目标、停止条件、相对素材路径及归一化问题区域。它自行读取图片、调用工具并编排执行。版本实测基于本机 Codex CLI 0.144.5；升级应先运行 `npm run verify:codex`。

所有任务都有专属 HOME，不覆盖已有 profile 或自定义的 `codex-gd`。内置 Godot/Blender 制作 skills 和 beaver_media MCP；可选启用固定版本 Godot MCP 与 Blender MCP。外部 Blender MCP 仍依赖 uvx 和 Blender add-on server；不启用也可以让 Codex 使用 Blender CLI。

## 媒体 MCP

新建乐谱时，先用空对象 `{}` 调用 [`beaver_music_guide`](../native/core/src/music_guide.rs)。这个只读工具不需要供应商或项目素材，即使工具适配层没有完整展示嵌套的 `oneOf`，也能直接取得 v2 结构范例、字段范围及编曲约束。范例使用已有《雨亭》加演示绑定与混音，供理解语法，不是给不同项目复用的成品。应按用户要求重新创作旋律、和声、节奏与音色。参考表中的 `?` 仅表示可选键，不写入乐谱，`patchExample.revision` 使用待修改文件的实际摘要。

原生普通任务的文本模型通过 [`beaver_music_score`](../native/core/src/music_score.rs) 编写[自研音乐引擎](MUSIC-ENGINE.md)的乐谱。传项目相对路径 `path` 和 `score` 对象可校验并新建 `.bmus`，不得覆盖。只传 `path` 则编译已有乐谱，回执包含 `ok`、`created`、`path`、`revision`、`bytes`、`bpm`、`bars`，不含音频。普通任务合入前另按变更快照编译新增或修改的乐谱；原有游戏代码验收规则仍适用。

局部调整优先传 `path` 和 [`patch`](../native/core/src/music_patch.rs)，不能同时传 `score`。将最近读到的乐谱 SHA-256 原样填入 `patch.revision`，`patch.edits` 传 1–32 条修改。同一批只能选择一种方式：按路径替换、按名编辑乐器和互动规则、单独增删一条附加轨、单独添加或移除基础伴奏设置、单独编辑乐段。按路径用 `{target, value}`，例如只修改《雨亭》第二段鼓点：

```json
{
  "path": "music/rain.bmus",
  "patch": {
    "revision": "66dd46a9924a4cb7d8067661f59d50831c0b5c6460b0b9fb3d549bb4aa3a0e7d",
    "edits": [
      { "target": "/bars/2/drums", "value": "k...s...k...s..." },
      { "target": "/bars/3/drums", "value": "k.h.s.h.k.h.s.h." }
    ]
  }
}
```

示例摘要来自工具创建的紧凑版；排版不同也须先重读。下标从 0 开始。按路径可改现有标量（除 `format` 和 `performance.sections` 表）或一整组 `melody`、`degrees`、`tones`，不能插入字段、替换整个对象或提交重叠路径。工具先编译原文和合并修改后的全文，再复核原文并一次替换。回执另含旧摘要 `before`、实际变化的字段或表 `updated`；`revision` 为修改后摘要。版本冲突时不可盲目重试。

**v2 [乐段设计](MUSIC-ENGINE.md#编辑乐段与跳转位置开发版-011978)。** 以下每行都是独立的 `patch.edits` 示例，不是一个批次。先读取当前布局、专属轨道和跳段目标。没有 `performance` 时从全曲 `main` 改名或拆分。不能用 `target` 改段名或段长。只重定向某条轨道或某个信号的已有 `section` 字段仍可按路径替换。

```jsonl
[{"renameSection":{"from":"clouds","to":"storm"}}]
[{"splitSection":{"name":"clouds","firstBars":2,"newName":"outro"}}]
[{"mergeSections":{"left":"clouds","right":"outro"}}]
[{"resizeSections":{"left":"courtyard","right":"clouds","firstBars":4}}]
```

`firstBars` 表示修改后左段的长度，不是全曲小节编号。若会改变专属轨道范围或跳段位置，上述操作会被拒绝。先列明受影响的轨号、信号及修改前后小节，得到用户确认后才在该操作对象内增加 `"allowChange":true`。对照 `beaver_music_guide.sectionExample` 和最新摘要；每步用返回的新摘要继续。修改后复核绑定的 `scoreBar`（从 0 起），不要把谱内引用更新当成游戏脚本也已修改。

**v2 基础伴奏。** 首次可直接用 `beaver_music_guide.backingExample.edits`：单独提交一条 `addBacking`，值为[两个状态的完整声部设置](MUSIC-ENGINE.md#按状态自定义基础伴奏开发版-011977)。没有 `performance` 时会建立全曲 `main` 乐段。已有设置时，例如 `[{"target":"/performance/backing/tension/drums","value":0}]` 只静音紧张鼓组，不改各小节鼓点。要恢复原编曲，单独提交 `[{"removeBacking":true}]`，保留现有乐段和附加轨。移除设置不是静音；要静音请将对应增益设为 0。

**v2 增删附加轨。** `beaver_music_guide.trackExample.edits` 演示如何在《雨亭》的末尾追加一条[只在指定乐段和状态演奏的轨道](MUSIC-ENGINE.md#附加轨设计与对比试听开发版-011973)。以下是 `patch.edits`，一次只能有一条增删操作，不能混入其他操作：

```json
[
  {
    "addTrack": {
      "voice": "jade",
      "section": "clouds",
      "layer": "tension",
      "variation": "fixed",
      "pulses": 4,
      "rotation": 2,
      "length": 2,
      "degrees": [0, 2, 1, 2],
      "register": 1,
      "level": 44
    }
  }
]
```

使用实际谱内的乐器和段名。无 `performance` 时首次追加会建立覆盖全曲的 `main`，可指定 `main` 或 `all`。最多 6 条，起音数 × 音长最多 32，和弦索引序列长 1–16。已有轨按路径改，例如 `/performance/tracks/3/degrees`，无需删除再加。

移除传 `removeTrack` 对象，必填 `index`（从 0 起）和 `expected`（该下标原轨的完整对象，非字符串）。后方还有 `seeded` 或 `stream` 时，轨号前移会改变它们的变奏种子。先向用户说明受影响的轨号并取得确认，再加 `allowReseed: true`，不得自动重试。核对新版本与原有旋律、其余分轨，检查是否仍符合用户要求。

**v2 按名操作。** 以下均为 `patch.edits`，每项只允许一个操作。乐器、用途、音效和绑定的关联改动可以同批提交，不能和 `target` 混用。整批编译失败不写入。

只改脚步声而不动共用音色的主奏和伴奏，先按 `beaver_music_guide` 的 `instrumentExample` [复制并分离](MUSIC-ENGINE.md#分离音色和单独试听开发版-011972)：

```json
[
  { "cloneInstrument": { "from": "silk", "id": "foot" } },
  { "assignVoice": { "slot": "cue:step", "from": "silk", "to": "foot" } }
]
```

- `cloneInstrument` 只从原谱复制，不自动移动用途。也可用 `addInstrument` 传一个完整的乐器对象。新乐器追加到表尾。取得新摘要、确认新乐器下标后，再单独按路径修改它的参数。
- `assignVoice.slot` 可为 `lead`、`pickup`、`track:0` 到 `track:5`（附加轨从 0 开始）或 `cue:事件名`（仅三音）。每个用途每批只能改一次。`from` 必须是原谱该用途的实际乐器，`to` 必须是最终表中另一件乐器。音效按名定位，不按删项后的旧下标。新三音音效直接填 `voice`。
- `removeInstrument` 传乐器 id，最终不能仍有引用。可把 `step` 从 `foot` 改派回 `silk`，同批提交 `{"removeInstrument":"foot"}`。乐器名区分大小写，限 1–24 个英文字母、数字或下划线，最终保留 1–12 件。

新建音效及游戏绑定见 `interactionExample`，填入实际版本和乐器名：

```json
[
  {
    "addCue": {
      "event": "spark",
      "voice": "jade",
      "grid": "now",
      "degrees": [0, 2, 1],
      "register": 1,
      "gap": 35,
      "level": 68
    }
  },
  { "addBinding": { "signal": "reward", "cue": "spark" } }
]
```

使用新摘要和 `[{"removeBinding":"reward"},{"removeCue":"spark"}]` 同时移除这两项。每表每名每批至多一次，不能追加同名项。只删音效而仍有引用会整批失败。首次添加可能创建 `performance` 或 `bindings`，移除最后一项保留表和乐段，精确回退用原任务。核对是否有玩法直接依赖这些名字，工具不改玩法。详见[音效设计](MUSIC-ENGINE.md#设计音效和绑定游戏信号开发版-011971)。

物体接触用[单次敲击](MUSIC-ENGINE.md#单次敲击与音效预听开发版-011979)。`addCue` 可直接传完整敲击对象，同批绑定信号。已有三音改为敲击或反向转换时，按当前摘要单独提交 `impactExample` 同款 `edits`，只替换同名音效，不删绑定：

```json
[
  {
    "replaceCue": {
      "event": "step", "grid": "now", "level": 52,
      "impact": "wood", "hz": 420, "hardness": 65, "position": 23, "decay": 115, "pan": 0
    }
  }
]
```

不要混入 `voice`、`degrees`、`register` 或 `gap`，也不要使用 `assignVoice` 改派敲击。同类型改参数用 `target`，例如把 `/performance/cues/0/impact` 改为 `metal`。按实际事件下标修改，随后用 `beaver_music_check` 核对起音及音效组响应。

游戏需要[逐击控制](MUSIC-ENGINE.md#动态敲击开发版-011980)时，已声明的敲击可调用 `BeaverMusic.strike(&"step", 0.25, -0.75)`。力度为 (0,1]，声像偏移为 [−1,1]；返回计划起音帧或 −1。不要再为同一次接触走固定触发或带相同音效的绑定，也不要把动态值当作乐谱字段。质检实际演奏请传 `.btake`，换谱对照须保留同名敲击。

需要设计乐器、音效和风雨时，按工具的 `beaver.music/2` schema 提交 `studio` 声音模型，可用 `performance` 定义段落、附加轨、连续强度和命名事件，参考[《雨亭》](../resources/music/rain.bmus)。编辑既有 v1 作品时不要隐式迁移格式。

持续弦乐用 [`model: "bowed"`](MUSIC-ENGINE.md#持续运弓与揉弦开发版-011969)。仅此模型可选填 `vibrato`（整数 0–40 音分，省略为 18，0 为直音）。新建整谱时可直接指定；已有乐器可用 `patch` 改 `/studio/instruments/0/model` 或已有的 `/studio/instruments/0/vibrato`。插入或移除揉弦字段需在任务副本中编辑或使用工作台，切换到其他模型时不能留下该字段。修改后用 `beaver_music_check` 检查新版本。

把游戏信号写进 [`performance.bindings`](MUSIC-ENGINE.md#游戏绑定与乐段跳转开发版-011958)，不要把配器与起音时序硬编码在场景里。每个唯一信号可组合编曲状态、指定乐段、强度映射和音效。可精确修改 `/performance/bindings/0/section`、`/performance/bindings/0/range/1` 等已有标量。用 `beaver_music_check` 的 `report.bindings` 核对两个输入端点的实际强度、谱内小节下标 `scoreBar`、计划起音和混音变化。接入时由游戏调用 `BeaverMusic.dispatch(&"danger", 0.75)`，−1 表示整条未执行。通过 `bar_started` 核实实际换段。

电平独立调节请在 v2 使用 [`performance.mixer`](MUSIC-ENGINE.md#分组混音与配乐避让开发版-011959)。用 `/performance/mixer/duck` 等已有标量局部修改。绑定可用 `target` 将 `range` 映射到分组，或由玩法调用 `BeaverMusic.set_mix(&"ambience", 0.75)`。查看 `report.mix` 的三组峰值、最大避让和结束时避让。音效组首响看 `effectsResponseFrame`，头 100 ms 看 `effectsRms`，不能把配乐变小当作音效本身已清晰。

只有用户要求接入游戏时才使用 [`beaver_music_install`](../native/core/src/music_runtime.rs)。传入已有乐谱的项目相对路径 `path`，只在工作副本安装内嵌的 Windows x64 插件、设置启动曲和已有 Windows 预设的包含过滤器。回执列出 `changed`，`runtimeVerified:false`；需另行绑定游戏事件并验证。插件由 Beaver 构建，不由模型提供二进制。

[`beaver_music_check`](../native/core/src/music_quality.rs) 接受已有 `.bmus` 或 `.btake` 的 `path`，顶层 `revision` 对应读取的文件。按 `report.warnings` 中的小节、声道和事件复查，再对修订版重检。乐谱的 `report.cues` 对比开关音效的混音，区分量化等待和起音后首次检出变化；演奏记录的 `report.replay` 只检查录入的时间线，`report.revision` 为内含乐谱摘要，`report.unplayed` 列出记录结束时仍在等拍的事件。检查完成不表示听感合格，也不表示游戏已运行。工具不会写入音频或自动改谱。

要[对照重放](MUSIC-ENGINE.md#用同一组游戏输入对照重放开发版-011966)，先检查 `{"path":"music/foo.btake"}`，完成后再检查 `{"path":"music/foo.btake","scorePath":"music/foo.bmus"}`。仅当 `path` 为记录时可传 `scorePath`，两者均须为任务副本中已有的项目相对路径。第二份回执的 `derived:true` 表示按候选谱推演，输入顺序、绝对帧和总时长不变。先确认两次顶层 `revision` 一致（原记录 SHA-256），再比较混音、换态、未起音事件及告警。`scoreRevision` 和第二份 `report.revision` 是候选谱的 SHA-256；局部修改候选谱时使用 `scoreRevision`，不是记录的 `revision`。检查不改写任一文件，也不另存记录。

这些工具都不请求音乐服务。下表的 `generate_music` 属于既有外部媒体接口，不能用作新引擎的作曲、合成或回退路径；外部媒体工具不得以 `.bmus` 或记录演奏控制的 `.btake` 为输出。

| 工具              | 参数                                         | 默认协议                                                            |
| ----------------- | -------------------------------------------- | ------------------------------------------------------------------- |
| `generate_image`  | prompt、output、可选 references（最多 5 份） | `POST /images/generations` JSON；带参考用 multipart `/images/edits` |
| `generate_speech` | prompt、output、可选 voice                   | `POST /audio/speech`，input、model、voice、response_format=wav      |
| `generate_music`  | prompt、output                               | **必须显式配置 route**；POST JSON model/prompt                      |
| `translate_text`  | prompt                                       | POST `/responses`；将供应商输出交回 Codex 处理                      |

自定义 image route 不会被带参考图分支偷偷改写；自定义服务必须接受对应 multipart 输入。若供应商编辑接口与生成接口是另一组不同路径，应由适配网关统一，或在接入时明确调整路径。

媒体响应支持二进制，或：

```json
{ "data": [{ "b64_json": "BASE64_BYTES" }] }
```

```json
{ "data": [{ "url": "https://provider.example/output.wav" }] }
```

异步任务 ID、轮询、供应商专有回调没有被伪装成成功。此类服务需要一个真实适配网关，或后续专用 adapter。输出文件不能已经存在；生成新文件后由 Codex 决定如何替换游戏中的旧素材。生成失败不写入假的占位结果。

## 平台后台尚缺什么

客户端没有内置虚假的账户或余额。要运营平台额度，需要另外部署身份认证、密钥发行、余额/预扣/结算、重试幂等、供应商路由、支付与退款以及滥用控制。当前可配置真实兼容网关，不代表这些运营设施已经实现。

## 验证的真实含义

当前测试使用本机固定 HTTP 应答验证两种能力路由、MCP 请求、媒体落盘和真实 Codex 会话协议。它们**不证明真实供应商账单、真实图像/音乐质量或一次对话完成完整游戏**。接入用户选定的真实服务后，需要从目标任务到素材、试玩、回退、再次修改做完整验收。
