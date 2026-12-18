package dev.sr1k7nth.stride.data

import java.time.LocalDate

/** A synced task. All timestamps are Unix milliseconds; `day` fields are local YYYY-MM-DD. */
data class Task(
    val uuid: String,
    val title: String,
    val createdAt: Long,
    val updatedAt: Long,
    val deletedAt: Long?,
    val doneAt: Long?,
    val recurrence: String?,
    val position: Int,
    val reminderTime: String?,
    val reminderDate: String?,
) {
    val isRecurring: Boolean get() = !recurrence.isNullOrBlank()
    val rec: Recurrence? get() = Recurrence.parseOrNull(recurrence)
}

/** A completion for one task on one local calendar day; un-completing writes a tombstone. */
data class Completion(
    val taskUuid: String,
    val day: String,
    val completedAt: Long,
    val updatedAt: Long,
    val deletedAt: Long?,
)

data class OpenTask(val task: Task, val dueDay: LocalDate, val completedToday: Boolean) {
    fun isDue(today: LocalDate): Boolean = !dueDay.isAfter(today)
    fun isOverdue(today: LocalDate): Boolean = dueDay.isBefore(today)
}

/** Reminder payload shape shared by local alarms and push messages. */
data class Reminder(
    val taskUuid: String,
    val occurrence: String,
    val title: String,
    val reminderTime: String,
) {
    val tag: String get() = "stride:$taskUuid:$occurrence"
}
