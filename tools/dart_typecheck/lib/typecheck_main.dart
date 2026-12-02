// Type-check harness: importing the merge file makes `dart run` compile it for
// real, which type-checks every statement against the stubs.
//
// Why not `dart analyze`: it starts an LSP analysis server as a child process, and
// this sandbox refuses to create child processes. `dart run` executes in one
// process, so the same compiler front end runs without spawning anything.
//
// Why not `dart compile`: same reason - it shells out to gen_kernel_aot.
import 'dart:io';

import 'package:anx_reader/dao/book.dart';
import 'package:anx_reader/models/book.dart';
import 'package:anx_reader/service/sync/onepage_progress_merge.dart';
import 'package:anx_reader/service/sync/sync_client_base.dart';

/// A client that reports "no document" so mergeFromClient takes its early path and
/// never touches the temp directory. The point is to compile the call sites, not to
/// exercise the network.
class EmptyClient implements SyncClientBase {
  @override
  Future<bool> isExist(String path) async => false;

  @override
  Future<void> downloadFile(String path, String localPath) async {}

  @override
  Future<List<Book>> nothing() async => <Book>[];
}

Future<void> main() async {
  var checks = 0;
  var failures = 0;

  void expectTrue(String label, bool condition) {
    checks++;
    if (!condition) {
      failures++;
      print('  FAIL $label');
    }
  }

  // Reference every symbol the merge uses, so a signature change in the stubs or a
  // wrong argument type in the real file becomes a compile error here.
  final result = await OnepageProgressMerge.mergeFromClient(EmptyClient());
  expectTrue('missing document reports found == false', result.found == false);
  expectTrue('missing document changes nothing', result.hasChanges == false);
  expectTrue('remotePath is the agreed path',
      OnepageProgressMerge.remotePath == 'anx/onepage/progress.json');
  expectTrue('supportedSchema is 1', OnepageProgressMerge.supportedSchema == 1);

  // mergeDocument with a well-formed entry, exercised against the stub dao.
  final merged = await OnepageProgressMerge.mergeDocument({
    'schema': 1,
    'books': [
      {'file_path': 'file/a.epub', 'reading_percentage': 0.5, 'updated_at': 2000},
    ],
  });
  expectTrue('mergeDocument returns a result', merged != null);
  expectTrue('no books in the stub library, so nothing matched', merged.applied == 0);

  // The result type is usable on its own.
  final empty = OnepageMergeResult();
  expectTrue('default result has no changes', empty.hasChanges == false);
  expectTrue('toString names the counts', empty.toString().contains('applied=0'));

  // The new DAO method must exist with these exact named arguments.
  final probe = Book(
    filePath: 'file/a.epub',
    createTime: DateTime.utc(2026),
    updateTime: DateTime.utc(2026),
  );
  await bookDao.updateReadingProgress(
    probe,
    readingPercentage: 0.25,
    updateTime: DateTime.utc(2026, 1, 2),
  );
  expectTrue('updateReadingProgress keeps the given time',
      probe.updateTime == DateTime.utc(2026, 1, 2));
  expectTrue('updateReadingProgress writes the percentage',
      probe.readingPercentage == 0.25);

  print('');
  if (failures == 0) {
    print('  $checks checks, 0 failures');
    print('\nDART TYPECHECK OK');
    exit(0);
  }
  print('  $checks checks, $failures failures');
  print('\nDART TYPECHECK FAILED');
  exit(1);
}
