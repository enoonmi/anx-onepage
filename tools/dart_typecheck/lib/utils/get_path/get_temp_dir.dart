// Stub of package:anx_reader/utils/get_path/get_temp_dir.dart
//
// Real signature: `Future<Directory> getAnxTempDir()`, returning dart:io's Directory.
// The merge uses `.path` on the result, so the return type has to be Directory for
// that to type-check.
import 'dart:io';

Future<Directory> getAnxTempDir() async => Directory.systemTemp;
