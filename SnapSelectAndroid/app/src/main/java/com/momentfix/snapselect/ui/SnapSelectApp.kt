package com.momentfix.snapselect.ui

import android.graphics.Bitmap
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.momentfix.snapselect.model.PhotoRecord
import com.momentfix.snapselect.model.SelectState
import com.momentfix.snapselect.preview.PreviewRepository

private val SnapBg = Color(0xFF0E0E0E)
private val SnapAccent = Color(0xFFFDF686)
private val SnapPick = Color(0xFF3DDC84)
private val SnapReject = Color(0xFFFF6B6B)
private val SnapMuted = Color(0xFF9A9A9A)

@Composable
fun SnapSelectApp(viewModel: AppViewModel) {
    val state by viewModel.state.collectAsState()

    val sourcePicker = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.OpenDocumentTree(),
    ) { uri ->
        if (uri != null) viewModel.onSourceTreePicked(uri)
    }

    val exportPicker = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.OpenDocumentTree(),
    ) { uri ->
        if (uri != null) viewModel.onExportTreePicked(uri)
    }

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
            Column(
                modifier = Modifier
                    .fillMaxSize()
                    .statusBarsPadding(),
            ) {
                TopBar(
                    state = state,
                    onOpenSource = { sourcePicker.launch(null) },
                    onRetry = viewModel::retrySource,
                    onOpenExport = { exportPicker.launch(null) },
                    onExport = viewModel::exportPicks,
                )

                when {
                    state.sourceUnavailable -> UnavailablePane(
                        onChooseAgain = { sourcePicker.launch(null) },
                    )
                    state.sourceUri == null -> EmptyPane(
                        onOpen = { sourcePicker.launch(null) },
                    )
                    else -> PhotoGrid(
                        photos = state.photos,
                        previewRepository = viewModel.previewRepository,
                        onTogglePick = viewModel::togglePick,
                        onToggleReject = viewModel::toggleReject,
                    )
                }

                SpikeLogFooter(state = state)
            }
        }
    }
}

@Composable
private fun TopBar(
    state: UiState,
    onOpenSource: () -> Unit,
    onRetry: () -> Unit,
    onOpenExport: () -> Unit,
    onExport: () -> Unit,
) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 16.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Text(
            text = "SnapSelect",
            color = SnapAccent,
            fontSize = 28.sp,
            fontWeight = FontWeight.Bold,
            fontFamily = FontFamily.Serif,
        )
        Text(
            text = state.sourceName?.let { "Folder: $it" } ?: "No folder open",
            color = SnapMuted,
            fontSize = 13.sp,
        )
        Text(
            text = buildString {
                append("${state.photos.size} photos")
                if (state.enumerating) append(" · scanning ${state.scanned}")
                if (state.skipped > 0) append(" · skipped ${state.skipped} (MP4/other)")
                append(" · PICK ${state.pickCount} · REJECT ${state.rejectCount}")
            },
            color = Color.White,
            fontSize = 13.sp,
        )
        if (state.enumerating) {
            LinearProgressIndicator(
                modifier = Modifier.fillMaxWidth(),
                color = SnapAccent,
                trackColor = Color(0xFF333333),
            )
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(
                onClick = onOpenSource,
                colors = ButtonDefaults.buttonColors(
                    containerColor = SnapAccent,
                    contentColor = Color.Black,
                ),
            ) { Text("Open folder") }
            if (state.sourceUri != null) {
                OutlinedButton(onClick = onRetry) { Text("Rescan") }
            }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedButton(onClick = onOpenExport) {
                Text(state.exportName?.let { "Export: $it" } ?: "Set export folder")
            }
            Button(
                onClick = onExport,
                enabled = state.pickCount > 0 && state.exportUri != null,
                colors = ButtonDefaults.buttonColors(
                    containerColor = SnapPick,
                    contentColor = Color.Black,
                ),
            ) { Text("Copy PICKs") }
        }
        state.exportProgress?.let { p ->
            Text(
                text = "Copying ${p.completed}/${p.total} ${p.currentFileName.orEmpty()}",
                color = SnapMuted,
                fontSize = 12.sp,
            )
        }
        state.exportMessage?.let { msg ->
            Text(text = msg, color = SnapAccent, fontSize = 12.sp)
        }
    }
}

@Composable
private fun ColumnScope.EmptyPane(onOpen: () -> Unit) {
    Box(
        modifier = Modifier
            .fillMaxWidth()
            .weight(1f)
            .padding(24.dp),
        contentAlignment = Alignment.Center,
    ) {
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Text(
                text = "Open a DCIM (or SD) folder via USB-OTG.",
                color = Color.White,
                fontSize = 16.sp,
            )
            Text(
                text = "CR3 and JPEG only — MP4 ignored. Progressive scan for ~3000 files.",
                color = SnapMuted,
                fontSize = 13.sp,
                modifier = Modifier.padding(top = 8.dp, bottom = 16.dp),
            )
            Button(
                onClick = onOpen,
                colors = ButtonDefaults.buttonColors(
                    containerColor = SnapAccent,
                    contentColor = Color.Black,
                ),
            ) { Text("Open folder") }
        }
    }
}

@Composable
private fun ColumnScope.UnavailablePane(onChooseAgain: () -> Unit) {
    Box(
        modifier = Modifier
            .fillMaxWidth()
            .weight(1f)
            .padding(24.dp),
        contentAlignment = Alignment.Center,
    ) {
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Text(
                text = "SD / folder unavailable. Reconnect and choose again. PICK/REJECT stay in the app.",
                color = Color.White,
            )
            Button(
                onClick = onChooseAgain,
                modifier = Modifier.padding(top = 16.dp),
                colors = ButtonDefaults.buttonColors(
                    containerColor = SnapAccent,
                    contentColor = Color.Black,
                ),
            ) { Text("Choose folder again") }
        }
    }
}

@Composable
private fun ColumnScope.PhotoGrid(
    photos: List<PhotoRecord>,
    previewRepository: PreviewRepository,
    onTogglePick: (String) -> Unit,
    onToggleReject: (String) -> Unit,
) {
    LazyVerticalGrid(
        columns = GridCells.Adaptive(minSize = 110.dp),
        modifier = Modifier
            .fillMaxWidth()
            .weight(1f),
        contentPadding = PaddingValues(8.dp),
        verticalArrangement = Arrangement.spacedBy(6.dp),
        horizontalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        items(photos, key = { it.id }) { photo ->
            PhotoCell(
                photo = photo,
                previewRepository = previewRepository,
                onTogglePick = { onTogglePick(photo.id) },
                onToggleReject = { onToggleReject(photo.id) },
            )
        }
    }
}

@Composable
private fun PhotoCell(
    photo: PhotoRecord,
    previewRepository: PreviewRepository,
    onTogglePick: () -> Unit,
    onToggleReject: () -> Unit,
) {
    var bitmap by remember(photo.id, photo.lastModified) { mutableStateOf<Bitmap?>(null) }
    LaunchedEffect(photo.id, photo.lastModified) {
        bitmap = previewRepository.loadPreview(photo, maxEdgePx = 320)
    }

    Column(
        modifier = Modifier
            .background(Color(0xFF1C1C1C))
            .clickable(onClick = onTogglePick),
    ) {
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .aspectRatio(1f)
                .background(Color(0xFF2A2A2A)),
            contentAlignment = Alignment.Center,
        ) {
            val bmp = bitmap
            if (bmp != null) {
                Image(
                    bitmap = bmp.asImageBitmap(),
                    contentDescription = photo.fileName,
                    modifier = Modifier.fillMaxSize(),
                    contentScale = ContentScale.Crop,
                )
            } else {
                Text(
                    text = photo.kind.name,
                    color = SnapMuted,
                    fontSize = 11.sp,
                )
            }
            StateBadge(
                state = photo.state,
                modifier = Modifier
                    .align(Alignment.TopEnd)
                    .padding(4.dp),
            )
        }
        Text(
            text = photo.fileName,
            color = Color.White,
            fontSize = 10.sp,
            maxLines = 1,
            modifier = Modifier.padding(horizontal = 4.dp, vertical = 2.dp),
        )
        Row {
            TextButton(onClick = onTogglePick) {
                Text("PICK", color = SnapPick, fontSize = 11.sp)
            }
            TextButton(onClick = onToggleReject) {
                Text("REJ", color = SnapReject, fontSize = 11.sp)
            }
        }
    }
}

@Composable
private fun StateBadge(state: SelectState, modifier: Modifier = Modifier) {
    val (label, color) = when (state) {
        SelectState.PICK -> "P" to SnapPick
        SelectState.REJECT -> "R" to SnapReject
        SelectState.UNSET -> return
    }
    Text(
        text = label,
        color = Color.Black,
        fontWeight = FontWeight.Bold,
        fontSize = 11.sp,
        modifier = modifier
            .background(color)
            .padding(horizontal = 6.dp, vertical = 2.dp),
    )
}

@Composable
private fun SpikeLogFooter(state: UiState) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .heightIn(max = 120.dp)
            .background(Color(0xFF121212))
            .padding(8.dp)
            .verticalScroll(rememberScrollState()),
    ) {
        Text("Spike log", color = SnapMuted, fontSize = 11.sp)
        state.spikeLog.takeLast(8).forEach { line ->
            Text(
                text = "[${line.tag}] ${line.message}",
                color = SnapMuted,
                fontSize = 10.sp,
                fontFamily = FontFamily.Monospace,
            )
        }
    }
}
