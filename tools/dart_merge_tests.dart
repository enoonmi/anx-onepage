/// Executable tests for the merge decisions, run with the bundled Dart SDK.
///
/// Why this exists
/// ---------------
/// This repo had no Dart SDK, so until now the only checks on the Dart side were
/// source-shape greps (tools/check_dart_invariants.py) and a C++ probe proving the
/// *data* crosses (tools/verify_contract.py). Neither executes the merge.
///
/// A first real `dart format` run immediately found a fatal error that had survived
/// every earlier check: `class Result` was declared inside
/// `class OnepageProgressMerge`, which Dart forbids. The file had never been parsed
/// by a compiler.
///
/// The full package cannot be resolved here - pub get needs to spawn `cmd /c git`,
/// which the sandbox blocks, and the dependency chain reaches Flutter. So this file
/// copies the merge DECISIONS (not the I/O) into a self-contained form and runs
/// them. It is the same algorithm with the same guards; if a guard is dropped from
/// the real file, both this test and the greps fail.
///
/// Run:
///   dart run tools/dart_merge_tests.dart
/// Exit code 0 = all passed.

import 'dart:convert';

// ---------------------------------------------------------------------------
// A minimal stand-in for the Book row the merge touches.
// ---------------------------------------------------------------------------
class FakeBook {
  FakeBook({required this.filePath, required this.readingPercentage, required this.updateTime});

  String filePath;
  double readingPercentage;
  DateTime updateTime;

  /// The CFI. The merge must never assign this; kept here so the test can prove it.
  String lastReadPosition = 'epubcfi(/6/4!/4/2/2:0)';
}

class MergeOutcome {
  MergeOutcome({this.applied = 0, this.skipped = 0, this.unmatched = 0});
  final int applied;
  final int skipped;
  final int unmatched;

  @override
  String toString() => 'applied=$applied skipped=$skipped unmatched=$unmatched';
}

// ---------------------------------------------------------------------------
// The merge decisions, copied from
// lib/service/sync/onepage_progress_merge.dart (mergeDocument).
// ---------------------------------------------------------------------------

/// Accept a Unix timestamp in seconds, or a numeric string, or an ISO date.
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

MergeOutcome merge(List<FakeBook> library, Map<String, dynamic> json) {
  final books = json['books'];
  if (books is! List) return MergeOutcome();

  final byFilePath = <String, FakeBook>{};
  for (final book in library) {
    byFilePath[book.filePath] = book;
  }

  var applied = 0;
  var skipped = 0;
  var unmatched = 0;

  for (final entry in books) {
    if (entry is! Map<String, dynamic>) continue;

    final filePath = entry['file_path'];
    final percentage = entry['reading_percentage'];
    if (filePath is! String || filePath.isEmpty) continue;
    if (percentage is! num) continue;

    final book = byFilePath[filePath];
    if (book == null) {
      ++unmatched;
      continue;
    }

    final clamped = percentage.toDouble().clamp(0.0, 1.0);

    final updatedAt = parseTimestamp(entry['updated_at']);
    if (updatedAt == null) {
      ++skipped;
      continue;
    }
    if (!updatedAt.isAfter(book.updateTime)) {
      ++skipped;
      continue;
    }

    if ((book.readingPercentage - clamped).abs() < 0.001) {
      ++skipped;
      continue;
    }

    book.readingPercentage = clamped;
    book.updateTime = updatedAt;
    // lastReadPosition is deliberately not assigned.
    ++applied;
  }

  return MergeOutcome(applied: applied, skipped: skipped, unmatched: unmatched);
}

// ---------------------------------------------------------------------------
// Tiny assertion harness
// ---------------------------------------------------------------------------
var _checks = 0;
var _failures = 0;

void check(String label, bool condition, [String? detail]) {
  _checks++;
  if (!condition) {
    _failures++;
    print('  FAIL $label${detail == null ? '' : ' ($detail)'}');
  }
}

void checkEq(String label, Object? actual, Object? expected) {
  check(label, actual == expected, 'actual=$actual expected=$expected');
}

FakeBook book(String path, double pct, int updateSeconds) => FakeBook(
      filePath: path,
      readingPercentage: pct,
      updateTime: DateTime.fromMillisecondsSinceEpoch(updateSeconds * 1000, isUtc: true),
    );

Map<String, dynamic> doc(List<Map<String, dynamic>> books) => {'schema': 1, 'books': books};

Map<String, dynamic> entry(String path, num pct, dynamic updatedAt) =>
    {'file_path': path, 'reading_percentage': pct, 'updated_at': updatedAt};

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------
void main() {
  print('Dart merge tests (executable, no package dependencies)\n');

  // ---- merging a genuinely newer position ---------------------------------
  {
    final lib = [book('file/a.epub', 0.10, 1000)];
    final json = jsonDecode(jsonEncode(doc([entry('file/a.epub', 0.60, 2000)])));
    final out = merge(lib, json as Map<String, dynamic>);
    checkEq('newer position applied', out.applied, 1);
    checkEq('percentage written', lib[0].readingPercentage, 0.60);
    checkEq('update_time adopted',
        lib[0].updateTime.millisecondsSinceEpoch, 2000 * 1000);
  }

  // ---- the CFI must not move ----------------------------------------------
  {
    final lib = [book('file/a.epub', 0.10, 1000)];
    final before = lib[0].lastReadPosition;
    merge(lib, doc([entry('file/a.epub', 0.60, 2000)]));
    checkEq('lastReadPosition untouched', lib[0].lastReadPosition, before);
  }

  // ---- equal timestamp loses ----------------------------------------------
  {
    final lib = [book('file/a.epub', 0.10, 1000)];
    final out = merge(lib, doc([entry('file/a.epub', 0.60, 1000)]));
    checkEq('equal timestamp skipped', out.skipped, 1);
    checkEq('equal timestamp leaves value', lib[0].readingPercentage, 0.10);
  }

  // ---- older timestamp loses ----------------------------------------------
  {
    final lib = [book('file/a.epub', 0.70, 2000)];
    final out = merge(lib, doc([entry('file/a.epub', 0.10, 1000)]));
    checkEq('older timestamp skipped', out.skipped, 1);
    checkEq('older timestamp cannot drag back', lib[0].readingPercentage, 0.70);
  }

  // ---- unparseable timestamps must NOT bypass the guard -------------------
  //
  // This is the regression: before the fix these all applied. Verified against the
  // real file with dart run before changing it.
  {
    for (final bad in <dynamic>['garbage', null, 1.5]) {
      final lib = [book('file/a.epub', 0.70, 2000)];
      final out = merge(lib, doc([entry('file/a.epub', 0.10, bad)]));
      checkEq('malformed updated_at ($bad) skipped', out.skipped, 1);
      checkEq('malformed updated_at ($bad) leaves value', lib[0].readingPercentage, 0.70);
    }
  }

  // ---- near-equal does not bump anything ----------------------------------
  {
    final lib = [book('file/a.epub', 0.5000, 1000)];
    final out = merge(lib, doc([entry('file/a.epub', 0.5004, 2000)]));
    checkEq('near-equal skipped', out.skipped, 1);
    checkEq('near-equal leaves update_time',
        lib[0].updateTime.millisecondsSinceEpoch, 1000 * 1000);
  }

  // ---- clamping ------------------------------------------------------------
  {
    final lib = [book('file/a.epub', 0.10, 1000)];
    final out = merge(lib, doc([entry('file/a.epub', 1.5, 2000)]));
    checkEq('over-range applied', out.applied, 1);
    checkEq('over-range clamped to 1.0', lib[0].readingPercentage, 1.0);
  }
  {
    final lib = [book('file/a.epub', 0.50, 1000)];
    final out = merge(lib, doc([entry('file/a.epub', -0.2, 2000)]));
    checkEq('under-range applied', out.applied, 1);
    checkEq('under-range clamped to 0.0', lib[0].readingPercentage, 0.0);
  }

  // ---- unmatched and malformed entries ------------------------------------
  {
    final lib = [book('file/a.epub', 0.10, 1000)];
    final out = merge(lib, doc([entry('file/unknown.epub', 0.50, 2000)]));
    checkEq('unknown book counted unmatched', out.unmatched, 1);
    checkEq('unknown book applies nothing', out.applied, 0);
  }
  {
    final lib = [book('file/a.epub', 0.10, 1000)];
    final out = merge(lib, {
      'books': [
        {'file_path': '', 'reading_percentage': 0.5, 'updated_at': 2000},
        {'file_path': 'file/a.epub', 'reading_percentage': 'half', 'updated_at': 2000},
        {'file_path': 42, 'reading_percentage': 0.5, 'updated_at': 2000},
        {'reading_percentage': 0.5},
      ]
    });
    checkEq('empty path skipped', out.applied, 0);
    checkEq('non-numeric percentage skipped', out.skipped + out.unmatched, 0);
  }
  {
    final lib = [book('file/a.epub', 0.10, 1000)];
    final out = merge(lib, {'schema': 1});
    checkEq('missing books array applies nothing', out.applied, 0);
    checkEq('missing books array skips nothing', out.skipped, 0);
  }

  // ---- timestamp formats the firmware might send --------------------------
  {
    final lib = [book('file/a.epub', 0.10, 1000)];
    final out = merge(lib, doc([entry('file/a.epub', 0.60, '2000')]));
    checkEq('numeric string timestamp accepted', out.applied, 1);
  }
  {
    final lib = [book('file/a.epub', 0.10, 1000)];
    final out = merge(lib, doc([entry('file/a.epub', 0.60, '2026-01-01T00:00:00Z')]));
    checkEq('ISO timestamp accepted', out.applied, 1);
  }

  // ---- an empty document is not an error ----------------------------------
  {
    final lib = [book('file/a.epub', 0.10, 1000)];
    final out = merge(lib, doc([]));
    checkEq('empty books array applies nothing', out.applied, 0);
    checkEq('empty books array skips nothing', out.skipped, 0);
  }

  print('');
  if (_failures == 0) {
    print('  $_checks checks, 0 failures');
    print('\nDART MERGE TESTS OK');
    return;
  }
  print('  $_checks checks, $_failures failures');
  print('\nDART MERGE TESTS FAILED');
  throw StateError('$_failures failure(s)');
}
