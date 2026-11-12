/// Typed model for the PyroX user profile (`GET /api/v1/me/`).
class User {
  const User({
    required this.id,
    required this.email,
    required this.firstName,
    required this.lastName,
    required this.role,
    required this.phone,
    required this.privacyConsent,
  });

  final int id;
  final String email;
  final String firstName;
  final String lastName;
  final String role;
  final String phone;
  final bool privacyConsent;

  factory User.fromJson(Map<String, dynamic> json) {
    return User(
      id: (json['id'] as num?)?.toInt() ?? 0,
      email: json['email'] as String? ?? '',
      firstName: json['first_name'] as String? ?? '',
      lastName: json['last_name'] as String? ?? '',
      role: json['role'] as String? ?? 'citizen',
      phone: json['phone'] as String? ?? '',
      privacyConsent: json['privacy_consent'] as bool? ?? false,
    );
  }

  Map<String, dynamic> toJson() => {
    'id': id,
    'email': email,
    'first_name': firstName,
    'last_name': lastName,
    'role': role,
    'phone': phone,
    'privacy_consent': privacyConsent,
  };

  String get displayName {
    final name = '$firstName $lastName'.trim();
    return name.isEmpty ? email : name;
  }

  bool get isAdministrator => role == 'administrator';
  bool get isCollector => role == 'collector';
  bool get isPlantManager => role == 'plant_manager';

  User copyWith({
    int? id,
    String? email,
    String? firstName,
    String? lastName,
    String? role,
    String? phone,
    bool? privacyConsent,
  }) {
    return User(
      id: id ?? this.id,
      email: email ?? this.email,
      firstName: firstName ?? this.firstName,
      lastName: lastName ?? this.lastName,
      role: role ?? this.role,
      phone: phone ?? this.phone,
      privacyConsent: privacyConsent ?? this.privacyConsent,
    );
  }

  @override
  bool operator ==(Object other) =>
      other is User && other.id == id && other.email == email;

  @override
  int get hashCode => Object.hash(id, email);
}
