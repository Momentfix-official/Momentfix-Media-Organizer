package com.momentfix.snapselect.preview

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import android.util.Log
import android.util.LruCache
import com.momentfix.snapselect.model.MediaKind
import com.momentfix.snapselect.model.PhotoRecord
import com.momentfix.snapselect.util.ConcurrencyLimits
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.sync.Semaphore
import kotlinx.coroutines.sync.withPermit
import kotlinx.coroutines.withContext
import java.io.File
import java.security.MessageDigest

/**
 * Async preview loader: JPEG via BitmapFactory; CR3 via [Cr3PreviewExtractor].
 * Memory + disk cache. Spike: spike-cr3-preview.
 */
class PreviewRepository(
    private val context: Context,
) {
    private val decodeGate = Semaphore(ConcurrencyLimits.PREVIEW_DECODE)
    private val memory = object : LruCache<String, Bitmap>(
        // ~1/8 of available memory in KB
        (Runtime.getRuntime().maxMemory() / 1024 / 8).toInt().coerceAtLeast(4096),
    ) {
        override fun sizeOf(key: String, value: Bitmap): Int = value.byteCount / 1024
    }

    private val diskRoot: File =
        File(context.cacheDir, "thumbnails").also { it.mkdirs() }

    suspend fun loadPreview(
        photo: PhotoRecord,
        maxEdgePx: Int = 360,
    ): Bitmap? = withContext(Dispatchers.IO) {
        val key = cacheKey(photo, maxEdgePx)
        memory.get(key)?.let { return@withContext it }

        val diskFile = File(diskRoot, "$key.jpg")
        if (diskFile.exists()) {
            BitmapFactory.decodeFile(diskFile.absolutePath)?.let {
                memory.put(key, it)
                return@withContext it
            }
        }

        decodeGate.withPermit {
            val uri = Uri.parse(photo.documentUri)
            val bitmap = when (photo.kind) {
                MediaKind.JPEG -> decodeJpegUri(uri, maxEdgePx)
                MediaKind.CR3 -> decodeCr3Uri(uri, maxEdgePx)
            } ?: return@withPermit null

            memory.put(key, bitmap)
            runCatching {
                diskFile.outputStream().use { out ->
                    bitmap.compress(Bitmap.CompressFormat.JPEG, 82, out)
                }
            }
            bitmap
        }
    }

    private fun decodeJpegUri(uri: Uri, maxEdgePx: Int): Bitmap? {
        // Bounds pass
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        context.contentResolver.openInputStream(uri)?.use {
            BitmapFactory.decodeStream(it, null, bounds)
        } ?: return null
        val sample = calculateInSampleSize(bounds.outWidth, bounds.outHeight, maxEdgePx)
        val opts = BitmapFactory.Options().apply { inSampleSize = sample }
        return context.contentResolver.openInputStream(uri)?.use {
            BitmapFactory.decodeStream(it, null, opts)
        }
    }

    private fun decodeCr3Uri(uri: Uri, maxEdgePx: Int): Bitmap? {
        val extracted = context.contentResolver.openInputStream(uri)?.use { stream ->
            Cr3PreviewExtractor.extractLargestJpeg(stream)
        }
        if (extracted == null) {
            Log.w(TAG, "spike-cr3-preview: no embedded JPEG for $uri")
            return null
        }
        Log.i(
            TAG,
            "spike-cr3-preview: jpeg=${extracted.jpegBytes.size}B offset=${extracted.offset} via ${extracted.method}",
        )
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeByteArray(extracted.jpegBytes, 0, extracted.jpegBytes.size, bounds)
        val sample = calculateInSampleSize(bounds.outWidth, bounds.outHeight, maxEdgePx)
        val opts = BitmapFactory.Options().apply { inSampleSize = sample }
        return BitmapFactory.decodeByteArray(
            extracted.jpegBytes,
            0,
            extracted.jpegBytes.size,
            opts,
        )
    }

    private fun cacheKey(photo: PhotoRecord, maxEdgePx: Int): String {
        val raw = "${photo.documentId}|${photo.fileSize}|${photo.lastModified}|$maxEdgePx"
        val digest = MessageDigest.getInstance("SHA-256").digest(raw.toByteArray())
        return digest.joinToString("") { "%02x".format(it) }.take(40)
    }

    private fun calculateInSampleSize(width: Int, height: Int, maxEdge: Int): Int {
        var sample = 1
        var w = width
        var h = height
        while (w / 2 >= maxEdge || h / 2 >= maxEdge) {
            w /= 2
            h /= 2
            sample *= 2
        }
        return sample.coerceAtLeast(1)
    }

    companion object {
        private const val TAG = "SnapSelect.Preview"
    }
}
