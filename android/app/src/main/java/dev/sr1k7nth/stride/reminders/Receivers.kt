package dev.sr1k7nth.stride.reminders

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import dev.sr1k7nth.stride.data.StrideRepository
import dev.sr1k7nth.stride.push.PushManager

/** AlarmManager tick: fire due reminders and schedule the next one. */
class ReminderReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent?) {
        val pending = goAsync()
        Thread {
            try {
                ReminderScheduler.fireDue(context.applicationContext)
            } catch (_: Exception) {
                // Never crash the receiver; the next periodic sync reschedules alarms.
            } finally {
                pending.finish()
            }
        }.start()
    }
}

/** Re-arm alarms and re-register push after boot, app update, clock/timezone changes. */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent?) {
        val pending = goAsync()
        Thread {
            try {
                StrideRepository.init(context.applicationContext)
                ReminderScheduler.scheduleNext(context.applicationContext)
                PushManager.reregisterIfEnabled(context.applicationContext)
            } catch (_: Exception) {
            } finally {
                pending.finish()
            }
        }.start()
    }
}
