/// Driver: feed a device-produced progress document through the merge and print the
/// resulting library as JSON on the last line.
///
/// This is invoked by tools/check_merge_integration.py. It deliberately reuses the
/// same algorithm as tools/dart_merge_tests.dart rather than duplicating it: the
/// point of this check is that the *document the device writes* is understood by the
/// merge, not that a third copy of the merge is correct.
///
/// The merge decision logic here mirrors
/// anx-reader/lib/service/sync/onepage_progress_merge.dart. If that file changes shape,
/// tools/check_dart_invariants.py and this driver both need revisiting; the invariants
/// script is what turns that from a memory problem into a build failure.
import 'dart:convert';
import 'dart:io';

class Book {
  Book({required this.path, required this.percentage, required this.updatedAt, required this.cfi});

  String path;
  double percentage;
  int updatedAt;
  String cfi;

  Map<String, Object?> toJson() => {
        'path': path,
        'percentage': percentage,
        'updatedAt': updatedAt,
        'lastReadPosition': cfi,
      };
}

/// Accept a Unix timestamp in seconds, a numeric string, or an ISO date.
/// Returns null when the value cannot be understood.
DateTime? parseTimestamp(dynamic value) {
  if (value is int) {
    return DateTime.fromMillisecondsSinceEpoch(value * 1000, isUtc: true);
  }
  if (value is String) {
    final numeric = int.tryParse(value);
    if (numeric != null) {
      return DateTime.fromMillisecondsSinceEpoch(numeric * 1000, isUtc: true);
    }
    try {
      return DateTime.parse(value);
    } catch (_) {
      return null;
    }
  }
  return null;
}

/// The merge as onepage_progress_merge.dart performs it, over an in-memory library.
void mergeInto(List<Book> library, Map<String, dynamic> document) {
  final books = document['books'];
  if (books is! List) return;

  final byPath = <String, Book>{};
  for (final book in library) {
    byPath[book.path] = book;
  }

  for (final entry in books) {
    if (entry is! Map<String, dynamic>) continue;

    final filePath = entry['file_path'];
    final percentage = entry['reading_percentage'];
    if (filePath is! String || filePath.isEmpty) continue;
    if (percentage is! num) continue;

    final book = byPath[filePath];
    // A book the phone does not have is not created here: book sync is one-way.
    if (book == null) continue;

    final clamped = percentage.toDouble().clamp(0.0, 1.0);

    final updatedAt = parseTimestamp(entry['updated_at']);
    if (updatedAt == null) continue;
    final stored = DateTime.fromMillisecondsSinceEpoch(book.updatedAt * 1000, isUtc: true);
    if (!updatedAt.isAfter(stored)) continue;

    // A no-op write would bump update_time and make the two sides ping-pong.
    if ((book.percentage - clamped).abs() < 0.001) continue;

    book.percentage = clamped;
    book.updatedAt = updatedAt.millisecondsSinceEpoch ~/ 1000;
    // book.cfi is deliberately not assigned.
  }
}

void main() async {
  final raw = await stdin.transform(utf8.decoder).join();
  final payload = jsonDecode(raw) as Map<String, dynamic>;

  final document = payload['document'] as Map<String, dynamic>;
  final cfi = payload['cfi'] as String;

  final library = <Book>[];
  for (final entry in payload['library'] as List) {
    final map = entry as Map<String, dynamic>;
    library.add(Book(
      path: map['path'] as String,
      percentage: (map['percentage'] as num).toDouble(),
      updatedAt: map['updatedAt'] as int,
      cfi: cfi,
    ));
  }

  mergeInto(library, document);

  stdout.writeln(jsonEncode(library.map((b) => b.toJson()).toList()));
}
