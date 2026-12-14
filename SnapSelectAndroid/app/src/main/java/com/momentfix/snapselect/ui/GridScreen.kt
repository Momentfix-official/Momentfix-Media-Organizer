package com.momentfix.snapselect.ui

import android.graphics.Bitmap
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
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
import com.momentfix.snapselect.model.LibraryFilter
import com.momentfix.snapselect.model.LibrarySort
import com.momentfix.snapselect.model.PhotoRecord
import com.momentfix.snapselect.model.SelectState
import com.momentfix.snapselect.preview.PreviewRepository

private val SnapAccent = Color(0xFFFDF686)
private val SnapPick = Color(0xFF3DDC84)
private val SnapReject = Color(0xFFFF6B6B)
private val SnapMuted = Color(0xFF9A9A9A)

@Composable
fun ColumnScope.GridScreen(
    state: UiState,
    previewRepository: PreviewRepository,
    onOpenSource: () -> Unit,
    onRetry: () -> Unit,
    onOpenExport: () -> Unit,
    onExport: () -> Unit,
    onFilter: (LibraryFilter) -> Unit,
    onSort: (LibrarySort) -> Unit,
    onOpenViewer: (String) -> Unit,
    onTogglePick: (String) -> Unit,
    onToggleReject: (String) -> Unit,
) {
    when {
        state.sourceUnavailable -> UnavailablePane(onChooseAgain = onOpenSource)
        state.sourceUri == null -> EmptyPane(onOpen = onOpenSource)
        else -> {
            GridChrome(
                state = state,
                onOpenSource = onOpenSource,
                onRetry = onRetry,
                onOpenExport = onOpenExport,
                onExport = onExport,
                onFilter = onFilter,
                onSort = onSort,
            )
            PhotoGrid(
                photos = state.visiblePhotos,
                previewRepository = previewRepository,
                onOpen = onOpenViewer,
                onTogglePick = onTogglePick,
                onToggleReject = onToggleReject,
            )
        }
    }
}

@Composable
private fun GridChrome(
    state: UiState,
    onOpenSource: () -> Unit,
    onRetry: () -> Unit,
    onOpenExport: () -> Unit,
    onExport: () -> Unit,
    onFilter: (LibraryFilter) -> Unit,
    onSort: (LibrarySort) -> Unit,
) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 16.dp, vertical = 10.dp),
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
                if (state.skipped > 0) append(" · skipped ${state.skipped}")
                append(" · PICK ${state.pickCount} · REJECT ${state.rejectCount} · unset ${state.unsetCount}")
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
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .horizontalScroll(rememberScrollState()),
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            LibraryFilter.entries.forEach { filter ->
                FilterChip(
                    selected = state.filter == filter,
                    onClick = { onFilter(filter) },
                    label = { Text(filter.title) },
                    colors = FilterChipDefaults.filterChipColors(
                        selectedContainerColor = SnapAccent,
                        selectedLabelColor = Color.Black,
                    ),
                )
            }
        }
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .horizontalScroll(rememberScrollState()),
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            LibrarySort.entries.forEach { sort ->
                FilterChip(
                    selected = state.sort == sort,
                    onClick = { onSort(sort) },
                    label = { Text(sort.title, fontSize = 12.sp) },
                    colors = FilterChipDefaults.filterChipColors(
                        selectedContainerColor = Color(0xFF444444),
                        selectedLabelColor = Color.White,
                    ),
                )
            }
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
            ) { Text("Copy PICKs (${state.pickCount})") }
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
            Text("Open a DCIM (or SD) folder via USB-OTG.", color = Color.White, fontSize = 16.sp)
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

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun ColumnScope.PhotoGrid(
    photos: List<PhotoRecord>,
    previewRepository: PreviewRepository,
    onOpen: (String) -> Unit,
    onTogglePick: (String) -> Unit,
    onToggleReject: (String) -> Unit,
) {
    LazyVerticalGrid(
        columns = GridCells.Adaptive(minSize = 108.dp),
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
                onOpen = { onOpen(photo.id) },
                onTogglePick = { onTogglePick(photo.id) },
                onToggleReject = { onToggleReject(photo.id) },
            )
        }
    }
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun PhotoCell(
    photo: PhotoRecord,
    previewRepository: PreviewRepository,
    onOpen: () -> Unit,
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
            .combinedClickable(
                onClick = onOpen,
                onLongClick = onTogglePick,
            ),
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
                Text(text = photo.kind.name, color = SnapMuted, fontSize = 11.sp)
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
fun StateBadge(state: SelectState, modifier: Modifier = Modifier) {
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
