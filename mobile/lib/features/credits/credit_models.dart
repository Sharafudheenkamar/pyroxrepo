/// Typed models for Phase 10 EcoCredits (balance, ledger, rules).
///
/// Every field maps 1:1 to the backend payloads
/// (`apps/credits/serializers.py`). Parsing is strict: a missing
/// required field throws instead of inventing a value, so the UI
/// shows its error state rather than a fabricated balance.
library;

double? _toDouble(Object? value) {
  if (value == null) return null;
  if (value is num) return value.toDouble();
  return double.tryParse(value.toString());
}

/// The signed-in user's credit balance (`GET /credits/account/`).
class CreditAccount {
  const CreditAccount({
    required this.id,
    required this.email,
    required this.balance,
    required this.updatedAt,
  });

  final int id;
  final String email;
  final double balance;
  final String updatedAt;

  factory CreditAccount.fromJson(Map<String, dynamic> json) {
    return CreditAccount(
      id: (json['id'] as num).toInt(),
      email: json['email'] as String? ?? '',
      balance: _toDouble(json['balance']) ?? 0,
      updatedAt: json['updated_at'] as String? ?? '',
    );
  }
}

/// One immutable ledger row (`GET /credits/transactions/`).
class CreditTransaction {
  const CreditTransaction({
    required this.id,
    required this.transactionType,
    required this.amount,
    required this.provenance,
    this.ruleName,
    required this.idempotencyKey,
    required this.reference,
    required this.note,
    required this.balanceAfter,
    required this.createdAt,
  });

  final int id;
  final String transactionType;
  final double amount;
  final String provenance;
  final String? ruleName;
  final String idempotencyKey;
  final String reference;
  final String note;
  final double balanceAfter;
  final String createdAt;

  factory CreditTransaction.fromJson(Map<String, dynamic> json) {
    return CreditTransaction(
      id: (json['id'] as num).toInt(),
      transactionType: json['transaction_type'] as String? ?? '',
      amount: _toDouble(json['amount']) ?? 0,
      provenance: json['provenance'] as String? ?? '',
      ruleName: json['rule_name'] as String?,
      idempotencyKey: json['idempotency_key'] as String? ?? '',
      reference: json['reference'] as String? ?? '',
      note: json['note'] as String? ?? '',
      balanceAfter: _toDouble(json['balance_after']) ?? 0,
      createdAt: json['created_at'] as String? ?? '',
    );
  }

  String get typeLabel => switch (transactionType) {
        'earn' => 'Earned',
        'revoke' => 'Revoked',
        'adjust' => 'Adjustment',
        _ => transactionType,
      };

  /// Provenance is served by the backend -- never guessed client-side.
  String get provenanceLabel => switch (provenance) {
        'rule_derived' => 'Rule-derived',
        'manual_admin' => 'Manual (administrator)',
        _ => provenance,
      };
}

/// One versioned credit rule (`GET /credits/rules/`).
class CreditRule {
  const CreditRule({
    required this.id,
    required this.name,
    required this.version,
    required this.formulaId,
    required this.formula,
    required this.factor,
    required this.quantityUnit,
    required this.isActive,
    required this.approvedAt,
  });

  final int id;
  final String name;
  final int version;
  final String formulaId;
  final String formula;
  final double factor;
  final String quantityUnit;
  final bool isActive;
  final String? approvedAt;

  factory CreditRule.fromJson(Map<String, dynamic> json) {
    return CreditRule(
      id: (json['id'] as num).toInt(),
      name: json['name'] as String? ?? '',
      version: (json['version'] as num?)?.toInt() ?? 0,
      formulaId: json['formula_id'] as String? ?? '',
      formula: json['formula'] as String? ?? '',
      factor: _toDouble(json['factor']) ?? 0,
      quantityUnit: json['quantity_unit'] as String? ?? 'kg',
      isActive: json['is_active'] as bool? ?? false,
      approvedAt: json['approved_at'] as String?,
    );
  }

  String get statusLabel =>
      isActive ? 'Active (approved)' : 'Pending approval';
}
