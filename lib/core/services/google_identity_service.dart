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

  GoogleSignInAccount? get currentUser => _user;

  /// Initializes the SDK only. Do not call attemptLightweightAuthentication
  /// here: on Android that method may open Google's account chooser even when
  /// this app already has saved account profiles. Authentication UI must only
  /// be started by an explicit user action (Add account / Reconnect).
  Future<GoogleSignInAccount?> initialize() async {
    if (!_initialized) {
      await _google.initialize(
        serverClientId: serverClientId.isEmpty ? null : serverClientId,
      );
      _initialized = true;
    }
    return _user;
  }

  Future<GoogleSignInAccount> signIn() async {
    await initialize();
    if (!_google.supportsAuthenticate()) {
      throw StateError('Interactive Google sign-in is not supported on this platform.');
    }
    final user = await _google.authenticate(scopeHint: const ['email', 'profile']);
    _accounts[user.id] = user;
    _user = user;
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
    await user.authorizationClient.authorizeScopes(const [colabScope]);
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

  bool hasCachedAccount(String accountId) => _accounts.containsKey(accountId);

  /// Forget this app's cached handle only; never sign out the Google SDK globally.
  void forgetAccount(String accountId) {
    _accounts.remove(accountId);
    if (_user?.id == accountId) _user = null;
  }
}
