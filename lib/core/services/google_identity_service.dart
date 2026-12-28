import 'dart:async';

import 'package:google_sign_in/google_sign_in.dart';

/// Google Sign-In owns credentials and token refresh. Tokens are never persisted.
class GoogleIdentityService {
  GoogleIdentityService._();
  static final GoogleIdentityService instance = GoogleIdentityService._();

  static const colabScope = 'https://www.googleapis.com/auth/colaboratory';
  static const serverClientId = String.fromEnvironment('GOOGLE_SERVER_CLIENT_ID');

  final GoogleSignIn _google = GoogleSignIn.instance;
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

  /// Initializes Google Sign-In and restores its SDK-managed identity once.
  /// Saved account profiles alone are not authentication credentials.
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
      // Observe SDK-restored identities without opening an account picker at startup.
      _authenticationSubscription ??= _google.authenticationEvents.listen(
        _handleAuthenticationEvent,
        onError: (Object _, StackTrace __) {
          // Restoration failures must not block local app startup.
        },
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

  /// Reuses a cached SDK account handle. If this process has no authenticated
  /// handle, an interactive sign-in is allowed only from an explicit user action.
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
      throw StateError('Google selected ${user.email}, not the requested saved account. Choose the matching account to continue.');
    }
    return user;
  }

  Future<void> authorizeColab({String? accountId}) async {
    final user = accountId == null
        ? (_user ?? await initialize())
        : await activateAccount(accountId);
    if (user == null) throw StateError('Select a Google account before connecting Colab.');
    // Reuse a still-valid Colab grant silently. Request user interaction only
    // when Google confirms that this account has not granted the required scope.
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
    final user = accountId == null
        ? (_user ?? await initialize())
        : (_accounts[accountId] ??
            (activateIfNeeded ? await activateAccount(accountId) : null));
    if (user == null) return null;
    final authorization = await user.authorizationClient.authorizationForScopes(const [colabScope]);
    return authorization?.accessToken;
  }

  /// Removes a rejected access token from Google's SDK cache. The next
  /// authorizationForScopes call can then obtain a fresh token without
  /// forcing the user through the app's reconnect flow.
  Future<void> invalidateColabAccessToken(
    String accessToken, {
    String? accountId,
  }) async {
    final user = accountId == null
        ? _user
        : _accounts[accountId];
    if (user == null || accessToken.isEmpty) return;
    await user.authorizationClient.clearAuthorizationToken(
      accessToken: accessToken,
    );
  }

  bool hasCachedAccount(String accountId) => _accounts.containsKey(accountId);

  /// Forget this app's cached handle only; never sign out the Google SDK globally.
  void forgetAccount(String accountId) {
    _accounts.remove(accountId);
    if (_user?.id == accountId) _user = null;
  }
}
