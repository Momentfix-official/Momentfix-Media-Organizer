package com.momentfix.snapselect.export

import android.content.Context
import android.content.Intent
import android.net.Uri
import com.momentfix.snapselect.model.PhotoRecord
import com.momentfix.snapselect.model.SelectState

/**
 * Best-effort Lightroom Mobile handoff helpers.
 * Primary path still TBD on Flip6 (`spike-lr-handoff`) — Share→Add to Lr is the Adobe-recommended RAW bypass.
 */
object LrHandoff {
    const val PENDING_DEVICE_NOTE =
        "Flip6 confirmation pending: which path accepts CR3 (Files / Gallery / Share→Add to Lr)."

    fun sharePicksIntent(photos: List<PhotoRecord>): Intent? {
        val uris = photos
            .filter { it.state == SelectState.PICK }
            .map { Uri.parse(it.documentUri) }
        if (uris.isEmpty()) return null
        return Intent(Intent.ACTION_SEND_MULTIPLE).apply {
            type = "*/*"
            putParcelableArrayListExtra(Intent.EXTRA_STREAM, ArrayList(uris))
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
    }

    fun openLightroomOrStore(context: Context): Intent {
        val launch = context.packageManager.getLaunchIntentForPackage("com.adobe.lrmobile")
        if (launch != null) return launch
        return Intent(
            Intent.ACTION_VIEW,
            Uri.parse("market://details?id=com.adobe.lrmobile"),
        ).apply {
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        }
    }

    val checklist: List<String> = listOf(
        "PICK originals were copied to your Export folder (filenames unchanged).",
        "Preferred: Lightroom → Add Photos → browse that folder (Files / device).",
        "If CR3 looks grey/hidden: Share from SnapSelect → Add to Lr (Adobe RAW workaround).",
        "Gallery path: open the Export folder in Gallery if MediaStore indexed it, then Add from Gallery.",
        PENDING_DEVICE_NOTE,
    )
}
