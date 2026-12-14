package com.momentfix.snapselect.data.db

import androidx.room.Entity
import androidx.room.ForeignKey
import androidx.room.Index
import androidx.room.PrimaryKey

@Entity(tableName = "sessions")
data class SessionEntity(
    @PrimaryKey val id: String,
    val displayName: String,
    val sourceTreeUri: String,
    val exportTreeUri: String?,
    val createdAt: Long,
    val updatedAt: Long,
)

@Entity(
    tableName = "photo_states",
    primaryKeys = ["sessionId", "photoKey"],
    foreignKeys = [
        ForeignKey(
            entity = SessionEntity::class,
            parentColumns = ["id"],
            childColumns = ["sessionId"],
            onDelete = ForeignKey.CASCADE,
        ),
    ],
    indices = [Index("sessionId"), Index("relativePath")],
)
data class PhotoStateEntity(
    val sessionId: String,
    /** Prefer documentId; fall back to relativePath. */
    val photoKey: String,
    val relativePath: String,
    val fileName: String,
    val fileSize: Long,
    val lastModified: Long,
    val kind: String,
    val state: String,
    val updatedAt: Long,
)
