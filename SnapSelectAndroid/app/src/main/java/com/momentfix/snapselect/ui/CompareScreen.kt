package com.momentfix.snapselect.ui

import android.graphics.Bitmap
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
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
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.momentfix.snapselect.model.PhotoRecord
import com.momentfix.snapselect.model.SelectState
import com.momentfix.snapselect.preview.PreviewRepository

private val SnapAccent = Color(0xFFFDF686)
private val SnapPick = Color(0xFF3DDC84)
private val SnapMuted = Color(0xFF9A9A9A)

@Composable
fun CompareScreen(
    left: PhotoRecord?,
    right: PhotoRecord?,
    sharedZoom: Float,
    previewRepository: PreviewRepository,
    onZoomChange: (Float) -> Unit,
    onClose: () -> Unit,
    onTogglePick: (String) -> Unit,
    onShiftNeighbor: (Int) -> Unit,
) {
    val landscape = LocalConfiguration.current.screenWidthDp >=
        LocalConfiguration.current.screenHeightDp

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(Color.Black),
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            TextButton(onClick = onClose) { Text("Close", color = Color.White) }
            Column(
                modifier = Modifier.weight(1f),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                Text("Compare", color = Color.White, fontWeight = FontWeight.Bold)
                Text("Synced zoom · PICK either side", color = SnapMuted, fontSize = 11.sp)
            }
            OutlinedButton(onClick = { onZoomChange(1f) }) {
                Text("Reset", color = SnapAccent, fontSize = 12.sp)
            }
        }

        if (landscape) {
            Row(
                modifier = Modifier
                    .weight(1f)
                    .fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(2.dp),
            ) {
                ComparePanel(
                    label = "A",
                    photo = left,
                    sharedZoom = sharedZoom,
                    previewRepository = previewRepository,
                    onZoomChange = onZoomChange,
                    onTogglePick = onTogglePick,
                    modifier = Modifier
                        .weight(1f)
                        .fillMaxHeight(),
                )
                ComparePanel(
                    label = "B",
                    photo = right,
                    sharedZoom = sharedZoom,
                    previewRepository = previewRepository,
                    onZoomChange = onZoomChange,
                    onTogglePick = onTogglePick,
                    modifier = Modifier
                        .weight(1f)
                        .fillMaxHeight(),
                )
            }
        } else {
            Column(
                modifier = Modifier
                    .weight(1f)
                    .fillMaxWidth(),
                verticalArrangement = Arrangement.spacedBy(2.dp),
            ) {
                ComparePanel(
                    label = "A",
                    photo = left,
                    sharedZoom = sharedZoom,
                    previewRepository = previewRepository,
                    onZoomChange = onZoomChange,
                    onTogglePick = onTogglePick,
                    modifier = Modifier
                        .weight(1f)
                        .fillMaxWidth(),
                )
                ComparePanel(
                    label = "B",
                    photo = right,
                    sharedZoom = sharedZoom,
                    previewRepository = previewRepository,
                    onZoomChange = onZoomChange,
                    onTogglePick = onTogglePick,
                    modifier = Modifier
                        .weight(1f)
                        .fillMaxWidth(),
                )
            }
        }

        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(12.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            OutlinedButton(
                onClick = { onShiftNeighbor(-1) },
                modifier = Modifier.weight(1f),
            ) { Text("⟨ Neighbor", color = Color.White) }
            OutlinedButton(
                onClick = { onShiftNeighbor(1) },
                modifier = Modifier.weight(1f),
            ) { Text("Neighbor ⟩", color = Color.White) }
        }
    }
}

@Composable
private fun ComparePanel(
    label: String,
    photo: PhotoRecord?,
    sharedZoom: Float,
    previewRepository: PreviewRepository,
    onZoomChange: (Float) -> Unit,
    onTogglePick: (String) -> Unit,
    modifier: Modifier = Modifier,
) {
    var bitmap by remember(photo?.id) { mutableStateOf<Bitmap?>(null) }
    LaunchedEffect(photo?.id) {
        bitmap = null
        if (photo != null) {
            bitmap = previewRepository.loadPreview(photo, maxEdgePx = 1600)
        }
    }

    Column(modifier = modifier.background(Color(0xFF111111))) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 8.dp, vertical = 4.dp),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text("$label · ${photo?.fileName ?: "—"}", color = SnapMuted, fontSize = 11.sp)
            if (photo != null) {
                StateBadge(state = photo.state)
            }
        }
        Box(
            modifier = Modifier
                .weight(1f)
                .fillMaxWidth(),
        ) {
            ZoomableImage(
                bitmap = bitmap,
                sharedScale = sharedZoom,
                onScaleChange = onZoomChange,
            )
            if (bitmap == null) {
                Text(
                    "…",
                    color = SnapMuted,
                    modifier = Modifier.align(Alignment.Center),
                )
            }
        }
        if (photo != null) {
            Button(
                onClick = { onTogglePick(photo.id) },
                colors = ButtonDefaults.buttonColors(
                    containerColor = SnapPick,
                    contentColor = Color.Black,
                ),
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(8.dp),
            ) {
                Text(if (photo.state == SelectState.PICK) "Un-PICK $label" else "PICK $label")
            }
        }
    }
}
