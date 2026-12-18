package dev.sr1k7nth.stride

import android.app.Application
import dev.sr1k7nth.stride.data.ReminderSchedulerBridge
import dev.sr1k7nth.stride.data.StrideRepository
import dev.sr1k7nth.stride.data.SyncConfigStore
import dev.sr1k7nth.stride.push.PushManager
import dev.sr1k7nth.stride.reminders.ReminderNotifier
import dev.sr1k7nth.stride.reminders.ReminderScheduler
import dev.sr1k7nth.stride.sync.SyncWorker

class StrideApp : Application() {
    override fun onCreate() {
        super.onCreate()
        StrideRepository.init(this)
        ReminderSchedulerBridge.reschedule = { ctx -> ReminderScheduler.scheduleNext(ctx) }
        ReminderNotifier.ensureChannel(this)
        if (SyncConfigStore.load().active) SyncWorker.schedulePeriodic(this)
        // Re-arm local alarms and ask the distributor to re-deliver our push endpoint.
        Thread {
            runCatching { ReminderScheduler.scheduleNext(this) }
            runCatching { PushManager.reregisterIfEnabled(this) }
        }.start()
    }
}
