package com.gfgroyal.mediadownloader.ui

import android.Manifest
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Box
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Folder
import androidx.compose.material3.DropdownMenu
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.gfgroyal.kit.SettingsRow
import com.gfgroyal.mediadownloader.download.MediaSaver

/** Ask Android for the storage permission when a download needs it (Android 8 and 9 only). */
@Composable
fun StoragePermission(model: MainViewModel) {
    val needed by model.storageNeeded.collectAsStateWithLifecycle()
    val request = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission(), model::storageAnswered)
    LaunchedEffect(needed) { if (needed) request.launch(Manifest.permission.WRITE_EXTERNAL_STORAGE) }
}

/** Settings' Save folder row: where downloads go now; tapping it picks another folder, or goes back to Download. */
@Composable
fun SaveFolderRow(model: MainViewModel, label: String, picked: Boolean) {
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree(), model::folderPicked)
    var menu by remember { mutableStateOf(false) }
    val pick = { picker.launch(MediaSaver.pickerStart()) }
    Box {
        SettingsRow("Save to", icon = Icons.Outlined.Folder, subtitle = label, onClick = { if (picked) menu = true else pick() })
        DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
            MenuItem("Choose a folder", { menu = false }, onClick = pick)
            MenuItem("Use Download", { menu = false }, onClick = model::useDownloadFolder)
        }
    }
}
