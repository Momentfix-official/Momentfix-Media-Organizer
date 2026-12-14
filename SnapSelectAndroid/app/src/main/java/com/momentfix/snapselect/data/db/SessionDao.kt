package com.momentfix.snapselect.data.db

import androidx.room.Dao
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.Query
import androidx.room.Upsert

@Dao
interface SessionDao {
    @Query("SELECT * FROM sessions WHERE sourceTreeUri = :uri LIMIT 1")
    suspend fun findBySourceUri(uri: String): SessionEntity?

    @Query("SELECT * FROM sessions ORDER BY updatedAt DESC LIMIT 1")
    suspend fun latestSession(): SessionEntity?

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertSession(session: SessionEntity)

    @Query("UPDATE sessions SET exportTreeUri = :exportUri, updatedAt = :updatedAt WHERE id = :sessionId")
    suspend fun updateExportUri(sessionId: String, exportUri: String?, updatedAt: Long)

    @Query("SELECT * FROM photo_states WHERE sessionId = :sessionId")
    suspend fun photoStates(sessionId: String): List<PhotoStateEntity>

    @Upsert
    suspend fun upsertPhotoStates(states: List<PhotoStateEntity>)

    @Query("DELETE FROM photo_states WHERE sessionId = :sessionId AND photoKey = :photoKey")
    suspend fun deletePhotoState(sessionId: String, photoKey: String)
}
