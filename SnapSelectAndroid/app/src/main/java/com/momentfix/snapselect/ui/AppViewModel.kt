package com.momentfix.snapselect.ui

import android.app.Application
import android.content.Intent
import android.net.Uri
import android.util.Log
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.momentfix.snapselect.data.SessionRepository
import com.momentfix.snapselect.data.UriStore
import com.momentfix.snapselect.data.db.AppDatabase
import com.momentfix.snapselect.export.ExportProgress
import com.momentfix.snapselect.export.ExportService
import com.momentfix.snapselect.export.LrHandoff
import com.momentfix.snapselect.model.LibraryFilter
import com.momentfix.snapselect.model.LibrarySort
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
    val sessionId: String? = null,
    val photos: List<PhotoRecord> = emptyList(),
    val filter: LibraryFilter = LibraryFilter.ALL,
    val sort: LibrarySort = LibrarySort.DATE_NEWEST,
    val scanned: Int = 0,
    val skipped: Int = 0,
    val enumerating: Boolean = false,
    val sourceUnavailable: Boolean = false,
    val exportProgress: ExportProgress? = null,
    val exportMessage: String? = null,
    val destination: NavDestination = NavDestination.Grid,
    val compareZoom: Float = 1f,
    val spikeLog: List<SpikeLogLine> = emptyList(),
) {
    val pickCount: Int get() = photos.count { it.state == SelectState.PICK }
    val rejectCount: Int get() = photos.count { it.state == SelectState.REJECT }
    val unsetCount: Int get() = photos.count { it.state == SelectState.UNSET }

    val visiblePhotos: List<PhotoRecord>
        get() = photos
            .filter { filter.matches(it.state) }
            .sortedWith { a, b -> sort.compare(a, b) }
}

class AppViewModel(application: Application) : AndroidViewModel(application) {
    private val folderAccess = FolderAccessService(application)
    private val enumerator = MediaEnumerator(application)
    private val uriStore = UriStore(application)
    private val exportService = ExportService(application)
    private val sessions = SessionRepository(AppDatabase.get(application))
    val previewRepository = PreviewRepository(application)

    private val _state = MutableStateFlow(UiState())
    val state: StateFlow<UiState> = _state.asStateFlow()

    private var enumJob: Job? = null
    private var persistJob: Job? = null

    init {
        viewModelScope.launch { restorePersistedUris() }
    }

    fun onSourceTreePicked(uri: Uri) {
        viewModelScope.launch {
            folderAccess.takePersistable(uri, wantWrite = false)
            val name = folderAccess.displayName(uri)
            uriStore.saveSource(uri.toString(), name)
            val session = sessions.ensureSession(
                sourceTreeUri = uri.toString(),
                displayName = name,
                exportTreeUri = _state.value.exportUri?.toString(),
            )
            appendLog("spike-saf-otg", "source tree=$uri name=$name session=${session.id}")
            _state.update {
                it.copy(
                    sourceUri = uri,
                    sourceName = name,
                    sessionId = session.id,
                    sourceUnavailable = false,
                    exportMessage = null,
                    destination = NavDestination.Grid,
                )
            }
            startEnumeration(uri, session.id)
        }
    }

    fun onExportTreePicked(uri: Uri) {
        viewModelScope.launch {
            folderAccess.takePersistable(uri, wantWrite = true)
            val name = folderAccess.displayName(uri)
            uriStore.saveExport(uri.toString(), name)
            _state.value.sessionId?.let { sessions.updateExportUri(it, uri.toString()) }
            appendLog("export-memory", "export tree=$uri name=$name")
            _state.update {
                it.copy(exportUri = uri, exportName = name, exportMessage = null)
            }
        }
    }

    fun retrySource() {
        val uri = _state.value.sourceUri ?: return
        val sessionId = _state.value.sessionId
        if (!folderAccess.isTreeReadable(uri)) {
            _state.update { it.copy(sourceUnavailable = true) }
            appendLog("spike-saf-otg", "retry failed — tree unreadable")
            return
        }
        startEnumeration(uri, sessionId)
    }

    fun setFilter(filter: LibraryFilter) {
        _state.update { it.copy(filter = filter) }
    }

    fun setSort(sort: LibrarySort) {
        _state.update { it.copy(sort = sort) }
    }

    fun openViewer(photoId: String) {
        val index = _state.value.visiblePhotos.indexOfFirst { it.id == photoId }
        if (index >= 0) {
            _state.update { it.copy(destination = NavDestination.Viewer(index)) }
        }
    }

    fun setViewerIndex(index: Int) {
        val photos = _state.value.visiblePhotos
        if (photos.isEmpty()) return
        val clamped = index.coerceIn(0, photos.lastIndex)
        _state.update { it.copy(destination = NavDestination.Viewer(clamped)) }
    }

    fun closeViewer() {
        _state.update { it.copy(destination = NavDestination.Grid) }
    }

    /**
     * Compare = current + neighbor (prefer next; else previous). Disabled when < 2 visible.
     */
    fun openCompareFromViewer() {
        val visible = _state.value.visiblePhotos
        val dest = _state.value.destination as? NavDestination.Viewer ?: return
        if (visible.size < 2) return
        val left = visible[dest.index]
        val right = when {
            dest.index + 1 < visible.size -> visible[dest.index + 1]
            dest.index - 1 >= 0 -> visible[dest.index - 1]
            else -> return
        }
        _state.update {
            it.copy(
                destination = NavDestination.Compare(left.id, right.id),
                compareZoom = 1f,
            )
        }
    }

    fun shiftCompareNeighbor(delta: Int) {
        val dest = _state.value.destination as? NavDestination.Compare ?: return
        val visible = _state.value.visiblePhotos
        val leftIdx = visible.indexOfFirst { it.id == dest.leftId }
        val rightIdx = visible.indexOfFirst { it.id == dest.rightId }
        if (leftIdx < 0 || rightIdx < 0) return
        val nextRight = (rightIdx + delta).coerceIn(0, visible.lastIndex)
        if (nextRight == leftIdx) return
        _state.update {
            it.copy(
                destination = NavDestination.Compare(dest.leftId, visible[nextRight].id),
                compareZoom = 1f,
            )
        }
    }

    fun closeCompare() {
        val dest = _state.value.destination as? NavDestination.Compare
        val visible = _state.value.visiblePhotos
        val index = dest?.let { d -> visible.indexOfFirst { it.id == d.leftId } } ?: -1
        _state.update {
            it.copy(
                destination = if (index >= 0) NavDestination.Viewer(index) else NavDestination.Grid,
                compareZoom = 1f,
            )
        }
    }

    fun setCompareZoom(scale: Float) {
        _state.update { it.copy(compareZoom = scale.coerceIn(1f, 6f)) }
    }

    fun closeLrHandoff() {
        _state.update { it.copy(destination = NavDestination.Grid, exportMessage = null) }
    }

    fun togglePick(photoId: String) {
        mutateState(photoId) { current ->
            when (current) {
                SelectState.PICK -> SelectState.UNSET
                else -> SelectState.PICK
            }
        }
    }

    fun toggleReject(photoId: String) {
        mutateState(photoId) { current ->
            when (current) {
                SelectState.REJECT -> SelectState.UNSET
                else -> SelectState.REJECT
            }
        }
    }

    fun setPhotoState(photoId: String, state: SelectState) {
        mutateState(photoId) { state }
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
                    appendLog("spike-lr-handoff", LrHandoff.PENDING_DEVICE_NOTE)
                    _state.update {
                        it.copy(
                            exportProgress = null,
                            exportMessage = "Copied $count PICK file(s).",
                            destination = NavDestination.LrHandoff(count),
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

    fun sharePicksIntent(): Intent? = LrHandoff.sharePicksIntent(_state.value.photos)

    fun openLightroomIntent(): Intent = LrHandoff.openLightroomOrStore(getApplication())

    private fun mutateState(photoId: String, next: (SelectState) -> SelectState) {
        var updated: PhotoRecord? = null
        _state.update { s ->
            s.copy(
                photos = s.photos.map { p ->
                    if (p.id != photoId) p
                    else {
                        val photo = p.copy(
                            state = next(p.state),
                            updatedAt = System.currentTimeMillis(),
                        )
                        updated = photo
                        photo
                    }
                }
            )
        }
        val sessionId = _state.value.sessionId
        val photo = updated
        if (sessionId != null && photo != null) {
            persistJob?.cancel()
            persistJob = viewModelScope.launch {
                sessions.savePhotoState(sessionId, photo)
            }
        }
    }

    private suspend fun restorePersistedUris() {
        val source = uriStore.sourceTreeUri.first()?.let(Uri::parse)
        val export = uriStore.exportTreeUri.first()?.let(Uri::parse)
        val sourceName = uriStore.sourceDisplayName.first()
        val exportName = uriStore.exportDisplayName.first()

        if (source != null) {
            val readable = folderAccess.isTreeReadable(source)
            val session = sessions.ensureSession(
                sourceTreeUri = source.toString(),
                displayName = sourceName ?: folderAccess.displayName(source),
                exportTreeUri = export?.toString(),
            )
            appendLog("spike-saf-otg", "restore source=$source readable=$readable")
            _state.update {
                it.copy(
                    sourceUri = source,
                    sourceName = sourceName,
                    sourceUnavailable = !readable,
                    exportUri = export,
                    exportName = exportName,
                    sessionId = session.id,
                )
            }
            if (readable) startEnumeration(source, session.id)
        } else if (export != null) {
            _state.update { it.copy(exportUri = export, exportName = exportName) }
        }
    }

    private fun startEnumeration(treeUri: Uri, sessionId: String?) {
        enumJob?.cancel()
        enumJob = viewModelScope.launch {
            val memoryById = _state.value.photos.associate { it.id to it.state }
            val memoryByPath = _state.value.photos.associate { it.relativePath to it.state }
            val dbById = sessionId?.let { sessions.loadStates(it) }.orEmpty()
            val dbByPath = sessionId?.let { sessions.loadStatesByPath(it) }.orEmpty()
            val byId = dbById + memoryById
            val byPath = dbByPath + memoryByPath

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
                        sessions.mergePersistedState(photo, byId, byPath)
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
                    "folder-browse",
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
