// Source: Idea to Repo, android/app/src/main/kotlin/<old package>/SystemDownloads.kt (commit f6dc56b). Changed for App Factory.
package dev.appfactory.phone

import android.app.DownloadManager
import android.content.Context
import android.net.ConnectivityManager
import android.net.Uri
import io.flutter.plugin.common.BinaryMessenger
import io.flutter.plugin.common.MethodChannel

/**
 * The speech model's download, run by Android's DownloadManager (a system
 * service: it goes on when the app is left or ended, resumes broken
 * downloads, and shows a notification). Files go into the app's own folder
 * on the phone's storage (getExternalFilesDir: no permission needed). The
 * Dart side (lib/speech/model_download.dart) checks each finished file.
 */
class SystemDownloads(private val context: Context) {
    private val manager: DownloadManager
        get() = context.getSystemService(Context.DOWNLOAD_SERVICE) as DownloadManager

    fun attach(messenger: BinaryMessenger) {
        MethodChannel(messenger, "app_factory/downloads").setMethodCallHandler { call, result ->
            try {
                when (call.method) {
                    "directory" -> result.success(context.getExternalFilesDir(null)?.absolutePath)
                    "enqueue" -> {
                        val request = DownloadManager.Request(Uri.parse(call.argument<String>("url")!!))
                            .setTitle(call.argument<String>("title") ?: "")
                            .setDestinationInExternalFilesDir(context, null, call.argument<String>("path")!!)
                            .setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE)
                            .setAllowedOverMetered(true)
                            .setAllowedOverRoaming(true)
                        result.success(manager.enqueue(request))
                    }
                    "query" -> result.success(query(ids(call.argument<List<Any>>("ids"))))
                    "remove" -> {
                        val ids = ids(call.argument<List<Any>>("ids"))
                        if (ids.isNotEmpty()) manager.remove(*ids)
                        result.success(null)
                    }
                    "metered" -> {
                        val connectivity =
                            context.getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
                        result.success(connectivity.isActiveNetworkMetered)
                    }
                    else -> result.notImplemented()
                }
            } catch (error: Exception) {
                result.error("downloads", error.message, null)
            }
        }
    }

    // Dart sends small ints as Integer and large ones as Long.
    private fun ids(list: List<Any>?): LongArray =
        (list ?: emptyList()).map { (it as Number).toLong() }.toLongArray()

    private fun query(ids: LongArray): List<Map<String, Any?>> {
        if (ids.isEmpty()) return emptyList()
        val rows = mutableListOf<Map<String, Any?>>()
        val cursor = manager.query(DownloadManager.Query().setFilterById(*ids)) ?: return rows
        cursor.use { c ->
            val id = c.getColumnIndexOrThrow(DownloadManager.COLUMN_ID)
            val status = c.getColumnIndexOrThrow(DownloadManager.COLUMN_STATUS)
            val bytes = c.getColumnIndexOrThrow(DownloadManager.COLUMN_BYTES_DOWNLOADED_SO_FAR)
            val total = c.getColumnIndexOrThrow(DownloadManager.COLUMN_TOTAL_SIZE_BYTES)
            val reason = c.getColumnIndexOrThrow(DownloadManager.COLUMN_REASON)
            val uri = c.getColumnIndexOrThrow(DownloadManager.COLUMN_LOCAL_URI)
            while (c.moveToNext()) {
                val local = c.getString(uri)?.let { Uri.parse(it).path }
                rows.add(
                    mapOf(
                        "id" to c.getLong(id),
                        "status" to c.getInt(status),
                        "bytes" to c.getLong(bytes),
                        "total" to c.getLong(total),
                        "reason" to c.getInt(reason),
                        "path" to local,
                    )
                )
            }
        }
        return rows
    }
}
