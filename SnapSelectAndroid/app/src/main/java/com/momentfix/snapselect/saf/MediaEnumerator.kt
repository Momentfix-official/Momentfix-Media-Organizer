package com.momentfix.snapselect.saf

import android.content.ContentResolver
import android.content.Context
import android.net.Uri
import android.provider.DocumentsContract
import android.util.Log
import com.momentfix.snapselect.model.MediaKind
import com.momentfix.snapselect.model.PhotoRecord
import com.momentfix.snapselect.util.ConcurrencyLimits
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.withContext
import kotlin.coroutines.coroutineContext

/**
 * Progressive CR3/JPEG enumeration under a SAF tree — metadata first, batched yields, MP4 ignored.
 * Designed for ~3000 files without blocking the UI waiting for the full library.
 */
class MediaEnumerator(
    private val context: Context,
) {
    data class Progress(
        val photos: List<PhotoRecord>,
        val scannedFileCount: Int,
        val skippedNonPhotoCount: Int,
        val isFinished: Boolean,
    )

    private val resolver: ContentResolver get() = context.contentResolver

    /**
     * Recursively enumerate [treeUri], invoking [onBatch] after each batch (and once finished).
     * Only CR3/JPEG are included; other extensions (e.g. MP4) increment [Progress.skippedNonPhotoCount].
     */
    suspend fun enumerate(
        treeUri: Uri,
        onBatch: suspend (Progress) -> Unit,
    ) = withContext(Dispatchers.IO) {
        val treeDocId = DocumentsContract.getTreeDocumentId(treeUri)
        val photos = ArrayList<PhotoRecord>(512)
        var scanned = 0
        var skipped = 0
        var pendingEmit = false
        val batchBuffer = ArrayList<PhotoRecord>(ConcurrencyLimits.ENUMERATION_BATCH_SIZE)

        suspend fun emit(finished: Boolean) {
            photos.sortWith(PHOTO_COMPARATOR)
            onBatch(
                Progress(
                    photos = photos.toList(),
                    scannedFileCount = scanned,
                    skippedNonPhotoCount = skipped,
                    isFinished = finished,
                )
            )
        }

        // BFS stack: documentId → relative path prefix
        val stack = ArrayDeque<Pair<String, String>>()
        stack.addLast(treeDocId to "")

        while (stack.isNotEmpty()) {
            coroutineContext.ensureActive()
            val (parentDocId, pathPrefix) = stack.removeLast()
            val childrenUri = DocumentsContract.buildChildDocumentsUriUsingTree(
                treeUri,
                parentDocId,
            )

            resolver.query(
                childrenUri,
                PROJECTION,
                null,
                null,
                null,
            )?.use { cursor ->
                val idIdx = cursor.getColumnIndexOrThrow(DocumentsContract.Document.COLUMN_DOCUMENT_ID)
                val nameIdx = cursor.getColumnIndexOrThrow(DocumentsContract.Document.COLUMN_DISPLAY_NAME)
                val mimeIdx = cursor.getColumnIndexOrThrow(DocumentsContract.Document.COLUMN_MIME_TYPE)
                val sizeIdx = cursor.getColumnIndexOrThrow(DocumentsContract.Document.COLUMN_SIZE)
                val modIdx = cursor.getColumnIndexOrThrow(DocumentsContract.Document.COLUMN_LAST_MODIFIED)

                while (cursor.moveToNext()) {
                    scanned++
                    val docId = cursor.getString(idIdx)
                    val name = cursor.getString(nameIdx) ?: continue
                    val mime = cursor.getString(mimeIdx) ?: ""
                    val size = if (cursor.isNull(sizeIdx)) 0L else cursor.getLong(sizeIdx)
                    val lastMod = if (cursor.isNull(modIdx)) 0L else cursor.getLong(modIdx)
                    val relative = if (pathPrefix.isEmpty()) name else "$pathPrefix/$name"

                    if (DocumentsContract.Document.MIME_TYPE_DIR == mime) {
                        stack.addLast(docId to relative)
                        continue
                    }

                    val kind = MediaKind.fromFileName(name)
                    if (kind == null) {
                        skipped++
                        continue
                    }

                    val docUri = DocumentsContract.buildDocumentUriUsingTree(treeUri, docId)
                    batchBuffer.add(
                        PhotoRecord(
                            documentId = docId,
                            relativePath = relative,
                            fileName = name,
                            fileSize = size,
                            lastModified = lastMod,
                            kind = kind,
                            documentUri = docUri.toString(),
                        )
                    )
                    if (batchBuffer.size >= ConcurrencyLimits.ENUMERATION_BATCH_SIZE) {
                        photos.addAll(batchBuffer)
                        batchBuffer.clear()
                        // Defer emit until after cursor closes (suspend not allowed in use block path below).
                        pendingEmit = true
                    }
                }
            }

            if (pendingEmit) {
                pendingEmit = false
                emit(finished = false)
            } else if (batchBuffer.isNotEmpty() && photos.size + batchBuffer.size >= 32 && photos.isEmpty()) {
                // First paint ASAP so grid isn't empty during deep DCIM walks.
                photos.addAll(batchBuffer)
                batchBuffer.clear()
                emit(finished = false)
            }
        }

        if (batchBuffer.isNotEmpty()) {
            photos.addAll(batchBuffer)
            batchBuffer.clear()
        }
        emit(finished = true)
        Log.i(
            TAG,
            "spike-saf-otg: enum done scanned=$scanned photos=${photos.size} skipped=$skipped",
        )
    }

    companion object {
        private const val TAG = "SnapSelect.Enum"

        private val PROJECTION = arrayOf(
            DocumentsContract.Document.COLUMN_DOCUMENT_ID,
            DocumentsContract.Document.COLUMN_DISPLAY_NAME,
            DocumentsContract.Document.COLUMN_MIME_TYPE,
            DocumentsContract.Document.COLUMN_SIZE,
            DocumentsContract.Document.COLUMN_LAST_MODIFIED,
        )

        private val PHOTO_COMPARATOR = Comparator<PhotoRecord> { a, b ->
            val byTime = b.lastModified.compareTo(a.lastModified)
            if (byTime != 0) byTime else a.fileName.compareTo(b.fileName, ignoreCase = true)
        }
    }
}
