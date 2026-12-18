package dev.sr1k7nth.stride

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.runtime.mutableStateOf
import dev.sr1k7nth.stride.data.StrideRepository
import dev.sr1k7nth.stride.ui.StrideRoot
import dev.sr1k7nth.stride.ui.StrideTheme

class MainActivity : ComponentActivity() {
    private val quickAddState = mutableStateOf(false)
    private val editUuidState = mutableStateOf<String?>(null)
    private val dayState = mutableStateOf<String?>(null)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        StrideRepository.init(this)
        readIntent(intent)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
            checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) {
            requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 7)
        }
        setContent {
            StrideTheme {
                StrideRoot(
                    initialQuickAdd = quickAddState.value,
                    initialEditUuid = editUuidState.value,
                    initialDay = dayState.value,
                    onIntentConsumed = {
                        quickAddState.value = false
                        editUuidState.value = null
                        dayState.value = null
                    },
                )
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        readIntent(intent)
    }

    private fun readIntent(intent: Intent?) {
        quickAddState.value = intent?.getBooleanExtra("quick_add", false) == true
        editUuidState.value = intent?.getStringExtra("edit_uuid")
        dayState.value = intent?.getStringExtra("day")
    }
}
