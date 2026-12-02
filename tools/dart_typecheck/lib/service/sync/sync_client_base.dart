// Stub of package:anx_reader/service/sync/sync_client_base.dart
//
// Only the methods the merge calls. The real class extends a Dio-backed
// downloader; that is irrelevant to whether these call sites type-check.
import '../../models/book.dart';

abstract class SyncClientBase {
  /// Real signature: `Future<bool> isExist(String path)`
  Future<bool> isExist(String path);

  /// Real signature: `Future<void> downloadFile(String path, String localPath)`
  Future<void> downloadFile(String path, String localPath);

  /// Present so a future call is caught by the stub rather than the real build.
  Future<List<Book>> nothing();
}
