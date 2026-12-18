package dev.sr1k7nth.stride.widget

import android.content.Context
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.glance.GlanceId
import androidx.glance.GlanceModifier
import androidx.glance.LocalSize
import androidx.glance.action.ActionParameters
import androidx.glance.action.actionParametersOf
import androidx.glance.action.actionStartActivity
import androidx.glance.action.clickable
import androidx.glance.appwidget.GlanceAppWidget
import androidx.glance.appwidget.GlanceAppWidgetReceiver
import androidx.glance.appwidget.SizeMode
import androidx.glance.appwidget.action.ActionCallback
import androidx.glance.appwidget.action.actionRunCallback
import androidx.glance.appwidget.cornerRadius
import androidx.glance.appwidget.lazy.LazyColumn
import androidx.glance.appwidget.lazy.items
import androidx.glance.appwidget.provideContent
import androidx.glance.background
import androidx.glance.layout.Alignment
import androidx.glance.layout.Box
import androidx.glance.layout.Column
import androidx.glance.layout.Row
import androidx.glance.layout.fillMaxSize
import androidx.glance.layout.fillMaxWidth
import androidx.glance.layout.height
import androidx.glance.layout.padding
import androidx.glance.layout.size
import androidx.glance.layout.width
import androidx.glance.text.FontWeight
import androidx.glance.text.Text
import androidx.glance.text.TextStyle
import androidx.glance.unit.ColorProvider
import dev.sr1k7nth.stride.MainActivity
import dev.sr1k7nth.stride.data.OpenTask
import dev.sr1k7nth.stride.data.StrideRepository
import dev.sr1k7nth.stride.data.localDay
import dev.sr1k7nth.stride.data.nowMs
import dev.sr1k7nth.stride.data.relativeDay
import dev.sr1k7nth.stride.reminders.ReminderScheduler
import dev.sr1k7nth.stride.sync.SyncWorker
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.time.LocalDate
import java.time.format.DateTimeFormatter
import java.util.Locale

internal val VAGUE_BG = Color(0xFF141415)
internal val VAGUE_RAISED = Color(0xFF1C1C24)
internal val VAGUE_LINE = Color(0xFF252530)
internal val VAGUE_TEXT = Color(0xFFCDCDCD)
internal val VAGUE_DIM = Color(0xFF878787)
internal val VAGUE_ACCENT = Color(0xFFB4D4CF)
internal val VAGUE_HEAT = Color(0xFF9ED474)
internal val VAGUE_LATE = Color(0xFFD8647E)

internal val TASK_UUID = ActionParameters.Key<String>("task_uuid")
internal val EDIT_UUID = ActionParameters.Key<String>("edit_uuid")
internal val QUICK_ADD = ActionParameters.Key<Boolean>("quick_add")
internal val DAY_KEY = ActionParameters.Key<String>("day")

internal fun textStyle(
    color: Color = VAGUE_TEXT,
    size: Int = 12,
    weight: FontWeight? = null,
): TextStyle = TextStyle(
    color = ColorProvider(color),
    fontSize = size.sp,
    fontWeight = weight,
)

private data class TodayData(
    val dateLabel: String,
    val tasks: List<OpenTask>,
    val dueCount: Int,
    val doneToday: Int,
    val currentStreak: Int,
    val bestStreak: Int,
)

/** 4x3 Today widget (resizable 4x2–4x4). Header and footer stay fixed; the task list scrolls. */
class TodayWidget : GlanceAppWidget() {
    override val sizeMode: SizeMode = SizeMode.Exact

    override suspend fun provideGlance(context: Context, id: GlanceId) {
        val data = withContext(Dispatchers.IO) { loadToday(context) }
        provideContent { TodayContent(data) }
    }

    private fun loadToday(context: Context): TodayData {
        StrideRepository.init(context)
        val repo = StrideRepository
        val today = LocalDate.now()
        val counts = repo.dailyCounts()
        val (current, best) = repo.streaks(counts, today)
        val open = repo.openTasks(today)
        return TodayData(
            dateLabel = today.format(DateTimeFormatter.ofPattern("EEE d MMM", Locale.getDefault())),
            tasks = open.take(30),
            dueCount = open.count { it.isDue(today) },
            doneToday = counts[today] ?: 0,
            currentStreak = current,
            bestStreak = best,
        )
    }
}

@Composable
private fun TodayContent(data: TodayData) {
    val height = LocalSize.current.height
    val listHeight: Dp = if (height.value <= 0f) {
        110.dp
    } else {
        (height - 96.dp).coerceAtLeast(34.dp)
    }
    Column(
        modifier = GlanceModifier
            .fillMaxSize()
            .background(VAGUE_RAISED)
            .padding(horizontal = 14.dp, vertical = 12.dp),
    ) {
        Row(
            modifier = GlanceModifier.fillMaxWidth().height(30.dp),
            verticalAlignment = Alignment.Vertical.CenterVertically,
        ) {
            Text("Stride", style = textStyle(VAGUE_ACCENT, 18, FontWeight.Bold))
            Text(
                "  ${data.dateLabel}",
                modifier = GlanceModifier.defaultWeight(),
                style = textStyle(VAGUE_DIM, 12),
                maxLines = 1,
            )
            if (data.currentStreak > 0) {
                Box(
                    modifier = GlanceModifier
                        .padding(start = 8.dp)
                        .cornerRadius(9.dp)
                        .background(Color(0x2E9ED474))
                        .padding(horizontal = 8.dp, vertical = 3.dp),
                ) {
                    Text("${data.currentStreak}d", style = textStyle(VAGUE_HEAT, 12, FontWeight.Medium))
                }
            }
        }
        HairlineDivider()
        if (data.tasks.isEmpty()) {
            Box(
                modifier = GlanceModifier.fillMaxWidth().height(listHeight),
                contentAlignment = Alignment.Center,
            ) {
                Text("Nothing due — enjoy the quiet.", style = textStyle(VAGUE_DIM, 14))
            }
        } else {
            // Center the list block vertically when the widget is taller than the
            // content; scroll only when the list overflows the available space.
            val natural = (data.tasks.size * 34).dp
            Box(
                modifier = GlanceModifier.fillMaxWidth().height(listHeight),
                contentAlignment = Alignment.Center,
            ) {
                LazyColumn(
                    modifier = GlanceModifier
                        .fillMaxWidth()
                        .height(natural.coerceIn(34.dp, listHeight)),
                ) {
                    items(data.tasks, itemId = { it.task.uuid.hashCode().toLong() }) { open ->
                        TodayRow(open)
                    }
                }
            }
        }
        HairlineDivider()
        Row(
            modifier = GlanceModifier.fillMaxWidth().height(30.dp),
            verticalAlignment = Alignment.Vertical.CenterVertically,
        ) {
            Text(
                "${data.dueCount} due · ${data.doneToday} done",
                modifier = GlanceModifier.defaultWeight(),
                style = textStyle(VAGUE_DIM, 12),
                maxLines = 1,
            )
            Text(
                "+ Add",
                modifier = GlanceModifier
                    .padding(horizontal = 8.dp)
                    .clickable(actionStartActivity<MainActivity>(actionParametersOf(QUICK_ADD to true))),
                style = textStyle(VAGUE_ACCENT, 13, FontWeight.Medium),
            )
            Text(
                "Open",
                modifier = GlanceModifier
                    .padding(start = 4.dp, end = 2.dp)
                    .clickable(actionStartActivity<MainActivity>()),
                style = textStyle(VAGUE_DIM, 12),
            )
        }
    }
}

@Composable
private fun HairlineDivider() {
    Box(
        modifier = GlanceModifier
            .fillMaxWidth()
            .padding(vertical = 6.dp)
            .height(1.dp)
            .background(VAGUE_LINE),
    ) {}
}

@Composable
private fun TodayRow(open: OpenTask) {
    val today = LocalDate.now()
    val late = open.isOverdue(today)
    Row(
        modifier = GlanceModifier.fillMaxWidth().height(34.dp).padding(horizontal = 2.dp),
        verticalAlignment = Alignment.Vertical.CenterVertically,
    ) {
        Box(
            modifier = GlanceModifier
                .size(20.dp)
                .cornerRadius(11.dp)
                .background(if (open.completedToday) VAGUE_HEAT else VAGUE_LINE)
                .clickable(
                    actionRunCallback<ToggleTaskAction>(
                        actionParametersOf(TASK_UUID to open.task.uuid),
                    )
                ),
            contentAlignment = Alignment.Center,
        ) {
            if (open.completedToday) {
                Text("✓", style = textStyle(VAGUE_BG, 13, FontWeight.Bold))
            }
        }
        Text(
            open.task.title,
            modifier = GlanceModifier
                .defaultWeight()
                .padding(start = 9.dp)
                .clickable(
                    actionStartActivity<MainActivity>(
                        actionParametersOf(EDIT_UUID to open.task.uuid),
                    )
                ),
            style = textStyle(if (late) VAGUE_LATE else VAGUE_TEXT, 14),
            maxLines = 1,
        )
        Text(
            relativeDay(open.dueDay, today),
            modifier = GlanceModifier.padding(start = 5.dp),
            style = textStyle(if (late) VAGUE_LATE else VAGUE_DIM, 11),
            maxLines = 1,
        )
        Text(
            "×",
            modifier = GlanceModifier
                .padding(start = 7.dp, end = 2.dp)
                .clickable(
                    actionRunCallback<DeleteTaskAction>(
                        actionParametersOf(TASK_UUID to open.task.uuid),
                    )
                ),
            style = textStyle(VAGUE_DIM, 14),
        )
    }
}

class TodayWidgetReceiver : GlanceAppWidgetReceiver() {
    override val glanceAppWidget: GlanceAppWidget = TodayWidget()
}

/** Tick a task from the widget, then refresh both widgets and reschedule reminders. */
class ToggleTaskAction : ActionCallback {
    override suspend fun onAction(context: Context, glanceId: GlanceId, parameters: ActionParameters) {
        val uuid = parameters[TASK_UUID] ?: return
        withContext(Dispatchers.IO) {
            StrideRepository.init(context)
            StrideRepository.toggleToday(uuid)
            ReminderScheduler.scheduleNext(context)
            SyncWorker.syncNow(context)
        }
        WidgetUpdater.updateAll(context)
    }
}

/** Delete a task from the widget (tombstone, so it propagates to other devices). */
class DeleteTaskAction : ActionCallback {
    override suspend fun onAction(context: Context, glanceId: GlanceId, parameters: ActionParameters) {
        val uuid = parameters[TASK_UUID] ?: return
        withContext(Dispatchers.IO) {
            StrideRepository.init(context)
            StrideRepository.deleteTask(uuid)
            ReminderScheduler.scheduleNext(context)
            SyncWorker.syncNow(context)
        }
        WidgetUpdater.updateAll(context)
    }
}
