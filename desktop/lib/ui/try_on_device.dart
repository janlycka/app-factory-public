// "Try it on a device" (ADR-021 section 1): on the result approval and on a delivered
// app's page, the devices that can take a phone app now (the factory's emulator, with a
// window, and the user's own phones over USB or Wi-Fi debugging), Refresh, "Connect over
// Wi-Fi" (one `address:port` field), Install per device, the replace question (B7: every
// factory app has one id), progress while the engine builds and installs, and the result
// line. Nothing is installed unless Install is pressed. The engine's reasons are shown as
// sent. A web app shows nothing here.
import 'package:material_ui/material_ui.dart';

import '../engine/device_models.dart';
import '../engine/engine_client.dart';
import 'document_page.dart';
import 'help.dart';

const tryTitle = 'Try it on a device';
const pairingNote = 'A phone on Wi-Fi debugging is paired once in a terminal '
    '(adb pair address:port, then the code the phone shows). This page does not take '
    'pairing codes.';
const noAdbNote = 'No adb of your own was found, so only the App Factory emulator is '
    'listed. Set ANDROID_HOME or put adb on PATH, then press Refresh.';
const noDevicesNote = 'No device can take the app now. Plug in a phone with USB '
    'debugging on, or connect one over Wi-Fi, then press Refresh.';
const noRouteNote = 'This engine cannot install on devices.';
const badAddressNote = 'Type an address and a port, like 192.168.1.20:5555.';

/// `host:port` from the one field, or null when it is not of that form. The engine
/// checks the address itself (a private IPv4 address only).
(String, int)? parseAddress(String text) {
  final t = text.trim();
  final at = t.lastIndexOf(':');
  if (at <= 0 || at == t.length - 1) return null;
  final port = int.tryParse(t.substring(at + 1));
  if (port == null) return null;
  return (t.substring(0, at), port);
}

class TryOnDevice extends StatefulWidget {
  const TryOnDevice({
    super.key,
    required this.runId,
    required this.isPhone,
    required this.client,
  });

  /// The run whose app is installed (waiting at the result approval, or delivered).
  final String runId;

  /// A phone app (`flutter-android`); a web app shows nothing.
  final bool isPhone;
  final EngineClient client;

  @override
  State<TryOnDevice> createState() => _TryOnDeviceState();
}

class _TryOnDeviceState extends State<TryOnDevice> {
  DeviceList? _list;
  bool _loading = false;
  bool _noRoute = false;
  String? _listError;
  final _address = TextEditingController();
  bool _connecting = false;
  String? _connectLine;

  /// The device being installed on, while the engine works.
  Device? _busy;

  /// The last install's device and answer.
  Device? _resultDevice;
  InstallResult? _result;

  @override
  void initState() {
    super.initState();
    if (widget.isPhone) _refresh();
  }

  @override
  void dispose() {
    _address.dispose();
    super.dispose();
  }

  Future<void> _refresh() async {
    setState(() {
      _loading = true;
      _listError = null;
    });
    try {
      final list = await widget.client.devices();
      if (!mounted) return;
      setState(() {
        _list = list;
        _noRoute = list == null;
      });
    } on Object catch (e) {
      if (mounted) setState(() => _listError = '$e');
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _connect() async {
    final parsed = parseAddress(_address.text);
    if (parsed == null) {
      setState(() => _connectLine = badAddressNote);
      return;
    }
    setState(() {
      _connecting = true;
      _connectLine = null;
    });
    try {
      final r = await widget.client.connectDevice(parsed.$1, parsed.$2);
      if (!mounted) return;
      setState(() {
        _connectLine = r.ok ? 'Connected to ${parsed.$1}:${parsed.$2}.' : (r.reason ?? 'Not connected.');
        if (r.devices.isNotEmpty) _list = DeviceList(devices: r.devices, adb: true);
      });
      if (r.ok && r.devices.isEmpty) await _refresh();
    } on Object catch (e) {
      if (mounted) setState(() => _connectLine = '$e');
    } finally {
      if (mounted) setState(() => _connecting = false);
    }
  }

  Future<void> _install(Device d, {bool replace = false}) async {
    setState(() {
      _busy = d;
      _result = null;
      _resultDevice = d;
    });
    InstallResult r;
    try {
      r = await widget.client.install(widget.runId, d.id, replace: replace);
    } on Object catch (e) {
      r = InstallResult(status: 'failed', reason: '$e');
    }
    if (!mounted) return;
    setState(() {
      _busy = null;
      _result = r;
    });
  }

  String _progressLine(Device d) => d.factory
      ? 'Starting the App Factory emulator with a window and installing the app...'
      : 'Building the app for ${d.name} and installing it. This can take a few minutes.';

  Widget _resultLine(BuildContext context) {
    final r = _result!;
    final d = _resultDevice!;
    final theme = Theme.of(context);
    if (r.installed) {
      // M28 review: an install whose start failed is still an install (reason set)
      final start = r.reason == null ? 'The app is starting.' : 'The app did not start: open it there.';
      return Text('Installed on ${d.name}. $start', key: const Key('install-result'));
    }
    if (r.asksToReplace) {
      return Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(r.reason ?? 'This replaces another app on this device.',
              key: const Key('install-result')),
          const SizedBox(height: 4),
          FilledButton(
            key: const Key('install-replace'),
            onPressed: _busy == null ? () => _install(d, replace: true) : null,
            child: const Text('Install and replace'),
          ),
        ],
      );
    }
    return Text('Not installed on ${d.name}: ${r.reason ?? 'no reason given'}.',
        key: const Key('install-result'), style: TextStyle(color: theme.colorScheme.error));
  }

  /// [help]: the first row carries Install's (i) (M23 H3).
  Widget _deviceRow(Device d, {bool help = false}) {
    final kind = switch (d.kind) {
      'wifi' => 'Wi-Fi',
      'usb' => 'USB',
      _ => 'emulator',
    };
    final state = d.state == 'device' ? '' : ', ${d.state}';
    return Padding(
      key: Key('device-${d.id}'),
      padding: const EdgeInsets.symmetric(vertical: 2),
      child: Row(
        children: [
          Expanded(child: Text('${d.name} ($kind$state)')),
          OutlinedButton(
            key: Key('install-${d.id}'),
            onPressed: _busy == null ? () => _install(d) : null,
            child: const Text('Install'),
          ),
          if (help) const HelpTip(HelpTopic.deviceInstall),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    if (!widget.isPhone) return const SizedBox.shrink();
    final theme = Theme.of(context);
    final style = DocumentStyle.of(context);
    final list = _list;
    final busy = _busy;
    return Column(
      key: const Key('try-on-device'),
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        // M25: a Wrap, so the result's action sheet (about 320 px) holds it; Refresh goes
        // to the far end when it fits on the title's line, under it when not.
        Wrap(
          alignment: WrapAlignment.spaceBetween,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: [
            Row(mainAxisSize: MainAxisSize.min, children: [
              Flexible(child: Text(tryTitle, style: style.heading)),
              const SizedBox(width: 4),
              const HelpTip(HelpTopic.tryOnDevice),
            ]),
            Row(mainAxisSize: MainAxisSize.min, children: [
              TextButton(
                key: const Key('devices-refresh'),
                onPressed: _loading || busy != null ? null : _refresh,
                child: const Text('Refresh'),
              ),
              const HelpTip(HelpTopic.devicesRefresh),
            ]),
          ],
        ),
        if (_noRoute) const Text(noRouteNote),
        if (_listError != null) Text(_listError!, style: TextStyle(color: theme.colorScheme.error)),
        if (list != null) ...[
          for (final (i, d) in list.devices.indexed) _deviceRow(d, help: i == 0),
          if (list.devices.isEmpty) const Text(noDevicesNote),
          if (!list.adb) const Text(noAdbNote),
        ],
        if (_loading && list == null) const LinearProgressIndicator(),
        if (busy != null) ...[
          const SizedBox(height: 8),
          Text(_progressLine(busy), key: const Key('install-progress')),
          const LinearProgressIndicator(),
        ],
        if (_result != null && busy == null) ...[
          const SizedBox(height: 8),
          _resultLine(context),
        ],
        if (!_noRoute) ...[
          const SizedBox(height: 12),
          Row(children: [
            Flexible(child: Text('Connect over Wi-Fi', style: style.subheading)),
            const SizedBox(width: 4),
            const HelpTip(HelpTopic.wifiConnect),
          ]),
          Row(
            children: [
              // M25: up to 260 px, less in the result's action sheet.
              Flexible(
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 260),
                  child: TextField(
                    key: const Key('wifi-address'),
                    controller: _address,
                    decoration: const InputDecoration(hintText: '192.168.1.20:5555'),
                    onSubmitted: (_) => _connect(),
                  ),
                ),
              ),
              const SizedBox(width: 8),
              OutlinedButton(
                key: const Key('wifi-connect'),
                onPressed: _connecting ? null : _connect,
                child: const Text('Connect'),
              ),
            ],
          ),
          if (_connectLine != null) Text(_connectLine!, key: const Key('connect-result')),
          Text(pairingNote, style: style.note),
        ],
      ],
    );
  }
}
