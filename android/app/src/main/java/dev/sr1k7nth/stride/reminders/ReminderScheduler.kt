package dev.sr1k7nth.stride.reminders

import android.app.AlarmManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import dev.sr1k7nth.stride.data.Reminder
import dev.sr1k7nth.stride.data.StrideRepository
import dev.sr1k7nth.stride.data.localDay
import dev.sr1k7nth.stride.data.nowMs
import dev.sr1k7nth.stride.widget.WidgetUpdater
import java.time.ZoneId

/**
 * Schedules local AlarmManager ticks for reminders. The same rules as the server and
 * desktop live in [Reminders.kt]; on every tick we look for due reminders, notify once
 * per (task, occurrence) and schedule the next wake-up.
 */
object ReminderScheduler {
    const val ACTION_TICK = "dev.sr1k7nth.stride.action.REMINDER_TICK"
    private const val REQUEST_CODE = 4201

    private fun pendingIntent(context: Context): PendingIntent {
        val intent = Intent(context, ReminderReceiver::class.java).setAction(ACTION_TICK)
        return PendingIntent.getBroadcast(
            context,
            REQUEST_CODE,
            intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
    }

    /** Recompute and set the single next alarm (or cancel it when nothing is scheduled). */
    @Synchronized
    fun scheduleNext(context: Context) {
        val ctx = context.applicationContext
        val repo = StrideRepository
        val now = nowMs()
        val zone = ZoneId.systemDefault()
        val today = localDay(now, zone)
        repo.pruneReminderLog(today.minusDays(7).toString())
        val next = nextTriggerAt(
            tasks = repo.tasks(),
            completions = repo.liveCompletions(),
            zone = zone,
            nowMs = now,
            alreadySent = repo.reminderLog(),
        )
        val alarms = ctx.getSystemService(Context.ALARM_SERVICE) as AlarmManager
        val pi = pendingIntent(ctx)
        if (next == null) {
            alarms.cancel(pi)
            return
        }
        val at = maxOf(next, now + 500)
        try {
            if (android.os.Build.VERSION.SDK_INT >= android.os.Build.VERSION_CODES.S &&
                !alarms.canScheduleExactAlarms()
            ) {
                alarms.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, pi)
            } else {
                alarms.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, pi)
            }
        } catch (_: SecurityException) {
            alarms.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, pi)
        }
    }

    /** Show every due reminder once, then reschedule. Call from a background thread. */
    @Synchronized
    fun fireDue(context: Context, nowMs: Long = nowMs(), zone: ZoneId = ZoneId.systemDefault()): List<Reminder> {
        val ctx = context.applicationContext
        val repo = StrideRepository
        val sent = repo.reminderLog()
        val due = dueReminders(
            tasks = repo.tasks(),
            completions = repo.liveCompletions(),
            zone = zone,
            atMs = nowMs,
            alreadySent = sent,
        )
        for (r in due) {
            ReminderNotifier.show(ctx, r)
            repo.markReminderSent(r.taskUuid, r.occurrence, nowMs)
        }
        scheduleNext(ctx)
        if (due.isNotEmpty()) WidgetUpdater.updateAll(ctx)
        return due
    }
}
