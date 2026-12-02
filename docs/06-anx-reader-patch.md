# anx-reader 侧补丁

## 两个 commit

在 [enoonmi/anx-reader@develop](https://github.com/enoonmi/anx-reader/tree/develop)：

| commit | 内容 |
|---|---|
| `3af1d38a` | 新增 `lib/service/sync/onepage_progress_merge.dart`（217 行） |
| `e2740d20` | `sync.dart` 接线（+17 行，0 删除） |
| `5748806f` | 修 `class Result` 嵌套在 class 内（无法编译）+ 空时间戳绕过守卫 |
| `85954b5a` | 改用 `updateReadingProgress`，保留设备时间戳 |

## 为什么需要补丁

安读自己的同步把 `database*.db` 当成全世界：上传快照或整体替换本地文件，
`syncFiles()` 还会删掉不在 `tb_books` 里的远端书。所以设备**不能**加入那个协议——
要么覆盖手机书库，要么自己被抹掉。

设备改写到独立路径：

```
anx/onepage/progress.json
```

它在 `anx/data/` 之外，`syncFiles()` 不碰；也不叫 `database*.db`，
`determineSyncDirection()` 不会误认为数据库。补丁读这个文件，把百分比合并进去。

## 合并什么

只合并 `reading_percentage`。`tb_books.last_read_position` 是 foliate-js 产生的
EPUB CFI —— 设备没有 DOM，产生不了，所以**从不赋值**。这样手机保留精确位置，
百分比只用于显示和粗略定位。

## 冲突

文档带每本书的 `updated_at`。只有严格更新时才应用，所以久放的设备不能把手机拖回去。

**空或无法解析的 `updated_at` 视为「无法证明更新」，跳过。** 这一条是第 23 轮
补的：原写法 `if (updatedAt != null && !updatedAt.isAfter(...))` 在 null 时整个条件
为假，条目**被应用**——一个畸形时间戳就能静默关掉整个保护。

## 验证

`dart analyze` 仍然跑不了：`pub get` 要 spawn `cmd /c git`，沙箱禁止。但 Dart SDK
后来装上了（3.14.2，`.dart-sdk/`，已在 `.gitignore`），所以有**三层验证**：

| 层 | 命令 | 抓到过什么 |
|---|---|---|
| 语法 | `dart format --output=none --set-exit-if-changed <file>` | **`class Result` 嵌套在 class 内部** —— Dart 不允许，这个文件此前从未被编译器看过 |
| 类型 | `python tools/run_dart_typecheck.py` | 真实合并文件对桩包编译；注入 `String` 到 `double` 参数被精确报错 |
| 行为 | `dart run tools/dart_merge_tests.dart` | 30 断言；回退空密码守卫会失败 6 条 |
| 跨语言 | `python tools/check_merge_integration.py` | 设备写出的 `progress.json` 流进合并后的手机侧结果；把 `file_path` 改成 `filePath` 会让书籍停在旧值 |

另外还有 `tools/check_anx_patch.py` 的静态引用检查：

| 检查项 | 目的 |
|---|---|
| `package:anx_reader/...` import 都能解析 | 抓错路径/改名 |
| `AnxLog.*` 方法存在 | 抓拼错的方法名 |
| `bookDao.*` 方法存在 | 同上 |
| `SyncClientBase.*` 方法存在 | 特别是 `readFile` 不存在，只能 `downloadFile` |
| 每个 `book.<field> =` 都对应真实字段 | 抓改名/臆造字段 |
| `lastReadPosition` 从未被赋值 | 这是与手机的核心契约 |
| merge 真的接进了 `sync.dart` | 否则是死代码 |
| 远端路径与固件 `PathMap::remoteProgressPath()` 一致 | 两端路径必须相同 |

**检查脚本本身被验证过**：注入三个错误（假方法 `updateBookTypo`、假字段
`readingPercentageTypo`、非法写 `lastReadPosition`），三个全部被抓到。

```
ANX PATCH REFERENCE CHECK OK
DART INVARIANTS OK
DART TYPECHECK OK
MERGE INTEGRATION OK
```

## 仍然未验证

- **跨文件的类型错误** —— `dart analyze` 要解析整个包；桩包只覆盖合并文件用到的那几个符号。
- **`flutter build`** —— 没有 Flutter SDK。
- **真机上的实际合并行为** —— 需要在手机上跑一次真实同步才能确认。

## 一个实现细节值得说明

`SyncClientBase` **没有** 「把文件读进内存」 的接口，只有 `downloadFile`。
所以文档先下载到临时目录再读，读完全文后尽力删除。这份文档只有几百字节，
多一跳没有代价。这是看接口时发现的，不是猜的。

## 另一个：`updateBook` 会覆盖 `update_time`

`BookDao.updateBook()` 在写库前无条件执行 `book.updateTime = DateTime.now()`。
合并代码原来是先赋值设备时间戳、再调 `updateBook`，于是那个赋值**被立刻抹掉**。

两个后果：每次合并后书都「刚被修改」，而 `selectBooks` 按 `update_time DESC` 排序，
书库顺序被打乱；手机的条目永远比设备新，设备的位置再也赢不了。

修法是新增 `BookDao.updateReadingProgress()`，只写 `reading_percentage` 和
`update_time` 两列、保留传入时间戳。`updateBook` 保持原样——应用内编辑确实该用「现在」。
