package com.momentfix.snapselect.data

import com.momentfix.snapselect.data.db.AppDatabase
import com.momentfix.snapselect.data.db.PhotoStateEntity
import com.momentfix.snapselect.data.db.SessionEntity
import com.momentfix.snapselect.model.MediaKind
import com.momentfix.snapselect.model.PhotoRecord
import com.momentfix.snapselect.model.SelectState
import java.util.UUID

/**
 * App-internal session + PICK/REJECT persistence (Room). Originals on SD are never modified.
 */
class SessionRepository(
    private val db: AppDatabase,
) {
    private val dao get() = db.sessionDao()

    suspend fun ensureSession(
        sourceTreeUri: String,
        displayName: String,
        exportTreeUri: String?,
    ): SessionEntity {
        val existing = dao.findBySourceUri(sourceTreeUri)
        val now = System.currentTimeMillis()
        if (existing != null) {
            val updated = existing.copy(
                displayName = displayName,
                exportTreeUri = exportTreeUri ?: existing.exportTreeUri,
                updatedAt = now,
            )
            dao.upsertSession(updated)
            return updated
        }
        val created = SessionEntity(
            id = UUID.randomUUID().toString(),
            displayName = displayName,
            sourceTreeUri = sourceTreeUri,
            exportTreeUri = exportTreeUri,
            createdAt = now,
            updatedAt = now,
        )
        dao.upsertSession(created)
        return created
    }

    suspend fun loadStates(sessionId: String): Map<String, SelectState> {
        return dao.photoStates(sessionId).associate { entity ->
            entity.photoKey to (runCatching { SelectState.valueOf(entity.state) }.getOrDefault(SelectState.UNSET))
        }
    }

    /** Also index by relativePath for remount re-match. */
    suspend fun loadStatesByPath(sessionId: String): Map<String, SelectState> {
        return dao.photoStates(sessionId).associate { entity ->
            entity.relativePath to (runCatching { SelectState.valueOf(entity.state) }.getOrDefault(SelectState.UNSET))
        }
    }

    suspend fun savePhotoState(sessionId: String, photo: PhotoRecord) {
        if (photo.state == SelectState.UNSET) {
            dao.deletePhotoState(sessionId, photo.id)
            // Also clear path-keyed row if different
            if (photo.id != photo.relativePath) {
                dao.deletePhotoState(sessionId, photo.relativePath)
            }
            return
        }
        dao.upsertPhotoStates(
            listOf(
                PhotoStateEntity(
                    sessionId = sessionId,
                    photoKey = photo.id,
                    relativePath = photo.relativePath,
                    fileName = photo.fileName,
                    fileSize = photo.fileSize,
                    lastModified = photo.lastModified,
                    kind = photo.kind.name,
                    state = photo.state.name,
                    updatedAt = photo.updatedAt,
                )
            )
        )
    }

    suspend fun updateExportUri(sessionId: String, exportUri: String?) {
        dao.updateExportUri(sessionId, exportUri, System.currentTimeMillis())
    }

    fun mergePersistedState(
        photo: PhotoRecord,
        byId: Map<String, SelectState>,
        byPath: Map<String, SelectState>,
    ): PhotoRecord {
        val prior = byId[photo.id] ?: byPath[photo.relativePath] ?: return photo
        if (prior == SelectState.UNSET) return photo
        return photo.copy(state = prior)
    }

    companion object {
        fun kindOrJpeg(raw: String): MediaKind =
            runCatching { MediaKind.valueOf(raw) }.getOrDefault(MediaKind.JPEG)
    }
}
