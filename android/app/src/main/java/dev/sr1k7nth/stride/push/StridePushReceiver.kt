package dev.sr1k7nth.stride.push

import android.content.Context
import dev.sr1k7nth.stride.data.Reminder
import dev.sr1k7nth.stride.data.StrideRepository
import dev.sr1k7nth.stride.reminders.ReminderNotifier
import dev.sr1k7nth.stride.reminders.ReminderScheduler
import dev.sr1k7nth.stride.sync.SyncWorker
import org.json.JSONObject
import org.unifiedpush.android.connector.MessagingReceiver

/** Receives UnifiedPush callbacks and payloads (`{"type":"sync"}` / reminder objects). */
class StridePushReceiver : MessagingReceiver() {
    override fun onNewEndpoint(context: Context, endpoint: String, instance: String) {
        val ctx = context.applicationContext
        Thread {
            StrideRepository.init(ctx)
            PushManager.onEndpoint(ctx, endpoint)
        }.start()
    }

    override fun onRegistrationFailed(context: Context, instance: String) {
        StrideRepository.init(context.applicationContext)
        PushManager.onRegistrationFailed(null)
    }

    override fun onUnregistered(context: Context, instance: String) {
        StrideRepository.init(context.applicationContext)
        PushManager.onUnregistered()
    }

    override fun onMessage(context: Context, message: ByteArray, instance: String) {
        val ctx = context.applicationContext
        val text = String(message, Charsets.UTF_8)
        Thread {
            StrideRepository.init(ctx)
            try {
                val payload = JSONObject(text)
                when (payload.optString("type")) {
                    "reminder" -> handleReminder(ctx, payload)
                    "sync" -> Unit
                    else -> Unit
                }
            } catch (_: Exception) {
                // Ignore malformed payloads; polling remains the source of truth.
            }
            // Both reminder and sync pushes benefit from a fresh server snapshot.
            SyncWorker.syncNow(ctx)
        }.start()
    }

    private fun handleReminder(context: Context, payload: JSONObject) {
        val taskUuid = payload.optString("task_uuid", "").takeIf { it.isNotBlank() } ?: return
        val occurrence = payload.optString("occurrence", "").takeIf { it.isNotBlank() } ?: return
        val repo = StrideRepository
        val local = repo.task(taskUuid)
        val title = payload.optString("title", "").takeIf { it.isNotBlank() }
            ?: local?.title
            ?: "Stride reminder"
        val time = payload.optString("reminder_time", "").takeIf { it.isNotBlank() }
            ?: local?.reminderTime
            ?: ""
        val reminder = Reminder(taskUuid, occurrence, title, time)
        val already = repo.reminderLog().contains(taskUuid to occurrence)
        if (!already) {
            ReminderNotifier.show(context, reminder)
            repo.markReminderSent(taskUuid, occurrence)
        }
        ReminderScheduler.scheduleNext(context)
    }
}
