// Source: Idea to Repo, android/app/src/main/kotlin/<old package>/MainActivity.kt (commit f6dc56b). Changed for App Factory.
package dev.appfactory.phone

import android.content.Intent
import android.os.Build
import android.view.View
import android.view.WindowInsets
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine

class MainActivity : FlutterActivity() {
    private var modelFiles: ModelFiles? = null

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        val messenger = flutterEngine.dartExecutor.binaryMessenger
        // The speech model's download (lib/speech/android_downloads.dart).
        SystemDownloads(applicationContext).attach(messenger)
        // Saving it to a file, opening it from one (lib/speech/model_files.dart).
        modelFiles = ModelFiles(this).also { it.attach(messenger) }
    }

    @Deprecated("The picker's answer; FlutterActivity has no newer hook.")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        if (modelFiles?.onActivityResult(requestCode, resultCode, data) == true) return
        @Suppress("DEPRECATION")
        super.onActivityResult(requestCode, resultCode, data)
    }

    /**
     * Bug (2 Dec 2026): back in the app after a while, every page stayed
     * shrunk by a keyboard's height with no keyboard on screen. Flutter holds
     * back window insets while the keyboard animates and lets them through
     * when the animation ends; if the app leaves the screen mid-animation,
     * that end can be lost, and Flutter keeps the old keyboard height until
     * the keyboard next opens and closes. So on every return to the screen,
     * when Android says no keyboard is showing, Flutter gets the real insets
     * directly, past the stuck hold.
     */
    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (!hasFocus || Build.VERSION.SDK_INT < Build.VERSION_CODES.R) return
        val view = findViewById<View>(FLUTTER_VIEW_ID) ?: return
        view.post {
            val insets = view.rootWindowInsets ?: return@post
            if (!insets.isVisible(WindowInsets.Type.ime())) {
                view.onApplyWindowInsets(insets)
            }
        }
    }
}
