package dev.sr1k7nth.stride.widget

import android.content.Context
import androidx.glance.appwidget.updateAll
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch

/** Fire-and-forget refresh of every widget instance after a data change. */
object WidgetUpdater {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)

    fun updateAll(context: Context) {
        val ctx = context.applicationContext
        scope.launch {
            runCatching { TodayWidget().updateAll(ctx) }
            runCatching { HeatmapWidget().updateAll(ctx) }
        }
    }
}
