package com.momentfix.snapselect.saf

import android.content.ContentResolver
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.DocumentsContract
import android.util.Log
import androidx.documentfile.provider.DocumentFile

/**
 * SAF tree open + persistable URI permission.
 * Spike: spike-saf-otg — ACTION_OPEN_DOCUMENT_TREE, takePersistableUriPermission,
 * DocumentFile/DocumentsContract enumeration roots.
 */
class FolderAccessService(
    private val context: Context,
) {
    private val resolver: ContentResolver get() = context.contentResolver

    fun openDocumentTreeIntent(): Intent =
        Intent(Intent.ACTION_OPEN_DOCUMENT_TREE).apply {
            addFlags(
                Intent.FLAG_GRANT_READ_URI_PERMISSION or
                    Intent.FLAG_GRANT_WRITE_URI_PERMISSION or
                    Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION or
                    Intent.FLAG_GRANT_PREFIX_URI_PERMISSION
            )
        }

    /**
     * Persist read (and write when granted) access for [treeUri].
     * Returns false if the provider rejects persist (caller should still try ephemeral use).
     */
    fun takePersistable(treeUri: Uri, wantWrite: Boolean = true): Boolean {
        val flags = Intent.FLAG_GRANT_READ_URI_PERMISSION or
            if (wantWrite) Intent.FLAG_GRANT_WRITE_URI_PERMISSION else 0
        return try {
            resolver.takePersistableUriPermission(treeUri, flags)
            Log.i(TAG, "spike-saf-otg: persisted $treeUri flags=$flags")
            true
        } catch (e: SecurityException) {
            Log.w(TAG, "spike-saf-otg: persist failed for $treeUri: ${e.message}")
            false
        }
    }

    fun documentTreeOrNull(treeUri: Uri): DocumentFile? {
        val root = DocumentFile.fromTreeUri(context, treeUri) ?: return null
        return if (root.exists()) root else null
    }

    fun isTreeReadable(treeUri: Uri): Boolean {
        return try {
            documentTreeOrNull(treeUri)?.canRead() == true
        } catch (e: Exception) {
            Log.w(TAG, "spike-saf-otg: tree unreadable $treeUri: ${e.message}")
            false
        }
    }

    fun displayName(treeUri: Uri): String {
        return try {
            DocumentFile.fromTreeUri(context, treeUri)?.name
                ?: DocumentsContract.getTreeDocumentId(treeUri)
        } catch (_: Exception) {
            treeUri.lastPathSegment ?: treeUri.toString()
        }
    }

    fun releasePersistable(treeUri: Uri) {
        val persisted = resolver.persistedUriPermissions.filter { it.uri == treeUri }
        for (p in persisted) {
            val flags = (if (p.isReadPermission) Intent.FLAG_GRANT_READ_URI_PERMISSION else 0) or
                (if (p.isWritePermission) Intent.FLAG_GRANT_WRITE_URI_PERMISSION else 0)
            try {
                resolver.releasePersistableUriPermission(treeUri, flags)
            } catch (_: SecurityException) {
                // ignore
            }
        }
    }

    companion object {
        private const val TAG = "SnapSelect.SAF"
    }
}
