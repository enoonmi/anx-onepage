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
| `check_dart_invariants.py` | 静态核对 Dart 合并代码的关键守卫（CFI 不可写、时间戳严格更新、近似相等防抖） |
| `check_stub_fidelity.py` | 确认 host 测试桩不比真实头文件更宽松 |
| `check_ui_signatures.py` | 核对 UI 调用签名与固件一致 |
| `check_anx_patch.py` | 核对 anx-reader 侧补丁引用完整 |
| `check_workflows.py` | 校验 CI workflow YAML 结构 |

`check_dart_invariants.py` 存在的理由：本机没有 Dart SDK，`dart analyze` 从未跑过，
Dart 侧逻辑从未执行。`verify_contract.py` 只能证明**数据**能穿过边界，证明不了
**行为**。这个脚本读源码，断言那些一旦丢失就会静默出错的判断。
它是形状检查，不等于类型检查。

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
