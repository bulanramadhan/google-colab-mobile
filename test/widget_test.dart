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
    // The dashboard intentionally shows an indeterminate progress indicator
    // while its asynchronous account/runtime refresh is in flight. Settling
    // would wait forever for that animation, so advance a bounded frame instead.
    await tester.pump(const Duration(milliseconds: 100));
    expect(find.text('Google Colab Manager'), findsOneWidget);
    expect(find.text('Workspace overview'), findsOneWidget);
    expect(find.text('Sessions'), findsNWidgets(2));
  });
}
