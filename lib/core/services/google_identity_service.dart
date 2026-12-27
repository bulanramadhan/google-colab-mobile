import 'package:google_sign_in/google_sign_in.dart';

class GoogleIdentityService {
  GoogleIdentityService._();
  static final GoogleIdentityService instance = GoogleIdentityService._();

  static const colabScope = 'https://www.googleapis.com/auth/colaboratory';
  static const serverClientId = String.fromEnvironment('GOOGLE_SERVER_CLIENT_ID');

  final GoogleSignIn _google = GoogleSignIn.instance;
  GoogleSignInAccount? _user;
  bool _initialized = false;

  GoogleSignInAccount? get currentUser => _user;

  Future<GoogleSignInAccount?> initialize() async {
    if (!_initialized) {
      await _google.initialize(
        serverClientId: serverClientId.isEmpty ? null : serverClientId,
      );
      _initialized = true;
      _user = await _google.attemptLightweightAuthentication();
    }
    return _user;
  }

  Future<GoogleSignInAccount> signIn() async {
    await initialize();
    if (!_google.supportsAuthenticate()) {
      throw StateError('Interactive Google sign-in is not supported on this platform.');
    }
    _user = await _google.authenticate(
      scopeHint: const ['email', 'profile'],
    );
    return _user!;
  }

  Future<String> authorizeColab() async {
    final user = _user ?? await initialize();
    if (user == null) {
      throw StateError('Sign in to Google before connecting Colab.');
    }

    final authorization = await user.authorizationClient.authorizeScopes(
      const [colabScope],
    );
    return authorization.accessToken;
  }

  Future<String?> accessTokenForColab() async {
    final user = _user ?? await initialize();
    if (user == null) return null;
    final authorization = await user.authorizationClient.authorizationForScopes(
      const [colabScope],
    );
    return authorization?.accessToken;
  }

  Future<void> signOut() async {
    await _google.signOut();
    _user = null;
  }
}
