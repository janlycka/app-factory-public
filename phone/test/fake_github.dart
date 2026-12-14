// Source: Idea to Repo, test/fake_github.dart (commit f6dc56b). Changed for App Factory.
import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

/// Just enough of GitHub's REST API, in memory: one ideas repository's git
/// data on branch `main`, and the repository itself. Every request is kept
/// in [requests].
class FakeGitHub {
  /// A repository whose `main` holds [db] as ideas.db and one spec.
  FakeGitHub(Uint8List db, {this.owner = 'someone', this.name = 'ideas'}) {
    blobs['b-db'] = db;
    blobs['b-spec'] = Uint8List.fromList(utf8.encode('# Rocket Garden\n'));
    trees['t0'] = {'ideas.db': 'b-db', 'personal/rocket-garden.md': 'b-spec'};
    commits['c0'] = {'tree': 't0', 'parents': <String>[]};
    head = 'c0';
  }

  /// A repository as GitHub makes it "with a README": `main` holds only
  /// README.md, no ideas.db.
  FakeGitHub.readmeOnly({this.owner = 'someone', this.name = 'ideas'}) {
    blobs['b-readme'] = Uint8List.fromList(utf8.encode('# $name\n'));
    trees['t0'] = {'README.md': 'b-readme'};
    commits['c0'] = {'tree': 't0', 'parents': <String>[]};
    head = 'c0';
  }

  /// The token's account, and the repository's owner.
  final String owner;
  final String name;

  /// The token every request must carry.
  String token = 'tok';

  String get fullName => '$owner/$name';

  final blobs = <String, Uint8List>{};
  final trees = <String, Map<String, String>>{};
  final commits = <String, Map<String, Object>>{};

  /// The commit messages, oldest first.
  final messages = <String>[];
  late String head;

  /// Every request, in order (also those answered with an error).
  final requests = <http.Request>[];

  /// The repository is there (else every request about it is 404).
  var exists = true;

  /// `main` is there (else `git/ref/heads/main` is 404).
  var hasMain = true;

  /// The token may push (`permissions.push` of the repository).
  var canPush = true;

  /// The token may write (else every POST and PATCH is 403 "Resource not
  /// accessible by personal access token"). A read-only fine-grained token
  /// of the owner still shows `permissions.push` true: that is the role.
  var canWrite = true;

  var dbDownloads = 0;
  var n = 0;

  /// Called before the ref moves: lets a test commit in between.
  void Function()? beforeMove;

  /// Answers this status (with `{"message": "Nope"}`) to the next request
  /// whose "METHOD path" starts with the key.
  final failNext = <String, int>{};

  /// Answers this status and message to the next request whose "METHOD
  /// path" starts with the key.
  final failNextWith = <String, (int, String)>{};

  /// The text of the file at [path] on main, if it is there.
  String? fileText(String path) {
    final blob = trees[commits[head]!['tree']]![path];
    return blob == null ? null : utf8.decode(blobs[blob]!);
  }

  /// Every file on main: path → bytes.
  Map<String, Uint8List> files() => {
    for (final e in trees[commits[head]!['tree']]!.entries)
      e.key: blobs[e.value]!,
  };

  Uint8List get db => blobs[trees[commits[head]!['tree']]!['ideas.db']]!;

  /// Something else commits a new ideas.db on main.
  void commitElsewhere(Uint8List newDb) =>
      commitFilesElsewhere({'ideas.db': newDb});

  /// Something else commits [files] (path → bytes) on main.
  void commitFilesElsewhere(Map<String, Uint8List> files) {
    final tree = {...trees[commits[head]!['tree']]!};
    for (final f in files.entries) {
      blobs['b${++n}'] = f.value;
      tree[f.key] = 'b$n';
    }
    trees['t${++n}'] = tree;
    commits['c$n'] = {
      'tree': 't$n',
      'parents': [head],
    };
    head = 'c$n';
  }

  late final client = MockClient((r) async {
    requests.add(r);
    expect(r.url.host, 'api.github.com');
    final path = r.url.path.substring(1);
    expect(r.headers['Authorization'], 'Bearer $token');
    final m = r.method;
    for (final key in failNext.keys.toList()) {
      if ('$m $path'.startsWith(key)) {
        return http.Response(
          jsonEncode({'message': 'Nope'}),
          failNext.remove(key)!,
        );
      }
    }
    for (final key in failNextWith.keys.toList()) {
      if ('$m $path'.startsWith(key)) {
        final (status, message) = failNextWith.remove(key)!;
        return http.Response(jsonEncode({'message': message}), status);
      }
    }
    final body = r.body.isEmpty ? null : jsonDecode(r.body) as Map;
    http.Response json(Object o, [int status = 200]) =>
        http.Response(jsonEncode(o), status);
    http.Response raw(Uint8List b) => http.Response.bytes(b, 200);
    final notFound = json({'message': 'Not Found'}, 404);

    final repo = 'repos/$fullName';
    if (path.toLowerCase() == repo.toLowerCase() && m == 'GET') {
      if (!exists) return notFound;
      return json({
        'full_name': fullName,
        'default_branch': 'main',
        'permissions': {'pull': true, 'push': canPush, 'admin': false},
      });
    }
    if (path.toLowerCase().startsWith('${repo.toLowerCase()}/')) {
      if (!exists) return notFound;
      final p = path.substring(repo.length + 1);
      if (!canWrite && (m == 'POST' || m == 'PATCH')) {
        return json({
          'message': 'Resource not accessible by personal access token',
        }, 403);
      }
      if (m == 'GET' && p == 'git/ref/heads/main') {
        if (!hasMain) return notFound;
        return json({
          'object': {'sha': head},
        });
      }
      if (m == 'GET' && p.startsWith('git/commits/')) {
        return json({
          'tree': {'sha': commits[p.substring(12)]!['tree']},
        });
      }
      if (m == 'GET' && p.startsWith('git/trees/')) {
        return json({
          'tree': [
            for (final e in trees[p.substring(10)]!.entries)
              {'path': e.key, 'sha': e.value, 'type': 'blob'},
          ],
        });
      }
      if (m == 'GET' && p.startsWith('git/blobs/')) {
        expect(r.headers['Accept'], 'application/vnd.github.raw');
        dbDownloads++;
        return raw(blobs[p.substring(10)]!);
      }
      if (m == 'GET' && p.startsWith('contents/')) {
        final file = Uri.decodeComponent(p.substring(9));
        final sha = trees[commits[head]!['tree']]![file];
        return sha == null ? notFound : raw(blobs[sha]!);
      }
      if (m == 'POST' && p == 'git/blobs') {
        final sha = 'b${++n}';
        blobs[sha] = base64Decode(body!['content'] as String);
        return json({'sha': sha}, 201);
      }
      if (m == 'POST' && p == 'git/trees') {
        final sha = 't${++n}';
        trees[sha] = {
          ...trees[body!['base_tree']]!,
          for (final e in body['tree'] as List)
            (e as Map)['path'] as String: e['sha'] as String,
        };
        return json({'sha': sha}, 201);
      }
      if (m == 'POST' && p == 'git/commits') {
        final sha = 'c${++n}';
        commits[sha] = {
          'tree': body!['tree'] as String,
          'parents': (body['parents'] as List).cast<String>(),
        };
        messages.add(body['message'] as String);
        return json({'sha': sha}, 201);
      }
      if (m == 'PATCH' && p == 'git/refs/heads/main') {
        beforeMove?.call();
        beforeMove = null;
        final to = body!['sha'] as String;
        expect(body['force'], isFalse);
        if (!(commits[to]!['parents'] as List).contains(head)) {
          return json({'message': 'Update is not a fast forward'}, 422);
        }
        head = to;
        return json({});
      }
    }
    fail('Unexpected $m $path');
  });
}
