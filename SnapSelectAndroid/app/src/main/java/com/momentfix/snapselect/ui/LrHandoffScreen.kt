package com.momentfix.snapselect.ui

import android.content.Intent
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.momentfix.snapselect.export.LrHandoff

private val SnapAccent = Color(0xFFFDF686)
private val SnapPick = Color(0xFF3DDC84)
private val SnapMuted = Color(0xFF9A9A9A)

@Composable
fun LrHandoffScreen(
    copiedCount: Int,
    exportFolderName: String?,
    shareIntent: Intent?,
    openLrIntent: Intent,
    onDone: () -> Unit,
) {
    val context = LocalContext.current
    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(Color(0xFF0E0E0E))
            .padding(20.dp)
            .verticalScroll(rememberScrollState()),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Text(
            text = "Export complete",
            color = SnapAccent,
            fontSize = 26.sp,
            fontWeight = FontWeight.Bold,
            fontFamily = FontFamily.Serif,
        )
        Text(
            text = "Copied $copiedCount PICK original(s)" +
                (exportFolderName?.let { " → $it" } ?: ""),
            color = Color.White,
            fontSize = 15.sp,
        )
        Text(
            text = "Bring them into Lightroom Mobile",
            color = Color.White,
            fontWeight = FontWeight.SemiBold,
            fontSize = 16.sp,
            modifier = Modifier.padding(top = 8.dp),
        )
        LrHandoff.checklist.forEachIndexed { index, line ->
            Text(
                text = "${index + 1}. $line",
                color = if (line.contains("Flip6")) SnapAccent else SnapMuted,
                fontSize = 13.sp,
            )
        }
        Button(
            onClick = {
                runCatching { context.startActivity(openLrIntent) }
            },
            colors = ButtonDefaults.buttonColors(
                containerColor = SnapAccent,
                contentColor = Color.Black,
            ),
            modifier = Modifier.fillMaxWidth(),
        ) { Text("Open Lightroom Mobile") }

        Button(
            onClick = {
                shareIntent?.let {
                    context.startActivity(Intent.createChooser(it, "Share PICKs → Add to Lr"))
                }
            },
            enabled = shareIntent != null,
            colors = ButtonDefaults.buttonColors(
                containerColor = SnapPick,
                contentColor = Color.Black,
            ),
            modifier = Modifier.fillMaxWidth(),
        ) { Text("Share → Add to Lr (RAW workaround)") }

        OutlinedButton(
            onClick = onDone,
            modifier = Modifier.fillMaxWidth(),
        ) { Text("Back to grid", color = Color.White) }

        TextButton(onClick = onDone) {
            Text("Dismiss", color = SnapMuted)
        }
    }
}
