package dev.sr1k7nth.stride

import dev.sr1k7nth.stride.data.Completion
import dev.sr1k7nth.stride.data.DAY_MS
import dev.sr1k7nth.stride.data.Recurrence
import dev.sr1k7nth.stride.data.Task
import dev.sr1k7nth.stride.data.normalizeReminder
import dev.sr1k7nth.stride.data.occurrenceMs
import dev.sr1k7nth.stride.reminders.dueReminders
import dev.sr1k7nth.stride.reminders.nextTriggerAt
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.ZoneId

class RemindersTest {
    private val utc: ZoneId = ZoneId.of("UTC")

    private fun ts(d: LocalDate, hour: Int = 8, minute: Int = 0): Long =
        d.atTime(hour, minute).atZone(utc).toInstant().toEpochMilli()

    private fun task(
        uuid: String = "task-1",
        title: String = "Water plants",
        createdAt: Long = ts(LocalDate.of(2026, 12, 10)),
        deletedAt: Long? = null,
        doneAt: Long? = null,
        recurrence: String? = null,
        reminderTime: String? = null,
        reminderDate: String? = null,
    ) = Task(uuid, title, createdAt, createdAt, deletedAt, doneAt, recurrence, 0, reminderTime, reminderDate)

    private fun completion(
        day: String,
        taskUuid: String = "task-1",
        deletedAt: Long? = null,
    ) = Completion(taskUuid, day, ts(LocalDate.parse(day)), ts(LocalDate.parse(day)), deletedAt)

    @Test
    fun oneOffFiresOnceAtScheduledMoment() {
        val t = task(reminderTime = "09:00", reminderDate = "2026-12-17")
        val at = occurrenceMs(LocalDate.of(2026, 12, 17), "09:00", utc)
        assertTrue(dueReminders(listOf(t), emptyList(), utc, at - 1).isEmpty())
        val due = dueReminders(listOf(t), emptyList(), utc, at)
        assertEquals(1, due.size)
        assertEquals("2026-12-17", due[0].occurrence)
        assertEquals("stride:task-1:2026-12-17", due[0].tag)
        assertTrue(dueReminders(listOf(t), emptyList(), utc, at, setOf("task-1" to "2026-12-17")).isEmpty())
    }

    @Test
    fun oneOffRequiresDateAndSkipsDoneDeletedOrCompleted() {
        val at = occurrenceMs(LocalDate.of(2026, 12, 17), "09:00", utc)
        assertTrue(dueReminders(listOf(task(reminderTime = "09:00")), emptyList(), utc, at).isEmpty())
        assertTrue(
            dueReminders(
                listOf(
                    task(reminderTime = "09:00", reminderDate = "2026-12-17", doneAt = at - 1000),
                    task(uuid = "t2", reminderTime = "09:00", reminderDate = "2026-12-17", deletedAt = at - 1000),
                ),
                emptyList(), utc, at,
            ).isEmpty()
        )
        assertTrue(
            dueReminders(
                listOf(task(reminderTime = "09:00", reminderDate = "2026-12-17")),
                listOf(completion("2026-12-17")), utc, at,
            ).isEmpty()
        )
    }

    @Test
    fun oneOffCatchesUpFor24HoursOnly() {
        val t = task(reminderTime = "09:00", reminderDate = "2026-12-17")
        val scheduled = occurrenceMs(LocalDate.of(2026, 12, 17), "09:00", utc)
        assertEquals(1, dueReminders(listOf(t), emptyList(), utc, scheduled + DAY_MS - 1).size)
        assertTrue(dueReminders(listOf(t), emptyList(), utc, scheduled + DAY_MS).isEmpty())
    }

    @Test
    fun taskCreatedAfterScheduledMomentDoesNotFire() {
        val scheduled = occurrenceMs(LocalDate.of(2026, 12, 17), "09:00", utc)
        val t = task(
            createdAt = scheduled + 60_000,
            reminderTime = "09:00",
            reminderDate = "2026-12-17",
        )
        assertTrue(dueReminders(listOf(t), emptyList(), utc, scheduled + 120_000).isEmpty())
    }

    @Test
    fun recurringDailyRingsOnDueDayUntilCompleted() {
        val t = task(
            createdAt = ts(LocalDate.of(2026, 12, 17), 8),
            recurrence = "daily",
            reminderTime = "09:00",
        )
        val at = occurrenceMs(LocalDate.of(2026, 12, 17), "09:00", utc)
        assertTrue(dueReminders(listOf(t), emptyList(), utc, at - 1).isEmpty())
        assertEquals(listOf("2026-12-17"), dueReminders(listOf(t), emptyList(), utc, at).map { it.occurrence })
        assertTrue(
            dueReminders(listOf(t), listOf(completion("2026-12-17")), utc, at).isEmpty()
        )
        // A tombstoned completion does not count: the reminder fires again.
        assertEquals(
            1,
            dueReminders(listOf(t), listOf(completion("2026-12-17", deletedAt = 2)), utc, at).size,
        )
    }

    @Test
    fun recurringCatchUpIsSameDayOnly() {
        val t = task(
            createdAt = ts(LocalDate.of(2026, 12, 16), 8),
            recurrence = "daily",
            reminderTime = "09:00",
        )
        val lateSameDay = occurrenceMs(LocalDate.of(2026, 12, 17), "23:59", utc)
        assertEquals(1, dueReminders(listOf(t), emptyList(), utc, lateSameDay).size)
        val afterMidnight = occurrenceMs(LocalDate.of(2026, 12, 18), "00:00", utc)
        assertTrue(dueReminders(listOf(t), emptyList(), utc, afterMidnight).isEmpty())
    }

    @Test
    fun weeklyRingsOnlyOnNextDueDay() {
        val t = task(
            createdAt = ts(LocalDate.of(2026, 12, 1), 8),
            recurrence = "weekly",
            reminderTime = "09:00",
        )
        val comp = listOf(completion("2026-12-10"))
        val before = occurrenceMs(LocalDate.of(2026, 12, 16), "09:00", utc)
        val onDue = occurrenceMs(LocalDate.of(2026, 12, 17), "09:00", utc)
        assertTrue(dueReminders(listOf(t), comp, utc, before).isEmpty())
        assertEquals(listOf("2026-12-17"), dueReminders(listOf(t), comp, utc, onDue).map { it.occurrence })
    }

    @Test
    fun overdueRecurringRingsEachDay() {
        val t = task(
            createdAt = ts(LocalDate.of(2026, 12, 10), 8),
            recurrence = "every:3",
            reminderTime = "09:00",
        )
        val dueDay = LocalDate.of(2026, 12, 10)
        assertTrue(dueReminders(listOf(t), emptyList(), utc, occurrenceMs(dueDay.minusDays(1), "12:00", utc)).isEmpty())
        assertTrue(dueReminders(listOf(t), emptyList(), utc, occurrenceMs(dueDay, "08:59", utc)).isEmpty())
        assertEquals(1, dueReminders(listOf(t), emptyList(), utc, occurrenceMs(dueDay, "09:00", utc)).size)
        assertEquals(1, dueReminders(listOf(t), emptyList(), utc, occurrenceMs(dueDay.plusDays(1), "09:00", utc)).size)
    }

    @Test
    fun deletedAndMissingReminderIgnored() {
        val at = occurrenceMs(LocalDate.of(2026, 12, 17), "09:00", utc)
        val noTime = task(recurrence = "daily")
        val deleted = task(uuid = "t2", recurrence = "daily", reminderTime = "09:00", deletedAt = 1)
        assertTrue(dueReminders(listOf(noTime, deleted), emptyList(), utc, at).isEmpty())
    }

    @Test
    fun nextTriggerFindsEarliestFutureOrNow() {
        val now = ts(LocalDate.of(2026, 12, 17), 8, 0)
        val oneOff = task(
            uuid = "a",
            reminderTime = "09:00",
            reminderDate = "2026-12-17",
            createdAt = ts(LocalDate.of(2026, 12, 17), 7),
        )
        val future = task(
            uuid = "b",
            recurrence = "daily",
            reminderTime = "10:00",
            createdAt = ts(LocalDate.of(2026, 12, 17), 7),
        )
        val expected = occurrenceMs(LocalDate.of(2026, 12, 17), "09:00", utc)
        assertEquals(expected, nextTriggerAt(listOf(oneOff, future), emptyList(), utc, now))
        // Already past 09:00 and still due: trigger now.
        val later = now + 2 * 3_600_000
        assertEquals(later, nextTriggerAt(listOf(oneOff, future), emptyList(), utc, later))
        // Completed or already notified occurrences are skipped.
        assertNull(
            nextTriggerAt(
                listOf(oneOff),
                listOf(completion("2026-12-17", taskUuid = "a")),
                utc,
                now,
            )
        )
        assertNull(nextTriggerAt(listOf(oneOff), emptyList(), utc, now, setOf("a" to "2026-12-17")))
    }

    @Test
    fun recurrenceArithmeticAndReminderValidation() {
        assertEquals(LocalDate.of(2026, 1, 31), Recurrence(Recurrence.MONTHLY).advance(LocalDate.of(2025, 12, 31)))
        assertEquals(LocalDate.of(2026, 3, 6), Recurrence(Recurrence.WEEKDAYS).advance(LocalDate.of(2026, 3, 5)))
        assertEquals("every:3", Recurrence(Recurrence.INTERVAL, 3).encode())
        assertEquals(Recurrence(Recurrence.INTERVAL, 3), Recurrence.parse("every:3"))
        assertEquals("09:30" to null, normalizeReminder("09:30", "2026-12-17", recurring = true))
        assertEquals("09:30" to "2026-12-17", normalizeReminder("09:30", "2026-12-17", recurring = false))
        assertEquals(null to null, normalizeReminder("", "2026-12-17", recurring = false))
        assertTrue(runCatching { normalizeReminder("9:30") }.isFailure)
        assertTrue(runCatching { normalizeReminder("09:30", "2026-02-30") }.isFailure)
    }
}
