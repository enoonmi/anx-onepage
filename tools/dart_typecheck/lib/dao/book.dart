// Stub of package:anx_reader/dao/book.dart
//
// Signatures copied from the real BookDao. The point of the type-check is that the
// merge calls these with the right argument types, so the stub must declare the same
// parameter lists - a narrower stub would hide a real mismatch.
import '../../models/book.dart';

class BookDao {
  /// Real signature: `Future<List<Book>> selectBooks({bool includeDeleted = true})`
  Future<List<Book>> selectBooks({bool includeDeleted = true}) async => <Book>[];

  /// Real signature: `Future<void> updateBook(Book book)` - stamps updateTime.
  Future<void> updateBook(Book book) async {}

  /// Real signature: named arguments, both required.
  ///
  /// The body mirrors the real implementation's in-memory effect (assign the two
  /// fields) so the harness can assert it. The real one then writes those two
  /// columns; the DB write is irrelevant to type checking and is skipped here.
  Future<void> updateReadingProgress(
    Book book, {
    required double readingPercentage,
    required DateTime updateTime,
  }) async {
    book.readingPercentage = readingPercentage;
    book.updateTime = updateTime;
  }
}

final bookDao = BookDao();
