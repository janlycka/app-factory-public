// Source: Idea to Repo, android/app/src/main/kotlin/<old package>/ModelFiles.kt (commit f6dc56b). Changed for App Factory.
package dev.appfactory.phone

import android.app.Activity
import android.content.Intent
import android.net.Uri
import android.os.Handler
import android.os.Looper
import io.flutter.plugin.common.BinaryMessenger
import io.flutter.plugin.common.MethodCall
import io.flutter.plugin.common.MethodChannel
import java.io.File
import java.util.zip.Deflater
import java.util.zip.ZipEntry
import java.util.zip.ZipInputStream
import java.util.zip.ZipOutputStream
import kotlin.concurrent.thread

/**
 * The speech model saved to a file the user picks (one zip, so it can be
 * kept e.g. in Downloads and outlive the app), and opened from one instead
 * of downloading it again. The Dart side (lib/speech/model_files.dart)
 * checks every file it gets before it is used.
 */
class ModelFiles(private val activity: Activity) {
    private lateinit var channel: MethodChannel
    private val main = Handler(Looper.getMainLooper())

    /** The call waiting for the picker, and what it asked for. */
    private var waiting: Pair<MethodCall, MethodChannel.Result>? = null

    fun attach(messenger: BinaryMessenger) {
        channel = MethodChannel(messenger, "app_factory/model_files")
        channel.setMethodCallHandler { call, result ->
            if (waiting != null) {
                result.error("busy", "A file is being picked already.", null)
                return@setMethodCallHandler
            }
            when (call.method) {
                "save" -> {
                    waiting = call to result
                    activity.startActivityForResult(
                        Intent(Intent.ACTION_CREATE_DOCUMENT)
                            .addCategory(Intent.CATEGORY_OPENABLE)
                            .setType("application/zip")
                            .putExtra(Intent.EXTRA_TITLE, call.argument<String>("fileName")),
                        SAVE,
                    )
                }
                "open" -> {
                    waiting = call to result
                    activity.startActivityForResult(
                        Intent(Intent.ACTION_OPEN_DOCUMENT)
                            .addCategory(Intent.CATEGORY_OPENABLE)
                            .setType("*/*"),
                        OPEN,
                    )
                }
                else -> result.notImplemented()
            }
        }
    }

    /** From the activity: true when it was one of ours. */
    fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?): Boolean {
        if (requestCode != SAVE && requestCode != OPEN) return false
        val (call, result) = waiting ?: return true
        waiting = null
        val uri = data?.data
        if (resultCode != Activity.RESULT_OK || uri == null) {
            result.success(if (requestCode == SAVE) false else null)
            return true
        }
        thread(name = "model-files") {
            try {
                val answer: Any = if (requestCode == SAVE) save(call, uri) else open(call, uri)
                main.post { result.success(answer) }
            } catch (error: Exception) {
                main.post { result.error("modelFiles", error.message ?: error.toString(), null) }
            }
        }
        return true
    }

    private fun save(call: MethodCall, uri: Uri): Boolean {
        val dir = File(call.argument<String>("directory")!!)
        val names = call.argument<List<String>>("names")!!
        val total = (call.argument<Number>("total") ?: 1).toLong().coerceAtLeast(1)
        var done = 0L
        val out = activity.contentResolver.openOutputStream(uri, "wt")
            ?: throw IllegalStateException("The file could not be written.")
        ZipOutputStream(out.buffered(1 shl 20)).use { zip ->
            // The model hardly compresses: stored as it is, quickly.
            zip.setLevel(Deflater.NO_COMPRESSION)
            for (name in names) {
                zip.putNextEntry(ZipEntry(name))
                File(dir, name).inputStream().use { input ->
                    done = copy(input, zip, done, total)
                }
                zip.closeEntry()
            }
        }
        return true
    }

    private fun open(call: MethodCall, uri: Uri): List<String> {
        val dir = File(call.argument<String>("directory")!!)
        val names = call.argument<List<String>>("names")!!.toSet()
        val suffix = call.argument<String>("suffix")!!
        val total = (call.argument<Number>("total") ?: 1).toLong().coerceAtLeast(1)
        dir.mkdirs()
        var done = 0L
        val got = mutableListOf<String>()
        val input = activity.contentResolver.openInputStream(uri)
            ?: throw IllegalStateException("The file could not be read.")
        ZipInputStream(input.buffered(1 shl 20)).use { zip ->
            while (true) {
                val entry = zip.nextEntry ?: break
                // Only the model's own files, by their bare names.
                val name = entry.name.substringAfterLast('/')
                if (entry.isDirectory || name !in names) continue
                File(dir, name + suffix).outputStream().use { out ->
                    done = copy(zip, out, done, total)
                }
                got.add(name)
            }
        }
        return got
    }

    private var lastShown = 0L

    private fun copy(input: java.io.InputStream, out: java.io.OutputStream, start: Long, total: Long): Long {
        val buffer = ByteArray(1 shl 16)
        var done = start
        while (true) {
            val n = input.read(buffer)
            if (n < 0) break
            out.write(buffer, 0, n)
            done += n
            val now = System.currentTimeMillis()
            if (now - lastShown > 100) {
                lastShown = now
                val progress = (done.toDouble() / total).coerceAtMost(1.0)
                main.post { channel.invokeMethod("progress", progress) }
            }
        }
        return done
    }

    companion object {
        private const val SAVE = 4701
        private const val OPEN = 4702
    }
}
