# 交接状态（HANDOVER）

> 写于第 40 轮（最后一轮）。这份文档回答一个问题：**现在这个东西能做什么，
> 以及凭什么这么说。**

## 一句话

Anx Reader 的 WebDAV 书籍单向同步与阅读进度双向同步，在 OnePage(ESP32-C61)
固件上**已实现并有 2363 条本机断言覆盖**，但**从未在真机上运行过**，
固件的整体编译链接也从未跑过。

## 交付物清单

| 目标要求 | 位置 | 状态 |
|---|---|---|
| `AnxWebDavClient`（含 `AnxCredentialStore`） | `firmware/lib/AnxSyncIo/` | ✅ 桩编译验证 |
| PROPFIND 解析 | `firmware/lib/AnxSync/AnxPropfindParser.*` | ✅ 真编译 + 单测 |
| 进度桥接 | `firmware/lib/AnxSync/AnxProgressBridge.*` 等 | ✅ 真编译 + 单测 |
| 设置入口 | `firmware/src/activities/settings/AnxSync*Activity.*` | ⚠️ 引用检查，未编译 |
| mock WebDAV | `tools/mock_webdav.py` | ✅ 端到端对拍 + 自身契约测试 |
| 纯逻辑单测 | `firmware/tests/host/`（18 个文件） | ✅ 2363 断言全过 |
| anx-reader 侧补丁 | `anx-reader/lib/service/sync/onepage_progress_merge.dart` | ⚠️ 三层验证，非 `dart analyze` |

九项全部存在，且都能被独立验证。

## 三个仓库

| 仓库 | 分支 | 内容 |
|---|---|---|
| `D:\code\anx-onepage` | main | 集成仓库：文档、工具、协调 |
| `D:\code\anx-onepage\firmware` | main | `crosspoint-onepage` fork，固件实现 |
| `D:\code\anx-onepage\anx-reader` | develop | `anx-reader` fork，手机侧合并补丁 |

`firmware/` 与 `anx-reader/` 在父仓库 `.gitignore` 里，是独立 git 仓库。

## 验证分层：每一层证明什么

这是本文档最重要的部分。**不要把某一层的结论当成另一层的**。

| 层 | 手段 | 证明了什么 | **没有**证明什么 |
|---|---|---|---|
| 1. 纯逻辑 | 2363 条 host 断言 | 解析、规划、进度换算、编码边界正确 | 不涉及任何 I/O |
| 2. 交叉编译 | 真实 `riscv32-esp-elf` GCC 14.2，12 个文件 | `lib/AnxSync` 能在目标架构编译，零警告 | 不链接、不运行 |
| 3. IO 层桩编译 | `check_io_layer.py`，MSVC + 桩 | `AnxWebDavClient` / `AnxCredentialStore` / `AnxProgressStore` 语法与类型正确 | 桩不是真工具链；**故意让网络/存储调用失败** |
| 4. UI 静态检查 | 引用 + 签名检查 | 两个 Activity 用到的符号都存在且签名匹配 | 编译器没看过这两万字节 |
| 5. 端到端 | `e2e_session.py` + mock WebDAV | PROPFIND→解析→规划→GET→PUT 全链路，以及三条安全约束 | mock 不是真服务器 |
| 6. Dart | 语法 + 类型（桩包）+ 行为（`dart_merge_tests.dart`） | 合并文件能被解析、类型正确、算法正确 | 不是 `dart analyze`；跨文件类型未查 |

**执行全部十八项**见 `tools/README.md`。每项都会打印一行 `... OK`。

## 三条安全约束（不可违反）

| 约束 | 违反的后果 | 谁在守 |
|---|---|---|
| 不写 `anx/database*.db` | 覆盖手机端笔记/分组/统计 | `e2e_session.py` + `check_remote_safety.py` |
| 不写 `anx/data/file` 或 `anx/data/cover` | `syncFiles()` 会剪掉设备加的书 | 同上 |
| 不发 `MKCOL` / `DELETE` | #890 ZSpace 返非标准 201；#912 部分服务器拒绝 | `check_remote_safety.py` |

设备只发 `{GET, PROPFIND, PUT}`，只写 `anx/onepage/progress.json`。

## 进度同步的六条决策（都有测试锁定）

| 决策 | 理由 |
|---|---|
| 只传 `reading_percentage` | CFI 由 foliate-js 产生，设备生成不了；写进去会毁掉手机的精确位置 |
| 边界百分比归到**下一章第一页** | 章末与下章首是同一点，单 float 分不开 |
| 时间戳相同则**手机赢** | 设备时钟可能陈旧 |
| 相差 <0.1% 视为相同 | 防两台设备舍入差异来回抖动 |
| 设备**不造** phone 没有的条目 | 可能是旁加载或手机已删，猜错都错 |
| 位置真变了才更新时间戳 | 否则每次唤醒都标记整库已改，上传洪泛 |

## 三个阻塞点（在本环境内无法解决）

1. **PlatformIO 装不上** —— `pip install` 因沙箱不允许删除 pip 自己的临时目录而
   `[Errno 13] Permission denied`；`python -m venv` 的 `ensurepip` 同样失败。
   **后果：固件整体编译与链接从未运行**，`lib/AnxSyncIo/` 与两个 UI 文件
   从未被真实工具链编译过。
2. **`dart analyze` 不可行** —— `pub get` 要 spawn `cmd /c git`，沙箱禁止。
   **后果：跨文件类型错误未查**，`flutter build` 未试。
3. **无真机** —— **后果：一切设备行为未验证**：渲染、按键、TLS 握手、
   SD 写入、功耗。

## 三轮 fuzz 战役：找到的三个真 bug

第 37–39 轮从「手写用例覆盖有人想到的输入」转向主动寻找**没人想到的输入**。
三个都是同一形状：不可信字段 → 未校验 → 进入决策逻辑 → 静默错误行为。

| 字段 | 未校验的后果 | 修法 |
|---|---|---|
| journal `percentage` | 损坏的 float 位解出 NaN/无穷/越界，写进书的位置文件 | 校验 `[0,1]`，新增 `DecodeStatus::Corrupt` |
| `updatedAt`（journal + JSON） | 盖 `INT64_MAX` 的记录**永远赢**，那本书再不同步；负数**永远输**。JSON 侧还有 double→int64 的**未定义行为** | 两个解码器套用 `[0, 2100-01-01]` |
| PROPFIND `contentLength` | 20 位数字 → **有符号溢出（UB）**；书每次重下或永不更新 | 乘法**之前**检查，越界回落 0 |

三者都不会让任何测试失败——因为测试用例都是「合理输入」。

## 一个诚实的补充：代码里的已知缺口

- **没有「清空全部凭据」** —— 第 36 轮加了「Clear saved password」单行，
  但 `AnxCredentialStore::clear()` 没有暴露到界面。
- **mock 的 `Depth: infinity`** —— 代码把任何非 `"0"` 当 `1`。真实 WebDAV 里
  `infinity` 是递归的。不影响当前验证（客户端只发 `Depth: 1`），记录未修。
- **`bytesToDownload` 对超大书库** —— 每条长度有上限后仍然累加，
  200 本 × 512MB 已在测试里验证非负，但没有理论边界证明。

## 新增一个模块前该做什么

1. 纯逻辑放 `lib/AnxSync/`，I/O 放 `lib/AnxSyncIo/`
2. 写 host 测试；运行 `run_tests.ps1`
3. 运行 `check_call_graph.py` —— 它会告诉你有没有写了却没人调用的公开函数
   （本项目两次「半个功能静默失效」都是这一类）
4. 若新增 `tr(STR_*)`，运行 `check_i18n_keys.py`
5. 若改了数字声明，运行 `check_docs_numbers.py`

## 最短的上手路径

```powershell
cd D:\code\anx-onepage\firmware
powershell -ExecutionPolicy Bypass -File tests\host\run_tests.ps1    # 2363 断言
cd ..
python tools\crosscompile_anx.py                                     # 真实 RISC-V 编译
python tools\e2e_session.py                                          # 端到端 + 安全约束
```

三条都通过，改动就是安全的——**在本机能力范围内**。
