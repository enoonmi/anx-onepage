// Stub of package:anx_reader/utils/log/common.dart
//
// The real AnxLog wraps a file logger and Flutter; the merge only needs the three
// levels it calls. Declaring all three means a typo such as AnxLog.warn is a type
// error here rather than a runtime NoSuchMethodError on a phone.
class AnxLog {
  static void info(Object? message) {}
  static void warning(Object? message) {}
  static void severe(Object? message) {}
}
