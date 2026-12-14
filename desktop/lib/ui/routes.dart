// M23 S1 (docs/milestones/M23.criteria.md): screens change without animation. Every push
// goes through [instantRoute]; the theme's [noPageTransitions] covers any other page route.
import 'package:material_ui/material_ui.dart';

/// A page route that shows its page in the next frame and leaves in the next frame.
PageRoute<T> instantRoute<T>(WidgetBuilder builder) => PageRouteBuilder<T>(
  transitionDuration: Duration.zero,
  reverseTransitionDuration: Duration.zero,
  pageBuilder: (context, _, _) => builder(context),
);

/// Pushes [builder]'s page without animation.
Future<T?> pushInstant<T>(BuildContext context, WidgetBuilder builder) =>
    Navigator.of(context).push<T>(instantRoute<T>(builder));

/// A transition that returns the page unchanged.
class NoPageTransitionsBuilder extends PageTransitionsBuilder {
  const NoPageTransitionsBuilder();

  @override
  Widget buildTransitions<T>(
    PageRoute<T> route,
    BuildContext context,
    Animation<double> animation,
    Animation<double> secondaryAnimation,
    Widget child,
  ) => child;
}

/// No page transition on any platform.
final noPageTransitions = PageTransitionsTheme(
  builders: {for (final p in TargetPlatform.values) p: const NoPageTransitionsBuilder()},
);
