package dev.sr1k7nth.stride.reminders

import dev.sr1k7nth.stride.data.Completion
import dev.sr1k7nth.stride.data.DAY_MS
import dev.sr1k7nth.stride.data.Recurrence
import dev.sr1k7nth.stride.data.Reminder
import dev.sr1k7nth.stride.data.Task
import dev.sr1k7nth.stride.data.TIME_RE
import dev.sr1k7nth.stride.data.localDay
import dev.sr1k7nth.stride.data.occurrenceMs
import java.time.LocalDate
import java.time.ZoneId

private class CompletionIndex(completions: List<Completion>) {
    val liveDays = HashSet<Pair<String, String>>()
    val lastDay = HashMap<String, String>()

    init {
        for (c in completions) {
            if (c.deletedAt != null) continue
            liveDays.add(c.taskUuid to c.day)
            val prev = lastDay[c.taskUuid]
            if (prev == null || prev < c.day) lastDay[c.taskUuid] = c.day
        }
    }
}

private fun parseDayOrNull(text: String?): LocalDate? {
    if (text == null) return null
    return try {
        LocalDate.parse(text)
    } catch (_: Exception) {
        null
    }
}

/**
 * Reminders that should fire at [atMs] (docs/sync.md), in [zone]:
 * - one-off: fires once at reminder_date + reminder_time unless done/deleted/completed;
 *   catch-up window is [windowMs] (24 h);
 * - recurring: due from the next occurrence after the last live completion (or the
 *   creation day); rings at reminder_time on each due day until completed that day;
 *   catch-up happens on the same local day only;
 * - tasks created after the scheduled moment never fire for that occurrence;
 * - (task, occurrence) fires at most once ([alreadySent]).
 */
fun dueReminders(
    tasks: List<Task>,
    completions: List<Completion>,
    zone: ZoneId,
    atMs: Long,
    alreadySent: Set<Pair<String, String>> = emptySet(),
    windowMs: Long = DAY_MS,
): List<Reminder> {
    val idx = CompletionIndex(completions)
    val today = localDay(atMs, zone)
    val out = ArrayList<Reminder>()
    for (t in tasks) {
        if (t.deletedAt != null) continue
        val hhmm = t.reminderTime ?: continue
        if (!TIME_RE.matches(hhmm)) continue
        val rec = if (t.isRecurring) (t.rec ?: continue) else null
        val occurrence: LocalDate
        if (rec == null) {
            occurrence = parseDayOrNull(t.reminderDate) ?: continue
            if (t.doneAt != null) continue
            if ((t.uuid to occurrence.toString()) in idx.liveDays) continue
        } else {
            val anchor = idx.lastDay[t.uuid]
            val created = localDay(t.createdAt, zone)
            val due = if (anchor != null) rec.advance(LocalDate.parse(anchor)) else created
            if (due.isAfter(today)) continue
            occurrence = today
            if ((t.uuid to occurrence.toString()) in idx.liveDays) continue
        }
        val key = t.uuid to occurrence.toString()
        if (key in alreadySent) continue
        val scheduled = occurrenceMs(occurrence, hhmm, zone)
        if (atMs < scheduled || atMs >= scheduled + windowMs) continue
        if (t.createdAt > scheduled) continue
        out.add(Reminder(t.uuid, occurrence.toString(), t.title, hhmm))
    }
    out.sortWith(compareBy({ it.occurrence }, { it.reminderTime }, { it.taskUuid }))
    return out
}

/**
 * Earliest moment the alarm should run, or null when nothing is scheduled:
 * [nowMs] if a reminder is already due, otherwise the next future scheduled
 * reminder. Used by the Android AlarmManager scheduler.
 */
fun nextTriggerAt(
    tasks: List<Task>,
    completions: List<Completion>,
    zone: ZoneId,
    nowMs: Long,
    alreadySent: Set<Pair<String, String>> = emptySet(),
    windowMs: Long = DAY_MS,
): Long? {
    val idx = CompletionIndex(completions)
    val today = localDay(nowMs, zone)
    var best: Long? = null

    fun consider(ms: Long) {
        val current = best
        if (current == null || ms < current) best = ms
    }

    for (t in tasks) {
        if (t.deletedAt != null) continue
        val hhmm = t.reminderTime ?: continue
        if (!TIME_RE.matches(hhmm)) continue
        val rec: Recurrence? = if (t.isRecurring) (t.rec ?: continue) else null
        if (rec == null) {
            val occurrence = parseDayOrNull(t.reminderDate) ?: continue
            if (t.doneAt != null) continue
            val key = t.uuid to occurrence.toString()
            if (key in idx.liveDays || key in alreadySent) continue
            val scheduled = occurrenceMs(occurrence, hhmm, zone)
            if (t.createdAt > scheduled) continue
            if (scheduled + windowMs <= nowMs) continue
            consider(if (scheduled <= nowMs) nowMs else scheduled)
        } else {
            val anchor = idx.lastDay[t.uuid]
            val created = localDay(t.createdAt, zone)
            val due = if (anchor != null) rec.advance(LocalDate.parse(anchor)) else created
            var day = if (due.isAfter(today)) due else today
            var guard = 0
            while (guard < 400) {
                guard++
                val key = t.uuid to day.toString()
                val skip = key in idx.liveDays || key in alreadySent
                val scheduled = occurrenceMs(day, hhmm, zone)
                if (!skip && t.createdAt <= scheduled) {
                    if (day == today) {
                        if (scheduled + windowMs > nowMs) {
                            consider(if (scheduled <= nowMs) nowMs else scheduled)
                        }
                    } else {
                        consider(scheduled)
                    }
                    break
                }
                day = day.plusDays(1)
            }
        }
    }
    return best
}

/** Next local midnight after [nowMs]: the widgets need a refresh when the day rolls over. */
fun nextMidnightMs(nowMs: Long, zone: ZoneId): Long {
    val today = localDay(nowMs, zone)
    return today.plusDays(1).atStartOfDay(zone).toInstant().toEpochMilli()
}
