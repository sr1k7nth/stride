package dev.sr1k7nth.stride.data

import java.time.Instant
import java.time.LocalDate
import java.time.LocalTime
import java.time.ZoneId

const val DAY_MS = 86_400_000L

val TIME_RE = Regex("^(?:[01]\\d|2[0-3]):[0-5]\\d$")
val DATE_RE = Regex("^\\d{4}-\\d{2}-\\d{2}$")

fun nowMs(): Long = System.currentTimeMillis()

fun localDay(ms: Long, zone: ZoneId = ZoneId.systemDefault()): LocalDate =
    Instant.ofEpochMilli(ms).atZone(zone).toLocalDate()

/** Local wall-clock moment for a day + HH:MM. DST gaps shift forward, overlaps take the earlier offset. */
fun occurrenceMs(day: LocalDate, hhmm: String, zone: ZoneId = ZoneId.systemDefault()): Long {
    val (h, m) = parseTime(hhmm)
    return day.atTime(LocalTime.of(h, m)).atZone(zone).toInstant().toEpochMilli()
}

fun parseTime(hhmm: String): Pair<Int, Int> {
    require(TIME_RE.matches(hhmm)) { "Time must be HH:MM (24-hour)" }
    val parts = hhmm.split(":")
    return parts[0].toInt() to parts[1].toInt()
}

fun validTimeOrNull(value: String?): String? =
    value?.trim()?.takeIf { TIME_RE.matches(it) }

fun validDateOrNull(value: String?): String? {
    val text = value?.trim() ?: return null
    if (!DATE_RE.matches(text)) return null
    return try {
        LocalDate.parse(text).toString()
    } catch (_: Exception) {
        null
    }
}

/**
 * Validate and canonicalise a reminder. Returns (time, date); a null time clears both.
 * Recurring tasks never carry a reminder date.
 */
fun normalizeReminder(
    reminderTime: String?,
    reminderDate: String? = null,
    recurring: Boolean = false,
): Pair<String?, String?> {
    if (reminderTime.isNullOrBlank()) return null to null
    val time = reminderTime.trim()
    if (!TIME_RE.matches(time)) throw IllegalArgumentException("Reminder time must be HH:MM (24-hour)")
    if (recurring) return time to null
    if (reminderDate.isNullOrBlank()) return time to null
    val dateText = reminderDate.trim()
    if (!DATE_RE.matches(dateText)) throw IllegalArgumentException("Reminder date must be YYYY-MM-DD")
    val date = try {
        LocalDate.parse(dateText)
    } catch (_: Exception) {
        throw IllegalArgumentException("Reminder date is not a real date")
    }
    return time to date.toString()
}

fun relativeDay(day: LocalDate, today: LocalDate): String {
    val delta = java.time.temporal.ChronoUnit.DAYS.between(today, day)
    return when {
        delta == 0L -> "today"
        delta == 1L -> "tomorrow"
        delta == -1L -> "yesterday"
        delta > 1L -> "in $delta days"
        else -> "${-delta} days late"
    }
}
