package com.momentfix.snapselect.ui

import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.momentfix.snapselect.model.SelectState

private val SnapBg = Color(0xFF0E0E0E)
private val SnapAccent = Color(0xFFFDF686)
private val SnapMuted = Color(0xFF9A9A9A)

@Composable
fun SnapSelectApp(viewModel: AppViewModel) {
    val state by viewModel.state.collectAsState()

    val sourcePicker = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.OpenDocumentTree(),
    ) { uri -> if (uri != null) viewModel.onSourceTreePicked(uri) }

    val exportPicker = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.OpenDocumentTree(),
    ) { uri -> if (uri != null) viewModel.onExportTreePicked(uri) }

    MaterialTheme(
        colorScheme = darkColorScheme(
            primary = SnapAccent,
            onPrimary = Color.Black,
            background = SnapBg,
            surface = Color(0xFF1A1A1A),
            onBackground = Color.White,
            onSurface = Color.White,
        )
    ) {
        Surface(modifier = Modifier.fillMaxSize(), color = SnapBg) {
            when (val dest = state.destination) {
                is NavDestination.Grid -> {
                    Column(
                        modifier = Modifier
                            .fillMaxSize()
                            .statusBarsPadding(),
                    ) {
                        GridScreen(
                            state = state,
                            previewRepository = viewModel.previewRepository,
                            onOpenSource = { sourcePicker.launch(null) },
                            onRetry = viewModel::retrySource,
                            onOpenExport = { exportPicker.launch(null) },
                            onExport = viewModel::exportPicks,
                            onFilter = viewModel::setFilter,
                            onSort = viewModel::setSort,
                            onOpenViewer = viewModel::openViewer,
                            onTogglePick = viewModel::togglePick,
                            onToggleReject = viewModel::toggleReject,
                        )
                        SpikeLogFooter(state = state)
                    }
                }

                is NavDestination.Viewer -> {
                    BackHandler { viewModel.closeViewer() }
                    ViewerScreen(
                        photos = state.visiblePhotos,
                        index = dest.index,
                        previewRepository = viewModel.previewRepository,
                        onIndexChange = viewModel::setViewerIndex,
                        onClose = viewModel::closeViewer,
                        onTogglePick = viewModel::togglePick,
                        onSetReject = { id ->
                            viewModel.setPhotoState(id, SelectState.REJECT)
                        },
                        onCompare = viewModel::openCompareFromViewer,
                        canCompare = state.visiblePhotos.size >= 2,
                    )
                }

                is NavDestination.Compare -> {
                    BackHandler { viewModel.closeCompare() }
                    val left = state.photos.firstOrNull { it.id == dest.leftId }
                    val right = state.photos.firstOrNull { it.id == dest.rightId }
                    CompareScreen(
                        left = left,
                        right = right,
                        sharedZoom = state.compareZoom,
                        previewRepository = viewModel.previewRepository,
                        onZoomChange = viewModel::setCompareZoom,
                        onClose = viewModel::closeCompare,
                        onTogglePick = viewModel::togglePick,
                        onShiftNeighbor = viewModel::shiftCompareNeighbor,
                    )
                }

                is NavDestination.LrHandoff -> {
                    BackHandler { viewModel.closeLrHandoff() }
                    LrHandoffScreen(
                        copiedCount = dest.copiedCount,
                        exportFolderName = state.exportName,
                        shareIntent = viewModel.sharePicksIntent(),
                        openLrIntent = viewModel.openLightroomIntent(),
                        onDone = viewModel::closeLrHandoff,
                    )
                }
            }
        }
    }
}

@Composable
private fun SpikeLogFooter(state: UiState) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .heightIn(max = 100.dp)
            .background(Color(0xFF121212))
            .padding(8.dp)
            .verticalScroll(rememberScrollState()),
    ) {
        Text("Spike / progress log", color = SnapMuted, fontSize = 11.sp)
        state.spikeLog.takeLast(6).forEach { line ->
            Text(
                text = "[${line.tag}] ${line.message}",
                color = SnapMuted,
                fontSize = 10.sp,
                fontFamily = FontFamily.Monospace,
            )
        }
    }
}
