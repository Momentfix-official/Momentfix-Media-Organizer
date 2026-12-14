package com.momentfix.snapselect.ui

import android.graphics.Bitmap
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.momentfix.snapselect.model.PhotoRecord
import com.momentfix.snapselect.model.SelectState
import com.momentfix.snapselect.preview.PreviewRepository
import kotlin.math.abs

private val SnapAccent = Color(0xFFFDF686)
private val SnapPick = Color(0xFF3DDC84)
private val SnapReject = Color(0xFFFF6B6B)
private val SnapMuted = Color(0xFF9A9A9A)

@Composable
fun ViewerScreen(
    photos: List<PhotoRecord>,
    index: Int,
    previewRepository: PreviewRepository,
    onIndexChange: (Int) -> Unit,
    onClose: () -> Unit,
    onTogglePick: (String) -> Unit,
    onSetReject: (String) -> Unit,
    onCompare: () -> Unit,
    canCompare: Boolean,
) {
    if (photos.isEmpty()) {
        Box(
            modifier = Modifier
                .fillMaxSize()
                .background(Color.Black),
            contentAlignment = Alignment.Center,
        ) {
            Text("No photos", color = Color.White)
        }
    } else {
        val safeIndex = index.coerceIn(0, photos.lastIndex)
        ViewerScreenContent(
            photos = photos,
            photo = photos[safeIndex],
            safeIndex = safeIndex,
            previewRepository = previewRepository,
            onIndexChange = onIndexChange,
            onClose = onClose,
            onTogglePick = onTogglePick,
            onSetReject = onSetReject,
            onCompare = onCompare,
            canCompare = canCompare,
        )
    }
}

@Composable
private fun ViewerScreenContent(
    photos: List<PhotoRecord>,
    photo: PhotoRecord,
    safeIndex: Int,
    previewRepository: PreviewRepository,
    onIndexChange: (Int) -> Unit,
    onClose: () -> Unit,
    onTogglePick: (String) -> Unit,
    onSetReject: (String) -> Unit,
    onCompare: () -> Unit,
    canCompare: Boolean,
) {
    var showChrome by remember { mutableStateOf(true) }
    var bitmap by remember(photo.id) { mutableStateOf<Bitmap?>(null) }
    var scale by remember { mutableFloatStateOf(1f) }
    var rejectToast by remember { mutableStateOf(false) }
    val stripState = rememberLazyListState()

    LaunchedEffect(photo.id) {
        scale = 1f
        bitmap = null
        bitmap = previewRepository.loadPreview(photo, maxEdgePx = 1600)
        listOf(safeIndex - 1, safeIndex + 1).forEach { i ->
            if (i in photos.indices) {
                previewRepository.loadPreview(photos[i], maxEdgePx = 1600)
            }
        }
    }
    LaunchedEffect(safeIndex) {
        stripState.animateScrollToItem(safeIndex.coerceAtLeast(0))
    }

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(Color.Black),
    ) {
        var dragAccum by remember { mutableFloatStateOf(0f) }
        Box(
            modifier = Modifier
                .fillMaxSize()
                .pointerInput(safeIndex, scale) {
                    detectHorizontalDragGestures(
                        onDragEnd = {
                            if (scale <= 1.05f && abs(dragAccum) > 80f) {
                                if (dragAccum < 0 && safeIndex < photos.lastIndex) {
                                    onIndexChange(safeIndex + 1)
                                } else if (dragAccum > 0 && safeIndex > 0) {
                                    onIndexChange(safeIndex - 1)
                                }
                            }
                            dragAccum = 0f
                        },
                        onHorizontalDrag = { _, amount ->
                            if (scale <= 1.05f) dragAccum += amount
                        },
                    )
                },
        ) {
            ZoomableImage(
                bitmap = bitmap,
                sharedScale = null,
                onScaleChange = { scale = it },
                onDoubleTap = { onTogglePick(photo.id) },
                onSingleTap = { showChrome = !showChrome },
            )
            if (bitmap == null) {
                Text(
                    text = "Loading…",
                    color = SnapMuted,
                    modifier = Modifier.align(Alignment.Center),
                )
            }
        }

        if (showChrome) {
            Column(
                modifier = Modifier
                    .align(Alignment.TopCenter)
                    .fillMaxWidth()
                    .background(Color.Black.copy(alpha = 0.55f))
                    .padding(12.dp),
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    TextButton(onClick = onClose) {
                        Text("Close", color = Color.White)
                    }
                    Text(
                        text = "${safeIndex + 1} / ${photos.size}",
                        color = Color.White,
                        fontWeight = FontWeight.SemiBold,
                    )
                    StateBadge(state = photo.state)
                }
                Text(photo.fileName, color = SnapMuted, fontSize = 12.sp)
            }

            Column(
                modifier = Modifier
                    .align(Alignment.BottomCenter)
                    .fillMaxWidth()
                    .background(Color.Black.copy(alpha = 0.65f))
                    .padding(vertical = 8.dp),
            ) {
                LazyRow(
                    state = stripState,
                    contentPadding = PaddingValues(horizontal = 8.dp),
                    horizontalArrangement = Arrangement.spacedBy(4.dp),
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(64.dp),
                ) {
                    itemsIndexed(photos, key = { _, p -> p.id }) { i, p ->
                        FilmstripCell(
                            photo = p,
                            selected = i == safeIndex,
                            previewRepository = previewRepository,
                            onClick = { onIndexChange(i) },
                        )
                    }
                }
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 12.dp, vertical = 8.dp),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    Button(
                        onClick = { onTogglePick(photo.id) },
                        colors = ButtonDefaults.buttonColors(
                            containerColor = SnapPick,
                            contentColor = Color.Black,
                        ),
                        modifier = Modifier.weight(1f),
                    ) { Text(if (photo.state == SelectState.PICK) "Un-PICK" else "PICK") }
                    Button(
                        onClick = {
                            onSetReject(photo.id)
                            rejectToast = true
                        },
                        colors = ButtonDefaults.buttonColors(
                            containerColor = SnapReject,
                            contentColor = Color.Black,
                        ),
                        modifier = Modifier.weight(1f),
                    ) { Text("REJECT") }
                    OutlinedButton(
                        onClick = onCompare,
                        enabled = canCompare,
                        modifier = Modifier.weight(1f),
                    ) { Text("Compare", color = SnapAccent) }
                }
                if (rejectToast) {
                    Text(
                        text = "Marked REJECT",
                        color = SnapReject,
                        fontSize = 12.sp,
                        modifier = Modifier.padding(horizontal = 16.dp),
                    )
                    LaunchedEffect(Unit) {
                        kotlinx.coroutines.delay(1800)
                        rejectToast = false
                    }
                }
            }
        }
    }
}

@Composable
private fun FilmstripCell(
    photo: PhotoRecord,
    selected: Boolean,
    previewRepository: PreviewRepository,
    onClick: () -> Unit,
) {
    var bmp by remember(photo.id) { mutableStateOf<Bitmap?>(null) }
    LaunchedEffect(photo.id) {
        bmp = previewRepository.loadPreview(photo, maxEdgePx = 160)
    }
    Box(
        modifier = Modifier
            .width(56.dp)
            .height(56.dp)
            .background(if (selected) SnapAccent else Color(0xFF2A2A2A))
            .padding(if (selected) 2.dp else 0.dp)
            .clickable(onClick = onClick),
    ) {
        val image = bmp
        if (image != null) {
            Image(
                bitmap = image.asImageBitmap(),
                contentDescription = null,
                contentScale = ContentScale.Crop,
                modifier = Modifier
                    .fillMaxSize()
                    .background(Color.Black),
            )
        }
        StateBadge(
            state = photo.state,
            modifier = Modifier
                .align(Alignment.TopEnd)
                .padding(2.dp),
        )
    }
}
