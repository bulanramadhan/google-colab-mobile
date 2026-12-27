import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:google_colab_mobile/app/colab_manager_app.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    SharedPreferences.setMockInitialValues({});
  });

  testWidgets('dashboard and main navigation render', (tester) async {
    await tester.pumpWidget(const ColabManagerApp());
    await tester.pumpAndSettle();
    expect(find.text('Google Colab Manager'), findsOneWidget);
    expect(find.text('Workspace overview'), findsOneWidget);
    expect(find.text('Sessions'), findsOneWidget);
  });
}
