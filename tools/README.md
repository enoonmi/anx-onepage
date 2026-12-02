# tools/

本目录放**不烧进设备**的辅助脚本，用于在没有真机 / 私有 WebDAV 时联调协议。

## 已有

| 脚本 | 用途 | 状态 |
|---|---|---|
| `mock_webdav.py` | 纯 Python 标准库的 WebDAV 服务器，摆出安读的 `anx/` 目录结构，带 Basic Auth | ✅ 已用于端到端对拍 |

## 验证脚本（每次改动都应全部通过）

| 脚本 | 用途 |
|---|---|
| `verify_contract.py` | 跑 C++ 探针，比对固件写出与 Dart 侧读取的**数据契约**（字段名、类型、边界百分比） |
| `check_call_graph.py` | 找出「声明了却没有任何生产调用方」的公开函数——本项目最严重的两个缺陷都是这一类 |
| `check_i18n_keys.py` | 反查：代码里 `tr(STR_...)` 用到的键是否都在 `english.yaml` 里定义 |
| `check_dart_invariants.py` | 静态核对 Dart 合并代码的关键守卫（CFI 不可写、时间戳严格更新、近似相等防抖） |
| `dart_merge_tests.dart` | **可执行**的 Dart 合并逻辑测试（需 SDK，见下） |
| `run_dart_typecheck.py` | 用桩包对**真实** Dart 合并文件做类型检查 |
| `check_merge_integration.py` | **跨语言闭环**：把设备真实写出的 `progress.json` 交给 Dart 合并，断言手机侧结果 |
| `check_mock_webdav.py` | **验证 mock 本身**：钉住同步所依赖的 WebDAV 行为（Depth、collection 标记、401、404） |
| `crosscompile_anx.py` | 用真实 RISC-V 工具链交叉编译 `lib/AnxSync` |
| `check_stub_fidelity.py` | 确认 host 测试桩不比真实头文件更宽松 |
| `check_ui_signatures.py` | 核对 UI 调用签名与固件一致 |
| `check_anx_patch.py` | 核对 anx-reader 侧补丁引用完整 |
| `check_workflows.py` | 校验 CI workflow YAML 结构 |
| `check_docs_numbers.py` | **反查文档**：文档里声称的断言数与前缀能力是否与仓库一致 |

`check_dart_invariants.py` 存在的理由：`verify_contract.py` 只能证明**数据**能穿过
边界，证明不了**行为**。这个脚本读源码，断言那些一旦丢失就会静默出错的判断。
它是形状检查，不等于类型检查。

`check_i18n_keys.py` 是**反向**检查：不是问「yaml 里的键有没有被用到」，而是问
「代码用的键有没有定义」。前者是整洁问题，后者是**编译失败**——`tr(STR_X)` 只在
关键生成过时才能编过，而这个环境永远编不了整个固件，所以这种错只会暴露在有完整
工具链的机器上。

`check_merge_integration.py` 补的是**闭环缺口**：
`e2e_session.py` 证明设备写出了 `progress.json`，`dart_merge_tests.dart` 用手写
文档测合并，`verify_contract.py` 比对字段名和类型——但**没有一处让设备真实写出的
文档流进合并代码**。如果固件把 `reading_percentage` 写成字符串、或 `updated_at`
用毫秒，契约检查可能在它检查的字段上通过，而合并静默跳过每一条——「合并了零条」
和「没东西可合并」看起来一模一样。

`check_mock_webdav.py` 验证的是**其他检查所依赖的地基**：`e2e_session.py` 和
`verify_contract.py` 都只跟这个 mock 说话。如果 mock 比真实服务器宽松，那些结论
就建立在「在 Nextcloud 上会失败」的行为上——**一个对什么都答「没问题」的 mock
比没有 mock 更糟**，因为它把未知变成了虚假的确定性。22 条断言钉住了同步真正依赖
的那些行为。

`check_docs_numbers.py` 检查**文档有没有跟上代码**。它不是整洁问题：这份文档是
别人判断「哪些已验证、哪些没有」的依据。第 35 轮实测发现 roadmap 还写着「317 断言」
（实际已 626）、还写着「本机没有 Dart SDK」（实际已装并跑了三层验证）。前者让人
重做已完成的工作，后者让人以为有些事没验证——**两个方向都误导**。

它只比对数字和能力声明，判断不了「这段建议现在还是不是好建议」。

## Dart SDK（可选，但强烈建议）

完整 `dart analyze` 需要 `pub get`，而它要 spawn `cmd /c git`，沙箱禁止；
依赖链也深到 Flutter。但**语法检查不需要依赖**，且能发现致命错误：

```powershell
# 下载（约 230MB，一次性）
dart-sdk\bin\dart.exe format --output=none --set-exit-if-changed `
    anx-reader\lib\service\sync\onepage_progress_merge.dart
# exit 0/1 = 语法没问题；exit 65 = 解析失败
```

这一条命令就抓到过 `class Result` 嵌套在 class 内部——Dart 不允许，文件从未被编译过。

`dart_merge_tests.dart` 是可执行测试，把合并**决策**（不是 I/O）复制成自包含形式：

```powershell
dart-sdk\bin\dart.exe run tools\dart_merge_tests.dart    # 30 checks
```

它不验证真实文件，只验证算法与守卫。真实文件的守卫由上面的 grep 脚本盯着，
两边互补。`dart-sdk/`、`.dart-sdk-dl/`、`.pub-cache/` 已在根 `.gitignore` 中排除。

## 规划中

| 脚本 | 用途 | 状态 |
|---|---|---|
| `make_fixture.py` | 自动造最小 EPUB + 按安读规则生成哈希文件名与 `progress.json` 样例 | 待做 |
| `bridge.py` | 备选方案 B2：把 `anx/onepage/progress.json` 合并回 `database7.db` 并 PUT（若不做 B1 的安读侧 patch 则用它） | 待做 |
| `propfind_probe.py` | 打印真实 WebDAV 服务器的 PROPFIND 响应，确认 href 编码 / getlastmodified 格式差异 | 待做 |

## mock_webdav.py 用法

```powershell
# 准备目录：anx/data/file/、anx/data/cover/、anx/onepage/
python tools\mock_webdav.py --port 18080 --root tools\_fixtures --user reader --password secret

# 抓一份真实 PROPFIND 响应
curl.exe -sS -o out.xml -X PROPFIND -H "Depth: 1" -u reader:secret `
  http://127.0.0.1:18080/anx/data/file/

# 验证认证生效（应返回 401）
curl.exe -sS -o NUL -w "HTTP %{http_code}`n" -X PROPFIND -H "Depth: 1" `
  http://127.0.0.1:18080/anx/data/file/
```

支持方法：`OPTIONS` / `PROPFIND`（Depth 0、1）/ `GET` / `HEAD` / `PUT` / `DELETE` / `MKCOL`。

## 配置

复制 [.env.example](.env.example) 为 `.env` 并填写真实凭据。`.env` 已在仓库根 `.gitignore` 里排除。

## 注意

- 真实 WebDAV 的 `PROPFIND` 响应里 `<d:href>` 常带 URL 编码，且第一条是目录自身；
  `AnxPropfindParser` 已处理，目录条目通过 `isCollection` 暴露给调用方过滤。
- Nextcloud 等服务器可能返回**绝对 URL** 形式的 href，`PathMap::stripBaseUrl` 覆盖了这种情况。
- Nextcloud / 坚果云等 HTTPS 服务多为自签或私有 CA，固件侧 mbedTLS 需内置 CA。
- 别用 `curl.exe`（Windows 版）测 HTTPS —— 它走 schannel，会复现
  `SEC_E_NO_CREDENTIALS`。用 Python `requests` 或 `git -c http.sslBackend=openssl`。
