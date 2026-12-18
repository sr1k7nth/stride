package dev.sr1k7nth.stride.widget

import android.content.Context
import androidx.compose.runtime.Composable
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.glance.GlanceId
import androidx.glance.GlanceModifier
import androidx.glance.LocalSize
import androidx.glance.action.actionParametersOf
import androidx.glance.action.actionStartActivity
import androidx.glance.action.clickable
import androidx.glance.appwidget.GlanceAppWidget
import androidx.glance.appwidget.GlanceAppWidgetReceiver
import androidx.glance.appwidget.SizeMode
import androidx.glance.appwidget.cornerRadius
import androidx.glance.appwidget.provideContent
import androidx.glance.background
import androidx.glance.layout.Alignment
import androidx.glance.layout.Column
import androidx.glance.layout.Row
import androidx.glance.layout.fillMaxSize
import androidx.glance.layout.fillMaxWidth
import androidx.glance.layout.height
import androidx.glance.layout.padding
import androidx.glance.layout.size
import androidx.glance.text.FontWeight
import androidx.glance.text.Text
import androidx.glance.unit.ColorProvider
import dev.sr1k7nth.stride.MainActivity
import dev.sr1k7nth.stride.data.StrideRepository
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.time.LocalDate

private data class HeatmapData(
    val cells: List<List<Pair<LocalDate, Int>>>,
    val currentStreak: Int,
    val bestStreak: Int,
    val total: Int,
)

/** 4x4 widget: the last twelve weeks of completions, Monday-first. */
class HeatmapWidget : GlanceAppWidget() {
    override val sizeMode: SizeMode = SizeMode.Exact

    override suspend fun provideGlance(context: Context, id: GlanceId) {
        val data = withContext(Dispatchers.IO) { loadHeatmap(context) }
        provideContent { HeatmapContent(data) }
    }

    private fun loadHeatmap(context: Context): HeatmapData {
        StrideRepository.init(context)
        val repo = StrideRepository
        val today = LocalDate.now()
        val counts = repo.dailyCounts()
        val (current, best) = repo.streaks(counts, today)
        val monday = today.minusDays((today.dayOfWeek.value - 1).toLong()).minusWeeks(11)
        val weeks = (0 until 12).map { week ->
            (0 until 7).map { day ->
                val date = monday.plusDays((week * 7 + day).toLong())
                date to (counts[date] ?: 0)
            }
        }
        return HeatmapData(weeks, current, best, repo.totalCompleted())
    }
}

@Composable
private fun HeatmapContent(data: HeatmapData) {
    val width = LocalSize.current.width
    val cell: Dp = if (width.value <= 0f) 14.dp else ((width - 28.dp) / 12f).coerceIn(8.dp, 19.dp)
    Column(
        modifier = GlanceModifier
            .fillMaxSize()
            .background(VAGUE_RAISED)
            .padding(12.dp),
    ) {
        Row(
            modifier = GlanceModifier.fillMaxWidth().height(24.dp),
            verticalAlignment = Alignment.Vertical.CenterVertically,
        ) {
            Text("Stride", style = textStyle(VAGUE_ACCENT, 18, FontWeight.Bold))
            Text(
                "  twelve weeks",
                modifier = GlanceModifier.defaultWeight(),
                style = textStyle(VAGUE_DIM, 12),
                maxLines = 1,
            )
            if (data.total > 0) {
                androidx.glance.layout.Box(
                    modifier = GlanceModifier
                        .padding(start = 8.dp)
                        .cornerRadius(9.dp)
                        .background(androidx.compose.ui.graphics.Color(0x2E9ED474))
                        .padding(horizontal = 8.dp, vertical = 3.dp),
                ) {
                    Text("${data.total} done", style = textStyle(VAGUE_HEAT, 12, FontWeight.Medium))
                }
            }
        }
        androidx.glance.layout.Box(
            modifier = GlanceModifier
                .fillMaxWidth()
                .padding(vertical = 5.dp)
                .height(1.dp)
                .background(VAGUE_LINE),
        ) {}
        Column(modifier = GlanceModifier.fillMaxWidth()) {
            for (day in 0 until 7) {
                Row(
                    modifier = GlanceModifier.fillMaxWidth().height(cell + 3.dp),
                    verticalAlignment = Alignment.Vertical.CenterVertically,
                ) {
                    for (week in 0 until 12) {
                        val date = data.cells[week][day].first
                        val count = data.cells[week][day].second
                        androidx.glance.layout.Box(
                            modifier = GlanceModifier
                                .size(cell)
                                .padding(1.dp)
                                .cornerRadius(2.dp)
                                .background(heatColor(count))
                                .clickable(
                                    actionStartActivity<MainActivity>(
                                        actionParametersOf(DAY_KEY to date.toString())
                                    )
                                ),
                        ) {}
                    }
                }
            }
        }
        androidx.glance.layout.Box(
            modifier = GlanceModifier
                .fillMaxWidth()
                .padding(vertical = 5.dp)
                .height(1.dp)
                .background(VAGUE_LINE),
        ) {}
        Row(
            modifier = GlanceModifier.fillMaxWidth().height(20.dp),
            verticalAlignment = Alignment.Vertical.CenterVertically,
        ) {
            Text(
                "current ${data.currentStreak}d · best ${data.bestStreak}d",
                modifier = GlanceModifier.defaultWeight(),
                style = textStyle(VAGUE_DIM, 11),
                maxLines = 1,
            )
            Text(
                "less",
                style = textStyle(VAGUE_DIM, 10),
            )
            for (count in 0..4) {
                androidx.glance.layout.Box(
                    modifier = GlanceModifier
                        .padding(start = 4.dp)
                        .size(10.dp)
                        .cornerRadius(2.dp)
                        .background(heatColor(count)),
                ) {}
            }
            Text("more", modifier = GlanceModifier.padding(start = 5.dp), style = textStyle(VAGUE_DIM, 10))
        }
    }
}

private fun heatColor(count: Int) = when {
    count <= 0 -> VAGUE_LINE
    count == 1 -> androidx.compose.ui.graphics.Color(0xFF40583A)
    count == 2 -> androidx.compose.ui.graphics.Color(0xFF5D824B)
    count <= 4 -> androidx.compose.ui.graphics.Color(0xFF7DA95E)
    else -> VAGUE_HEAT
}

class HeatmapWidgetReceiver : GlanceAppWidgetReceiver() {
    override val glanceAppWidget: GlanceAppWidget = HeatmapWidget()
}
