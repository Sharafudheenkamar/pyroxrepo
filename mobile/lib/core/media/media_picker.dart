import 'dart:typed_data';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:image_picker/image_picker.dart';

/// A selected photo as raw bytes (camera or gallery).
///
/// Bytes only -- the app never deals with device file paths, which
/// keeps upload logic identical for tests and production.
class PickedMedia {
  const PickedMedia({
    required this.bytes,
    required this.fileName,
    required this.mimeType,
  });

  final Uint8List bytes;
  final String fileName;
  final String mimeType;
}

/// Camera/gallery access behind an overridable provider so widget
/// tests never touch platform channels.
abstract class MediaPicker {
  /// Returns null when the user cancels the picker.
  Future<PickedMedia?> pickFromCamera();
  Future<PickedMedia?> pickFromGallery();
}

final mediaPickerProvider = Provider<MediaPicker>((ref) {
  return ImagePickerMediaPicker();
});

class ImagePickerMediaPicker implements MediaPicker {
  ImagePickerMediaPicker([ImagePicker? picker])
    : _picker = picker ?? ImagePicker();

  final ImagePicker _picker;

  // Request a bounded size so uploads stay comfortably below the
  // server's MAX_UPLOAD_SIZE (D-016); the server independently
  // validates size, format and decodability.
  static const double _maxWidth = 1920;
  static const double _maxHeight = 1920;
  static const int _imageQuality = 88;

  @override
  Future<PickedMedia?> pickFromCamera() async {
    final file = await _picker.pickImage(
      source: ImageSource.camera,
      maxWidth: _maxWidth,
      maxHeight: _maxHeight,
      imageQuality: _imageQuality,
    );
    return _toMedia(file);
  }

  @override
  Future<PickedMedia?> pickFromGallery() async {
    final file = await _picker.pickImage(
      source: ImageSource.gallery,
      maxWidth: _maxWidth,
      maxHeight: _maxHeight,
      imageQuality: _imageQuality,
    );
    return _toMedia(file);
  }

  static Future<PickedMedia?> _toMedia(XFile? file) async {
    if (file == null) return null;
    final bytes = await file.readAsBytes();
    final name = file.name.isEmpty ? 'photo.jpg' : file.name;
    return PickedMedia(
      bytes: bytes,
      fileName: name,
      mimeType: mimeForFileName(name, file.mimeType),
    );
  }

  /// Best-effort MIME type. The backend never trusts this value: it
  /// re-sniffs and decodes the bytes itself.
  static String mimeForFileName(String name, String? declared) {
    final lower = name.toLowerCase();
    if (lower.endsWith('.png')) return 'image/png';
    if (lower.endsWith('.webp')) return 'image/webp';
    if (lower.endsWith('.gif')) return 'image/gif';
    if (lower.endsWith('.jpg') || lower.endsWith('.jpeg')) {
      return 'image/jpeg';
    }
    if (declared != null && declared.isNotEmpty) return declared;
    return 'application/octet-stream';
  }
}
