package com.momentfix.snapselect.ui

import android.app.Application
import android.net.Uri
import android.util.Log
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.momentfix.snapselect.data.UriStore
import com.momentfix.snapselect.export.ExportProgress
import com.momentfix.snapselect.export.ExportService
import com.momentfix.snapselect.model.PhotoRecord
import com.momentfix.snapselect.model.SelectState
import com.momentfix.snapselect.preview.PreviewRepository
import com.momentfix.snapselect.saf.FolderAccessService
import com.momentfix.snapselect.saf.MediaEnumerator
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class SpikeLogLine(val tag: String, val message: String)

data class UiState(
    val sourceUri: Uri? = null,
    val sourceName: String? = null,
    val exportUri: Uri? = null,
    val exportName: String? = null,
    val photos: List<PhotoRecord> = emptyList(),
    val scanned: Int = 0,
    val skipped: Int = 0,
    val enumerating: Boolean = false,
    val sourceUnavailable: Boolean = false,
    val exportProgress: ExportProgress? = null,
    val exportMessage: String? = null,
    val spikeLog: List<SpikeLogLine> = emptyList(),
) {
    val pickCount: Int get() = photos.count { it.state == SelectState.PICK }
    val rejectCount: Int get() = photos.count { it.state == SelectState.REJECT }
}

class AppViewModel(application: Application) : AndroidViewModel(application) {
    private val folderAccess = FolderAccessService(application)
    private val enumerator = MediaEnumerator(application)
    private val uriStore = UriStore(application)
    private val exportService = ExportService(application)
    val previewRepository = PreviewRepository(application)

    private val _state = MutableStateFlow(UiState())
    val state: StateFlow<UiState> = _state.asStateFlow()

    private var enumJob: Job? = null

    init {
        viewModelScope.launch {
            restorePersistedUris()
        }
    }

    fun openTreeIntent() = folderAccess.openDocumentTreeIntent()

    fun onSourceTreePicked(uri: Uri) {
        viewModelScope.launch {
            folderAccess.takePersistable(uri, wantWrite = false)
            val name = folderAccess.displayName(uri)
            uriStore.saveSource(uri.toString(), name)
            appendLog("spike-saf-otg", "source tree=$uri name=$name")
            _state.update {
                it.copy(
                    sourceUri = uri,
                    sourceName = name,
                    sourceUnavailable = false,
                    exportMessage = null,
                )
            }
            startEnumeration(uri)
        }
    }

    fun onExportTreePicked(uri: Uri) {
        viewModelScope.launch {
            folderAccess.takePersistable(uri, wantWrite = true)
            val name = folderAccess.displayName(uri)
            uriStore.saveExport(uri.toString(), name)
            appendLog("export-memory", "export tree=$uri name=$name")
            _state.update {
                it.copy(exportUri = uri, exportName = name, exportMessage = null)
            }
        }
    }

    fun retrySource() {
        val uri = _state.value.sourceUri ?: return
        if (!folderAccess.isTreeReadable(uri)) {
            _state.update { it.copy(sourceUnavailable = true) }
            appendLog("spike-saf-otg", "retry failed — tree unreadable")
            return
        }
        startEnumeration(uri)
    }

    fun togglePick(photoId: String) {
        _state.update { s ->
            s.copy(
                photos = s.photos.map { p ->
                    if (p.id != photoId) p
                    else {
                        val next = when (p.state) {
                            SelectState.PICK -> SelectState.UNSET
                            else -> SelectState.PICK
                        }
                        p.copy(state = next, updatedAt = System.currentTimeMillis())
                    }
                }
            )
        }
    }

    fun toggleReject(photoId: String) {
        _state.update { s ->
            s.copy(
                photos = s.photos.map { p ->
                    if (p.id != photoId) p
                    else {
                        val next = when (p.state) {
                            SelectState.REJECT -> SelectState.UNSET
                            else -> SelectState.REJECT
                        }
                        p.copy(state = next, updatedAt = System.currentTimeMillis())
                    }
                }
            )
        }
    }

    fun exportPicks() {
        val exportUri = _state.value.exportUri
        if (exportUri == null) {
            _state.update { it.copy(exportMessage = "Choose an export folder first.") }
            return
        }
        viewModelScope.launch {
            val result = exportService.exportPicks(
                photos = _state.value.photos,
                exportTreeUri = exportUri,
                onProgress = { progress ->
                    _state.update { it.copy(exportProgress = progress) }
                },
            )
            result.fold(
                onSuccess = { count ->
                    appendLog("export-memory", "copied $count PICK file(s)")
                    _state.update {
                        it.copy(
                            exportProgress = null,
                            exportMessage = "Copied $count PICK file(s). ${getApplication<Application>().getString(com.momentfix.snapselect.R.string.lr_handoff_hint)}",
                        )
                    }
                },
                onFailure = { err ->
                    appendLog("export-memory", "export failed: ${err.message ?: err}")
                    _state.update {
                        it.copy(
                            exportProgress = null,
                            exportMessage = err.message ?: err.toString(),
                        )
                    }
                },
            )
        }
    }

    private suspend fun restorePersistedUris() {
        val source = uriStore.sourceTreeUri.first()?.let(Uri::parse)
        val export = uriStore.exportTreeUri.first()?.let(Uri::parse)
        val sourceName = uriStore.sourceDisplayName.first()
        val exportName = uriStore.exportDisplayName.first()

        if (source != null) {
            val readable = folderAccess.isTreeReadable(source)
            appendLog(
                "spike-saf-otg",
                "restore source=$source readable=$readable",
            )
            _state.update {
                it.copy(
                    sourceUri = source,
                    sourceName = sourceName,
                    sourceUnavailable = !readable,
                    exportUri = export,
                    exportName = exportName,
                )
            }
            if (readable) startEnumeration(source)
        } else if (export != null) {
            _state.update { it.copy(exportUri = export, exportName = exportName) }
        }
    }

    private fun startEnumeration(treeUri: Uri) {
        enumJob?.cancel()
        enumJob = viewModelScope.launch {
            // Capture PICK/REJECT before clearing the list for rescan.
            val priorById = _state.value.photos.associate { it.id to it.state }
            val priorByPath = _state.value.photos.associate { it.relativePath to it.state }
            _state.update {
                it.copy(
                    enumerating = true,
                    photos = emptyList(),
                    scanned = 0,
                    skipped = 0,
                    sourceUnavailable = false,
                )
            }
            try {
                enumerator.enumerate(treeUri) { progress ->
                    val merged = progress.photos.map { photo ->
                        val prior = priorById[photo.id]
                            ?: priorByPath[photo.relativePath]
                        if (prior != null && prior != SelectState.UNSET) {
                            photo.copy(state = prior)
                        } else photo
                    }
                    _state.update {
                        it.copy(
                            photos = merged,
                            scanned = progress.scannedFileCount,
                            skipped = progress.skippedNonPhotoCount,
                            enumerating = !progress.isFinished,
                        )
                    }
                }
                appendLog(
                    "spike-saf-otg",
                    "enum finished photos=${_state.value.photos.size} skipped=${_state.value.skipped}",
                )
            } catch (e: Exception) {
                Log.e(TAG, "enumeration failed", e)
                appendLog("spike-saf-otg", "enum error: ${e.message}")
                _state.update {
                    it.copy(enumerating = false, sourceUnavailable = true)
                }
            }
        }
    }

    private fun appendLog(tag: String, message: String) {
        Log.i(TAG, "$tag: $message")
        _state.update {
            it.copy(spikeLog = (it.spikeLog + SpikeLogLine(tag, message)).takeLast(40))
        }
    }

    companion object {
        private const val TAG = "SnapSelect.VM"
    }
}
