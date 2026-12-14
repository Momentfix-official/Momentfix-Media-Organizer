package com.momentfix.snapselect.ui

import android.graphics.Bitmap
import androidx.compose.foundation.Image
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.detectTransformGestures
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale

/**
 * Pinch zoom + pan. When [sharedScale] is provided (Compare), external scale drives both panels.
 */
@Composable
fun ZoomableImage(
    bitmap: Bitmap?,
    modifier: Modifier = Modifier,
    sharedScale: Float? = null,
    minScale: Float = 1f,
    maxScale: Float = 6f,
    onScaleChange: ((Float) -> Unit)? = null,
    onDoubleTap: (() -> Unit)? = null,
    onSingleTap: (() -> Unit)? = null,
) {
    var localScale by remember { mutableFloatStateOf(1f) }
    var offset by remember { mutableStateOf(Offset.Zero) }
    val scale = sharedScale ?: localScale

    Box(
        modifier = modifier
            .fillMaxSize()
            .pointerInput(Unit) {
                detectTransformGestures { _, pan, zoom, _ ->
                    val next = (scale * zoom).coerceIn(minScale, maxScale)
                    if (sharedScale == null) {
                        localScale = next
                    }
                    onScaleChange?.invoke(next)
                    if (next > 1.05f) {
                        offset += pan
                    } else {
                        offset = Offset.Zero
                    }
                }
            }
            .pointerInput(Unit) {
                detectTapGestures(
                    onDoubleTap = {
                        val target = if (scale > 1.2f) minScale else 2.5f
                        if (sharedScale == null) localScale = target
                        onScaleChange?.invoke(target)
                        if (target <= 1.05f) offset = Offset.Zero
                        onDoubleTap?.invoke()
                    },
                    onTap = { onSingleTap?.invoke() },
                )
            },
        contentAlignment = Alignment.Center,
    ) {
        if (bitmap != null) {
            Image(
                bitmap = bitmap.asImageBitmap(),
                contentDescription = null,
                contentScale = ContentScale.Fit,
                modifier = Modifier
                    .fillMaxSize()
                    .graphicsLayer {
                        scaleX = scale
                        scaleY = scale
                        translationX = offset.x
                        translationY = offset.y
                    },
            )
        }
    }
}
