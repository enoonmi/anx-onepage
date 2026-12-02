// Stub of package:anx_reader/models/book.dart
//
// Signatures copied from the real file. Fields the merge touches are non-nullable
// exactly as they are there, so a stub cannot be more permissive than the real
// model - the same rule tests/host/stubs follows on the C++ side.
class Book {
  Book({
    this.id = -1,
    this.title = '',
    this.coverPath = '',
    required this.filePath,
    this.lastReadPosition = '',
    this.readingPercentage = 0.0,
    this.author = '',
    this.isDeleted = false,
    this.rating = 0.0,
    this.groupId = -1,
    required this.createTime,
    required this.updateTime,
  });

  int id;
  String title;
  String coverPath;
  String filePath;
  String lastReadPosition;
  double readingPercentage;
  String author;
  bool isDeleted;
  double rating;
  int groupId;
  DateTime createTime;
  DateTime updateTime;

  Map<String, Object?> toMap() {
    return {
      'title': title,
      'cover_path': coverPath,
      'file_path': filePath,
      'last_read_position': lastReadPosition,
      'reading_percentage': readingPercentage,
      'author': author,
      'is_deleted': isDeleted ? 1 : 0,
      'rating': rating,
      'group_id': groupId,
      'create_time': createTime.toIso8601String(),
      'update_time': updateTime.toIso8601String(),
    };
  }
}
