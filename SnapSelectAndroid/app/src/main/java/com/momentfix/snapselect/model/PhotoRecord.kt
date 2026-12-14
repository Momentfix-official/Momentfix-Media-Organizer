package com.momentfix.snapselect.model

enum class SelectState {
    UNSET,
    PICK,
    REJECT,
}

/**
 * One photo under a SAF tree. [documentId] is the stable DocumentsContract id when available;
 * [relativePath] is used for display / re-match after reselect.
 */
data class PhotoRecord(
    val documentId: String,
    val relativePath: String,
    val fileName: String,
    val fileSize: Long,
    val lastModified: Long,
    val kind: MediaKind,
    val documentUri: String,
    val state: SelectState = SelectState.UNSET,
    val updatedAt: Long = System.currentTimeMillis(),
) {
    val id: String get() = documentId.ifBlank { relativePath }
}
