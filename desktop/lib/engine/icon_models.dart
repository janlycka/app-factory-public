// An icon for every built phone app (ADR-021 section 4): what the result approval's
// `icon` says (`IconInfo`), and `GET /settings/icon-models` (`IconModels`).

/// The run's icon as the result approval shows it: whether the app has a drawn icon, the
/// model that drew it, its cost, and the engine's line when there is none (or a new one
/// failed).
class IconInfo {
  const IconInfo({
    required this.drawn,
    this.model,
    this.costUsd,
    this.costStatus,
    this.line,
    this.sha256,
  });

  factory IconInfo.fromJson(Map<String, dynamic> j) => IconInfo(
        drawn: j['drawn'] == true,
        model: j['model'] as String?,
        costUsd: (j['cost_usd'] as num?)?.toDouble(),
        costStatus: j['cost_status'] as String?,
        line: j['line'] as String?,
        sha256: j['sha256'] as String?,
      );

  /// The `icon` of a pending result payload, or null when there is none.
  static IconInfo? of(Map<String, dynamic>? pending) {
    final v = pending?['icon'];
    return v is Map ? IconInfo.fromJson(v.cast<String, dynamic>()) : null;
  }

  final bool drawn;
  final String? model;
  final double? costUsd;

  /// `local`, `reported`, `estimate`, `unknown`, or null (kept from the app, or no call).
  final String? costStatus;

  /// The engine's fixed line, shown as sent.
  final String? line;

  /// The image's sha256: a new one means a new picture to fetch.
  final String? sha256;

  /// "Drawn by openai/gpt-image-2 · $0.04" and the like.
  String get words {
    if (!drawn) return line ?? "The app keeps Flutter's icon.";
    if (model == null) return "The app's own icon, kept from its last delivery.";
    return 'Drawn by $model · ${costWords(costUsd, costStatus)}';
  }
}

/// An icon's cost in words: "$0 (local)", "$0.04", "cost unknown (counted as $0.50)".
String costWords(double? usd, String? status) {
  if (status == 'local') return r'$0 (local)';
  if (usd == null) return r'cost unknown (counted as $0.50)';
  final digits = usd > 0 && usd < 0.01 ? 4 : 2;
  return '\$${usd.toStringAsFixed(digits)}';
}

/// One image model of the server; `jpeg` when it sent a JPEG for an icon before.
class ImageModel {
  const ImageModel(this.id, {this.jpeg = false});

  final String id;
  final bool jpeg;
}

/// `GET /settings/icon-models`.
class IconModels {
  const IconModels({
    required this.models,
    this.model,
    this.defaultModel,
    this.fromSettings = false,
    this.fromEnv = false,
    this.answered = true,
    this.line,
  });

  factory IconModels.fromJson(Map<String, dynamic> j) => IconModels(
        models: [
          for (final m in (j['models'] is List ? j['models'] as List : const <dynamic>[]))
            if (m is Map)
              ImageModel('${m['id']}', jpeg: m['jpeg'] == true),
        ],
        model: j['model'] as String?,
        defaultModel: j['default'] as String?,
        fromSettings: j['source'] == 'settings',
        fromEnv: j['source'] == 'env',
        answered: j['answered'] != false,
        line: j['line'] as String?,
      );

  final List<ImageModel> models;

  /// The model a run uses now (the choice, else the default).
  final String? model;
  final String? defaultModel;
  final bool fromSettings;

  /// Named by `FACTORY_IMAGE_MODEL` in `.env` (M24 C3): no choice here.
  final bool fromEnv;

  /// False when the model server did not answer.
  final bool answered;

  /// The engine's line when there is no image model.
  final String? line;
}

/// A model's name in the picker, with the JPEG note.
String imageModelLabel(ImageModel m, {String? defaultModel}) {
  final parts = [
    m.id,
    if (m.id == defaultModel) '(default)',
    if (m.jpeg) '— sent a JPEG before, which cannot be used',
  ];
  return parts.join(' ');
}
