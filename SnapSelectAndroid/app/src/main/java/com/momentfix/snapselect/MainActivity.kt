package com.momentfix.snapselect

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import com.momentfix.snapselect.ui.AppViewModel
import com.momentfix.snapselect.ui.SnapSelectApp

/**
 * SnapSelect Android spike shell — SAF browse, CR3 preview, export copy.
 * Open in Android Studio (Windows). Target validation: Galaxy Z Flip6 + USB-OTG SD.
 */
class MainActivity : ComponentActivity() {
    private val viewModel: AppViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            SnapSelectApp(viewModel = viewModel)
        }
    }
}
