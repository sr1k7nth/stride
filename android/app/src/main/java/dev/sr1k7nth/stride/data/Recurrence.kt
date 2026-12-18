package dev.sr1k7nth.stride.data

import java.time.LocalDate
import java.time.YearMonth

/**
 * Recurrence encoding shared with the server and desktop app:
 * daily, weekdays, weekly, biweekly, monthly, every:N (N >= 2), or null = once.
 */
data class Recurrence(val kind: String, val interval: Int = 1) {
    /** Next occurrence strictly after [d]. */
    fun advance(d: LocalDate): LocalDate = when (kind) {
        DAILY -> d.plusDays(1)
        WEEKDAYS -> {
            var n = d.plusDays(1)
            while (n.dayOfWeek.value >= 6) n = n.plusDays(1)
            n
        }
        WEEKLY -> d.plusDays(7)
        BIWEEKLY -> d.plusDays(14)
        MONTHLY -> addMonth(d)
        INTERVAL -> d.plusDays(maxOf(2, interval).toLong())
        else -> throw IllegalArgumentException("unknown recurrence kind: $kind")
    }

    fun label(): String = when (kind) {
        DAILY -> "daily"
        WEEKDAYS -> "weekdays"
        WEEKLY -> "weekly"
        BIWEEKLY -> "biweekly"
        MONTHLY -> "monthly"
        INTERVAL -> if (interval == 1) "every day" else "every $interval days"
        else -> "once"
    }

    fun encode(): String = if (kind == INTERVAL) "$INTERVAL:$interval" else kind

    companion object {
        const val MONTHLY = "monthly"
        const val WEEKLY = "weekly"
        const val BIWEEKLY = "biweekly"
        const val DAILY = "daily"
        const val WEEKDAYS = "weekdays"
        const val INTERVAL = "every"

        fun parse(value: String?): Recurrence? {
            if (value.isNullOrBlank()) return null
            if (value.startsWith("$INTERVAL:")) {
                val n = value.substringAfter(':').toIntOrNull()
                    ?: throw IllegalArgumentException("bad interval recurrence")
                return Recurrence(INTERVAL, maxOf(2, n))
            }
            if (value !in setOf(DAILY, WEEKDAYS, WEEKLY, BIWEEKLY, MONTHLY)) {
                throw IllegalArgumentException("unknown recurrence: $value")
            }
            return Recurrence(value)
        }

        fun parseOrNull(value: String?): Recurrence? =
            try { parse(value) } catch (_: IllegalArgumentException) { null }

        fun addMonth(d: LocalDate): LocalDate {
            val yearMonth = YearMonth.from(d).plusMonths(1)
            return yearMonth.atDay(minOf(d.dayOfMonth, yearMonth.lengthOfMonth()))
        }
    }
}

/** Recurrence presets for the task sheet. `null` means a one-off task. */
val RECURRENCE_PRESETS: List<Pair<String, Recurrence?>> = listOf(
    "Once" to null,
    "Daily" to Recurrence(Recurrence.DAILY),
    "Weekdays" to Recurrence(Recurrence.WEEKDAYS),
    "Weekly" to Recurrence(Recurrence.WEEKLY),
    "Every 2 weeks" to Recurrence(Recurrence.BIWEEKLY),
    "Monthly" to Recurrence(Recurrence.MONTHLY),
)
