package com.momentfix.snapselect.export

import android.content.Context
import android.net.Uri
import android.provider.DocumentsContract
import android.util.Log
import androidx.documentfile.provider.DocumentFile
import com.momentfix.snapselect.model.PhotoRecord
import com.momentfix.snapselect.model.SelectState
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.IOException

sealed class ExportError : Exception() {
    data object NoPicks : ExportError()
    data object DestinationUnavailable : ExportError()
    data class InsufficientSpace(val neededBytes: Long, val availableBytes: Long?) : ExportError() {
        override val message: String
            get() {
                val needMb = neededBytes / (1024.0 * 1024.0)
                return if (availableBytes != null) {
                    val availMb = availableBytes / (1024.0 * 1024.0)
                    "Not enough space. Need ~%.0f MB, about %.0f MB free.".format(needMb, availMb)
                } else {
                    "Not enough space. Need ~%.0f MB.".format(needMb)
                }
            }
    }
    data class CopyFailed(val fileName: String, val reason: String) : ExportError()
    data class PartialFailure(val succeeded: Int, val failed: List<String>) : ExportError() {
        override val message: String
            get() = "Copied $succeeded file(s); ${failed.size} failed: ${failed.joinToString()}"
    }
}

data class ExportProgress(
    val completed: Int,
    val total: Int,
    val currentFileName: String?,
)

/**
 * Byte-copy PICK originals into a persisted SAF export tree (filename preserved, no re-encode).
 * Spike: export-memory / spike-lr-handoff prep.
 */
class ExportService(
    private val context: Context,
) {
    suspend fun exportPicks(
        photos: List<PhotoRecord>,
        exportTreeUri: Uri,
        onProgress: (ExportProgress) -> Unit = {},
    ): Result<Int> = withContext(Dispatchers.IO) {
        val picks = photos.filter { it.state == SelectState.PICK }
        if (picks.isEmpty()) return@withContext Result.failure(ExportError.NoPicks)

        val destRoot = DocumentFile.fromTreeUri(context, exportTreeUri)
        if (destRoot == null || !destRoot.exists() || !destRoot.canWrite()) {
            return@withContext Result.failure(ExportError.DestinationUnavailable)
        }

        val needed = picks.sumOf { it.fileSize }
        val available = context.cacheDir.usableSpace // best-effort; SAF trees rarely expose free bytes
        if (available in 1 until needed) {
            return@withContext Result.failure(
                ExportError.InsufficientSpace(neededBytes = needed, availableBytes = available)
            )
        }

        var succeeded = 0
        val failures = mutableListOf<String>()

        picks.forEachIndexed { index, photo ->
            onProgress(
                ExportProgress(
                    completed = index,
                    total = picks.size,
                    currentFileName = photo.fileName,
                )
            )
            try {
                copyOne(photo, destRoot)
                succeeded++
                Log.i(TAG, "export: copied ${photo.fileName}")
            } catch (e: Exception) {
                Log.e(TAG, "export: failed ${photo.fileName}: ${e.message}")
                failures.add(photo.fileName)
            }
        }

        onProgress(ExportProgress(completed = picks.size, total = picks.size, currentFileName = null))

        if (failures.isNotEmpty()) {
            Result.failure(ExportError.PartialFailure(succeeded, failures))
        } else {
            Result.success(succeeded)
        }
    }

    private fun copyOne(photo: PhotoRecord, destRoot: DocumentFile) {
        val mime = when (photo.fileName.substringAfterLast('.').lowercase()) {
            "cr3" -> "image/x-canon-cr3"
            "jpg", "jpeg", "jpe" -> "image/jpeg"
            else -> "application/octet-stream"
        }

        // Replace existing same-name file so re-export is idempotent for spikes.
        destRoot.findFile(photo.fileName)?.delete()

        val target = destRoot.createFile(mime, photo.fileName)
            ?: throw IOException("createFile returned null for ${photo.fileName}")

        val sourceUri = Uri.parse(photo.documentUri)
        context.contentResolver.openInputStream(sourceUri)?.use { input ->
            context.contentResolver.openOutputStream(target.uri)?.use { output ->
                input.copyTo(output, bufferSize = DEFAULT_BUFFER)
            } ?: throw IOException("Cannot open output for ${target.uri}")
        } ?: throw IOException("Cannot open source ${photo.documentUri}")
    }

    /**
     * Create a suggested "SnapSelect/PICK" child under [parentTreeUri] when possible.
     * Returns the child tree/document URI suitable for later persist, or null.
     */
    fun ensureSuggestedPickFolder(parentTreeUri: Uri): Uri? {
        val root = DocumentFile.fromTreeUri(context, parentTreeUri) ?: return null
        val snap = root.findFile("SnapSelect")?.takeIf { it.isDirectory }
            ?: root.createDirectory("SnapSelect")
            ?: return null
        val pick = snap.findFile("PICK")?.takeIf { it.isDirectory }
            ?: snap.createDirectory("PICK")
            ?: return null
        // Prefer a tree URI so subsequent DocumentFile.fromTreeUri works after persist.
        return try {
            val docId = DocumentsContract.getDocumentId(pick.uri)
            DocumentsContract.buildTreeDocumentUri(
                pick.uri.authority,
                docId,
            )
        } catch (_: Exception) {
            pick.uri
        }
    }

    companion object {
        private const val TAG = "SnapSelect.Export"
        private const val DEFAULT_BUFFER = 256 * 1024
    }
}
