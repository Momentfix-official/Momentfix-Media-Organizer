package com.momentfix.snapselect.data

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map

private val Context.snapSelectDataStore: DataStore<Preferences> by preferencesDataStore(
    name = "snapselect_uris"
)

/**
 * Persistable SAF tree URI strings (source + export).
 * Spike: spike-saf-otg / export-memory.
 */
class UriStore(private val context: Context) {
    private object Keys {
        val SOURCE_TREE = stringPreferencesKey("source_tree_uri")
        val EXPORT_TREE = stringPreferencesKey("export_tree_uri")
        val SOURCE_DISPLAY = stringPreferencesKey("source_display_name")
        val EXPORT_DISPLAY = stringPreferencesKey("export_display_name")
    }

    val sourceTreeUri: Flow<String?> =
        context.snapSelectDataStore.data.map { it[Keys.SOURCE_TREE] }

    val exportTreeUri: Flow<String?> =
        context.snapSelectDataStore.data.map { it[Keys.EXPORT_TREE] }

    val sourceDisplayName: Flow<String?> =
        context.snapSelectDataStore.data.map { it[Keys.SOURCE_DISPLAY] }

    val exportDisplayName: Flow<String?> =
        context.snapSelectDataStore.data.map { it[Keys.EXPORT_DISPLAY] }

    suspend fun saveSource(uri: String, displayName: String?) {
        context.snapSelectDataStore.edit { prefs ->
            prefs[Keys.SOURCE_TREE] = uri
            if (displayName != null) prefs[Keys.SOURCE_DISPLAY] = displayName
        }
    }

    suspend fun saveExport(uri: String, displayName: String?) {
        context.snapSelectDataStore.edit { prefs ->
            prefs[Keys.EXPORT_TREE] = uri
            if (displayName != null) prefs[Keys.EXPORT_DISPLAY] = displayName
        }
    }

    suspend fun clearSource() {
        context.snapSelectDataStore.edit { prefs ->
            prefs.remove(Keys.SOURCE_TREE)
            prefs.remove(Keys.SOURCE_DISPLAY)
        }
    }
}
