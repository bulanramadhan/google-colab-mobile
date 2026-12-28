import 'dart:async';

import 'package:flutter/services.dart';
import 'package:google_sign_in/google_sign_in.dart';

import '../models/connected_account.dart';
import '../repositories/account_repository.dart';

/// Google owns OAuth token caching and renewal. No access or refresh token is
/// persisted by this app. Android authorization is requested for each saved
/// account explicitly, without invoking an account chooser.
class GoogleIdentityService {
  GoogleIdentityService._();
  static final GoogleIdentityService instance = GoogleIdentityService._();

  static const colabScope = 'https://www.googleapis.com/auth/colaboratory';
  static const serverClientId = String.fromEnvironment('GOOGLE_SERVER_CLIENT_ID');
  static const MethodChannel _nativeAuthorization = MethodChannel(
    'com.bulanramadhan.googlecolabmanager/google_authorization',
  );

  final GoogleSignIn _google = GoogleSignIn.instance;
  final AccountRepository _accountRepository = AccountRepository();
  final Map<String, GoogleSignInAccount> _accounts = {};
  GoogleSignInAccount? _user;
  bool _initialized = false;
  Future<void>? _initializing;
  StreamSubscription<GoogleSignInAuthenticationEvent>? _authenticationSubscription;

  void _remember(GoogleSignInAccount user) {
    _accounts[user.id] = user;
    _user = user;
  }

  void _handleAuthenticationEvent(GoogleSignInAuthenticationEvent event) {
    if (event is GoogleSignInAuthenticationEventSignIn) {
      _remember(event.user);
    } else if (event is GoogleSignInAuthenticationEventSignOut) {
      _accounts.clear();
      _user = null;
    }
  }

  GoogleSignInAccount? get currentUser => _user;

  Future<GoogleSignInAccount?> initialize() async {
    final pending = _initializing;
    if (pending != null) {
      await pending;
      return _user;
    }
    if (_initialized) return _user;
    final completer = Completer<void>();
    _initializing = completer.future;
    try {
      await _google.initialize(
        serverClientId: serverClientId.isEmpty ? null : serverClientId,
      );
      _authenticationSubscription ??= _google.authenticationEvents.listen(
        _handleAuthenticationEvent,
        onError: (Object _, StackTrace __) {},
      );
      _initialized = true;
    } finally {
      completer.complete();
      _initializing = null;
    }
    return _user;
  }

  Future<GoogleSignInAccount> signIn() async {
    await initialize();
    if (!_google.supportsAuthenticate()) {
      throw StateError('Interactive Google sign-in is not supported on this platform.');
    }
    final user = await _google.authenticate(scopeHint: const ['email', 'profile']);
    _remember(user);
    return user;
  }

  Future<String?> _nativeTokenForSavedAccount(String accountId) async {
    final savedAccounts = await _accountRepository.listAccounts();
    ConnectedAccount? saved;
    for (final account in savedAccounts) {
      if (account.id == accountId) {
        saved = account;
        break;
      }
    }
    if (saved == null || saved.email.trim().isEmpty) return null;

    try {
      final response = await _nativeAuthorization.invokeMapMethod<String, dynamic>(
        'getAccessToken',
        <String, String>{
          'email': saved.email,
          'scope': colabScope,
        },
      );
      if (response?['status'] == 'authorized') {
        final token = response?['accessToken'] as String?;
        return token == null || token.isEmpty ? null : token;
      }
      // interaction_required means Google has no existing grant for this
      // account. Startup must not launch the pending consent/account UI.
      return null;
    } on MissingPluginException {
      // Keep the Dart Google Sign-In implementation as a platform fallback.
      return null;
    }
  }

  Future<GoogleSignInAccount> activateAccount(String accountId) async {
    await initialize();
    final cached = _accounts[accountId];
    if (cached != null) {
      _user = cached;
      return cached;
    }
    final previousUser = _user;
    final user = await signIn();
    if (user.id != accountId) {
      _user = previousUser;
      throw StateError(
        'Google selected ${user.email}, not the requested saved account. '
        'Choose the matching account to continue.',
      );
    }
    return user;
  }

  /// Called by explicit user actions that need Colab authorization. First use
  /// Android's per-account AuthorizationClient; it returns a renewed token
  /// silently when the account already granted the Colab scope.
  Future<void> authorizeColab({String? accountId}) async {
    await initialize();
    if (accountId != null) {
      final token = await _nativeTokenForSavedAccount(accountId);
      if (token != null) return;
    }

    final user = accountId == null
        ? _user
        : (_accounts[accountId] ?? await activateAccount(accountId));
    if (user == null) {
      throw StateError('Select a Google account before authorizing Colab.');
    }
    final existing = await user.authorizationClient
        .authorizationForScopes(const [colabScope]);
    if (existing == null) {
      await user.authorizationClient.authorizeScopes(const [colabScope]);
    }
  }

  Future<String?> accessTokenForColab({
    String? accountId,
    bool activateIfNeeded = true,
  }) async {
    await initialize();
    if (accountId != null) {
      final nativeToken = await _nativeTokenForSavedAccount(accountId);
      if (nativeToken != null) return nativeToken;
    }

    final user = accountId == null
        ? _user
        : (_accounts[accountId] ??
            (activateIfNeeded ? await activateAccount(accountId) : null));
    if (user == null) return null;
    final authorization = await user.authorizationClient
        .authorizationForScopes(const [colabScope]);
    return authorization?.accessToken;
  }

  Future<void> invalidateColabAccessToken(
    String accessToken, {
    String? accountId,
  }) async {
    if (accessToken.isEmpty) return;
    if (accountId != null) {
      try {
        await _nativeAuthorization.invokeMethod<void>(
          'clearAccessToken',
          <String, String>{'accessToken': accessToken},
        );
      } on MissingPluginException {
        // Fall through to the plugin cache when the native bridge is absent.
      }
    }
    final user = accountId == null ? _user : _accounts[accountId];
    if (user != null) {
      await user.authorizationClient.clearAuthorizationToken(
        accessToken: accessToken,
      );
    }
  }

  bool hasCachedAccount(String accountId) => _accounts.containsKey(accountId);

  void forgetAccount(String accountId) {
    _accounts.remove(accountId);
    if (_user?.id == accountId) _user = null;
  }
}
