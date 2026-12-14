// Try a built phone app on a device (ADR-021 section 1): the device list of `GET /devices`,
// the answer of `POST /devices/connect` and of `POST /runs/{id}/install`.

/// One device that can take the app now: the factory's emulator, or a device of the
/// user's own `adb` (USB or Wi-Fi).
class Device {
  const Device({
    required this.id,
    required this.kind,
    required this.model,
    required this.state,
    this.factory = false,
  });

  factory Device.fromJson(Map<String, dynamic> j) => Device(
        id: '${j['id']}',
        kind: '${j['kind'] ?? 'usb'}',
        model: '${j['model'] ?? ''}',
        state: '${j['state'] ?? ''}',
        factory: j['factory'] == true,
      );

  /// The serial the install names (`factory-test` for the factory's emulator).
  final String id;

  /// `usb`, `wifi` or `emulator`.
  final String kind;
  final String model;

  /// `adb`'s state: `device` (ready), `unauthorized`, `offline`.
  final String state;

  /// The factory's own emulator, started with a window for the demo.
  final bool factory;

  /// The name shown: the model, else the serial.
  String get name => factory
      ? 'App Factory emulator'
      : model.isNotEmpty
          ? model
          : id;
}

List<Device> _devices(Object? v) => [
      for (final d in (v is List ? v : const <dynamic>[]))
        Device.fromJson((d as Map).cast<String, dynamic>()),
    ];

/// `GET /devices`.
class DeviceList {
  const DeviceList({required this.devices, required this.adb});

  factory DeviceList.fromJson(Map<String, dynamic> j) =>
      DeviceList(devices: _devices(j['devices']), adb: j['adb'] == true);

  final List<Device> devices;

  /// False when the engine found no `adb` of the user's own.
  final bool adb;
}

/// `POST /devices/connect`: connected or not, with the fresh list.
class ConnectResult {
  const ConnectResult({required this.ok, this.reason, this.devices = const []});

  factory ConnectResult.fromJson(Map<String, dynamic> j) => ConnectResult(
        ok: j['ok'] == true,
        reason: j['reason'] as String?,
        devices: _devices(j['devices']),
      );

  final bool ok;

  /// The engine's fixed reason, shown as sent.
  final String? reason;
  final List<Device> devices;
}

/// `POST /runs/{id}/install`.
class InstallResult {
  const InstallResult({required this.status, this.reason, this.replaces});

  factory InstallResult.fromJson(Map<String, dynamic> j) => InstallResult(
        status: '${j['status']}',
        reason: j['reason'] as String?,
        replaces: j['replaces'] as String?,
      );

  /// `installed`, `failed`, `replace` (B7: the question; nothing was done) or `refused`
  /// (the engine's 409, before anything ran).
  final String status;

  /// The engine's fixed reason (or the replace question), shown as sent.
  final String? reason;

  /// The title of the app an install would replace.
  final String? replaces;

  bool get installed => status == 'installed';
  bool get asksToReplace => status == 'replace';
}
