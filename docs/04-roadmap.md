# 开发计划（ROADMAP）

> 状态标记：`[x] 本机已验证` / `[~] 已编写未编译` / `[ ] 未开始`
> 原则：**绝不把「写完」当成「能用」**。

## 验证环境

| 能力 | 状态 | 影响 |
|---|---|---|
| MSVC 2022 BuildTools | ✅ | 可真正编译 + 跑单测 |
| PlatformIO | ❌ 装不上（见「阻塞点」） | 固件**整体**编译/链接仍跑不了 |
| riscv32-esp-elf GCC 14.2.0 | ✅ 手动解包 | `lib/AnxSync` 可交叉编译（`crosscompile_anx.py`） |
| Dart SDK 3.14.2 | ✅ 手动解包 | 语法 + 类型 + 行为三层验证（仍非 `dart analyze`） |
| Flutter SDK | ❌ 无 | `dart analyze` 要 `pub get`，它要子进程；`flutter build` 不可行 |
| ESP32-C61 真机 | ❌ | 渲染/功耗/WiFi/TLS 无法验证 |
| Python 3.13 | ✅ | mock WebDAV + 十三个检查脚本 |

## 两个库目录

```
lib/AnxSync/          纯 C++，本机可编译单测，且经真实 RISC-V 工具链交叉编译
  AnxHttpDate           RFC 1123 时间
  AnxPropfindParser     WebDAV multistatus
  AnxPathMap            href -> SD 路径 + 穿越防护 + reader 缓存目录契约
  AnxSyncPlan           差量决策
  AnxProgressJson       progress.json 读写
  AnxProgressLocator    百分比 <-> (spine, 段内偏移)
  AnxProgressBridge     设备位置 <-> 百分比、冲突仲裁、上传文档
  AnxJournalCodec       journal 二进制编解码（原来埋在 store 里，无法测）
  AnxCredentialUrl      base URL 规范化与可用性判定
  AnxWebDavStatus       HTTP 状态码 -> 成功/认证失败/未找到/服务器错误
  AnxSyncFlow           同步状态机与合法转换
  AnxSettingsFieldEdit  设置页空输入语义与预填规则

lib/AnxSyncIo/        依赖 Arduino/ESP-IDF，桩下编译验证（未上真工具链）
  AnxWebDavClient       PROPFIND / 流式 GET / PUT
  AnxCredentialStore    URL + 凭据 + 开关
  AnxProgressStore      进度 journal，读 reader 的 progress.bin
```

最后五个是**从 IO 层和 Activity 里抽出来的**：它们原本是不可测的 I/O 代码的一部分，
抽出来之后每条规则都有 host 测试锁定。

验证命令（每次改动都应全部通过；`tools/README.md` 有完整清单）：

```powershell
powershell -ExecutionPolicy Bypass -File tests\host\run_tests.ps1   # 626 断言
python tests\host\check_io_layer.py                                  # 编译+链接+冒烟
python tests\host\check_ui_refs.py                                   # UI 引用检查
python ..\tools\check_anx_patch.py                                   # anx-reader 引用检查
```

后续轮次又加了十项，都是**因为没有它们就会漏掉真实缺陷**：

| 检查 | 抓的是哪类问题 |
|---|---|
| `check_call_graph.py` | 写了但没人调用的公开函数（本项目两次「半个功能静默失效」都是这一类） |
| `check_stub_fidelity.py` | 测试桩比真实头文件宽松 |
| `check_ui_signatures.py` | UI 调用签名与固件不一致 |
| `check_i18n_keys.py` | 用了没定义的 `STR_*`（编译失败，而本环境编不了整个固件） |
| `check_sync_flow.py` | 状态机模型与 Activity 实际转换不一致 |
| `crosscompile_anx.py` | 用真实 RISC-V 工具链编译 `lib/AnxSync` |
| `run_dart_typecheck.py` | 真实 Dart 合并文件的类型 |
| `check_merge_integration.py` | 设备写出的文档流进 Dart 合并后的结果 |
| `check_mock_webdav.py` | mock 自身是否符合同步依赖的 WebDAV 行为 |
| `check_docs_numbers.py` | 这份文档自己有没有落后于代码 |

## 里程碑

### M0 规划与地基 `[x]`

### M1 纯逻辑核心 `[x] 本机真编译验证`

- [x] `AnxHttpDate` / `AnxPropfindParser` / `AnxPathMap` / `AnxSyncPlan` / `AnxProgressJson`
- [x] 201 条断言 + mock WebDAV 真实 HTTP 对拍（`E2E OK`）

**被测试揪出的真 bug**：`parseUInt` 位数上限、星期偏移、日号分隔符、`isInsideRoot` 相对路径。

### M2 网络层 `[x] 已编译验证，未上机`

- [x] `AnxWebDavClient`：`listBooks` / `downloadBook` / `putProgress`
- [x] `AnxCredentialStore`
- [x] 下载落 `.part`，字节数匹配 Content-Length 后才改名
- [x] 编译检查抓出：`PathMap`/`RemoteFile` 缺 `anx::`、`makeUniqueNoThrow<char[]>` 不匹配、
      `/Fo:"<dir>\"` 转义 bug（本地被旧 `.obj` 掩盖）、非 ASCII 混入

### M3+M4 进度双向 `[x] 已编译验证，未上机`

- [x] `AnxProgressLocator`：百分比 ↔ (spine 索引, 段内偏移)
- [x] `AnxProgressBridge`：设备位置 ↔ 百分比、`/Books/x.epub` → `file/x.epub`、
      冲突仲裁、上传文档构建
- [x] `AnxProgressStore`：`/.crosspoint/anx_progress.bin` journal，
      读 reader 的 `progress.bin`（复用 `EpubReaderUtils` 的 6 字节格式）

**关键决策**（都有测试锁定）：

| 决策 | 理由 |
|---|---|
| 只传 `reading_percentage` | `last_read_position` 是 foliate-js 的 CFI，设备生成不了；写进去会毁掉手机的精确位置 |
| 边界百分比归到下一章第一页 | 章末与下章首是同一个点，单 float 无法区分；归到下一章让打开就落在对的章节 |
| 时间戳相同则手机赢 | 设备时钟可能陈旧，不能把手机拖回去 |
| 相差 <0.1% 视为相同 | 防止两台设备因舍入差异来回抖动 |
| 不设备造 phone 没有的条目 | 那可能是旁加载或手机已删，猜错都是错的 |
| journal 只在位置真变了才更新时间戳 | 否则每次唤醒都把整库标记为已改，上传洪泛 |

**被测试揪出的真 bug**：边界归属错导致「章末页 ↔ 下章首页」丢失，round-trip 测试
（遍历三章每一页）发现后修正语义并锁定。

### M5 UI 与设置 `[x] 已编写 + 引用检查`

- [x] 设置页：WebDAV URL（含规范化）/ 账号 / 密码 / 仅 WiFi / 唤醒同步 / Sync now
- [x] 同步 Activity：从 `loop()` 推进的状态机（**不是** FreeRTOS 任务 —— Activity 退出时被 delete）
- [x] `SettingAction::AnxSync` + 菜单行 + dispatch
- [x] 13 个 `STR_ANX_SYNC_*` i18n 键，`gen_i18n.py` 28 语言 / 427 键
- [x] `tests/host/check_ui_refs.py` 四项检查（注入三个错误验证过）

## 验收边界

| 里程碑 | 本机验证 | 只能靠真机/完整工具链 |
|---|---|---|
| M1 ✅ | 626 断言 + 真实 HTTP 对拍 + **真实 RISC-V 交叉编译** | — |
| M2 ✅ | 编译/链接/配置冒烟 | TLS 握手、SD 写入、真实 Nextcloud |
| M3/M4 ✅ | 编译/链接 + 纯逻辑全覆盖 | 翻页后进度真的跳对页 |
| M5 ✅ | 引用检查 + 状态机测试 + 字段规则测试 | 按键、排版、功耗 |
| anx-reader ✅ | 引用检查 + 语法/类型/行为三层 | 真实合并行为 |

⚠️ `esp_http_client` 与 `HalStorage` 的桩**故意失败**，host 上不可能伪装成「同步成功」。

## anx-reader 侧进度合并 `[x] 已编写 + 三层验证，未 dart analyze`

两个 commit 在 [enoonmi/anx-reader@develop](https://github.com/enoonmi/anx-reader/tree/develop)：

- [x] `3af1d38a` 新增 `lib/service/sync/onepage_progress_merge.dart`（217 行）
- [x] `e2740d20` `sync.dart` 接线（+17 行，0 删除）

- [x] 读 `anx/onepage/progress.json`，只合并 `reading_percentage`
- [x] `lastReadPosition`（CFI）**从不赋值** —— 由检查脚本强制
- [x] 时间戳守卫：只有严格更新才应用；差异 <0.1% 跳过，防来回抖动
- [x] 单查询建索引，不是每本书一次 select
- [x] `tools/check_anx_patch.py` 八项引用检查（脚本本身注入三个错误验证过）
- [x] **两端契约人工核对一致**：路径 / schema / `file_path` / `reading_percentage` / `updated_at`

Dart 侧现在有**三层验证**，但仍不是 `dart analyze`：

| 层 | 手段 | 结论 |
|---|---|---|
| 语法 | `dart format --set-exit-if-changed` | ✅ 通过（首次运行就抓到 `class Result` 嵌套在 class 内，Dart 不允许——文件此前从未被编译器看过） |
| 类型 | `run_dart_typecheck.py`（桩包 + `dart run` 编译真实文件） | ✅ 通过（注入 `String` 到 `double` 参数会被精确报错） |
| 行为 | `dart_merge_tests.dart`（30 断言）+ `check_merge_integration.py` | ✅ 通过（回退空密码守卫会失败 6 条） |

`dart analyze` 仍不可行：`pub get` 要 spawn `cmd /c git`，沙箱禁止。所以**跨文件的类型错误**、
`flutter build`、以及真实合并行为仍未验证。

详见 [06-anx-reader-patch.md](06-anx-reader-patch.md)。

## 阻塞点

1. **PlatformIO 装不上** —— `pip install` 因沙箱不允许删除 pip 自己的临时目录而
   `[Errno 13] Permission denied`；`python -m venv` 的 `ensurepip` 同样失败。
   `--target` 和自定义 `TMP` 都试过。**固件整体编译与链接未跑过**，
   `lib/AnxSyncIo/` 与两个 UI 文件从未被 PlatformIO 编译。
   绕开它的部分是：`crosscompile_anx.py` 用真实 `riscv32-esp-elf` 工具链直接编译
   `lib/AnxSync` 的 12 个文件，`-Wall -Wextra` 零警告。
2. **`dart analyze` 不可行**（`pub get` 需子进程）—— 但语法、类型、行为三层已覆盖，
   见上表。
3. **无真机** —— 无法验证任何设备行为（渲染、按键、功耗、TLS、SD 写入）。
4. **git push 受限** —— MSYS `sh.exe` 在沙箱下建不了命名管道，credential helper
   起不来。全部走 GitHub MCP，本地 `reset --hard origin/<branch>` 对齐。

## 明确不做

- 设备上传 `database7.db`（会毁手机端笔记/分组/统计，且 `syncFiles()` 会删远端书）
- ESP32 上跑 SQLite（除非证明必需）
- PDF/MOBI/AZW3 原生解析（安读已统一转 EPUB）
