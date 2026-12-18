package dev.sr1k7nth.stride.push

import android.content.Context
import dev.sr1k7nth.stride.data.StrideRepository
import dev.sr1k7nth.stride.data.SyncClient
import dev.sr1k7nth.stride.data.SyncConfigStore
import org.unifiedpush.android.connector.UnifiedPush

/**
 * UnifiedPush registration. The ntfy Android app (or another distributor) hands us an
 * endpoint URL; we register it with the Stride server so it can send sync nudges and
 * reminder pushes. Without a distributor everything still works through WorkManager
 * polling and local alarms.
 */
object PushManager {
    const val INSTANCE = "stride"

    fun isRequested(): Boolean = StrideRepository.getMeta("push_requested") == "1"

    fun status(context: Context): String {
        val repo = StrideRepository
        if (!isRequested()) return "Push is off"
        repo.getMeta("push_error")?.takeIf { it.isNotBlank() }?.let { return it }
        if (repo.getMeta("push_registered") == "1") return "Push is on"
        if (repo.getMeta("push_endpoint").isNullOrBlank()) return "Waiting for a distributor…"
        return "Endpoint not registered yet"
    }

    /** Called by the Settings button; opens the UnifiedPush distributor picker if needed. */
    fun enable(context: Context) {
        val ctx = context.applicationContext
        StrideRepository.setMeta("push_requested", "1")
        StrideRepository.setMeta("push_error", "")
        UnifiedPush.registerAppWithDialog(ctx, instance = INSTANCE)
    }

    fun disable(context: Context) {
        val ctx = context.applicationContext
        val endpoint = StrideRepository.getMeta("push_endpoint").orEmpty()
        StrideRepository.setMeta("push_requested", "0")
        StrideRepository.setMeta("push_registered", "0")
        StrideRepository.setMeta("push_endpoint", "")
        StrideRepository.setMeta("push_error", "")
        try {
            UnifiedPush.unregisterApp(ctx, INSTANCE)
        } catch (_: Exception) {
        }
        if (endpoint.isNotBlank()) {
            Thread {
                runCatching { clearOnServer(ctx, endpoint) }
            }.start()
        }
    }

    /** On every app start (and boot), ask the saved distributor to re-deliver our endpoint. */
    fun reregisterIfEnabled(context: Context) {
        val ctx = context.applicationContext
        if (!isRequested()) return
        try {
            if (UnifiedPush.getSavedDistributor(ctx) != null) {
                UnifiedPush.registerApp(ctx, instance = INSTANCE)
            }
        } catch (_: Exception) {
        }
        if (!StrideRepository.getMeta("push_endpoint").isNullOrBlank()) {
            Thread { registerWithServer(ctx) }.start()
        }
    }

    fun onEndpoint(context: Context, endpoint: String) {
        if (endpoint.isBlank()) return
        StrideRepository.setMeta("push_endpoint", endpoint)
        StrideRepository.setMeta("push_error", "")
        registerWithServer(context)
    }

    fun onUnregistered() {
        StrideRepository.setMeta("push_registered", "0")
        StrideRepository.setMeta("push_endpoint", "")
    }

    fun onRegistrationFailed(message: String?) {
        StrideRepository.setMeta("push_error", message?.takeIf { it.isNotBlank() } ?: "Push registration failed")
        StrideRepository.setMeta("push_registered", "0")
    }

    /** Best-effort registration with the Stride server; call off the main thread. */
    @Synchronized
    fun registerWithServer(context: Context): Boolean {
        val repo = StrideRepository
        val endpoint = repo.getMeta("push_endpoint").orEmpty()
        val cfg = SyncConfigStore.load(repo)
        if (!cfg.active || endpoint.isBlank()) return false
        return try {
            SyncClient.registerPush(cfg, repo.deviceId(), endpoint)
            repo.setMeta("push_registered", "1")
            repo.setMeta("push_error", "")
            true
        } catch (e: Exception) {
            repo.setMeta("push_registered", "0")
            repo.setMeta("push_error", e.message ?: "Could not register push endpoint")
            false
        }
    }

    private fun clearOnServer(context: Context, endpoint: String) {
        val repo = StrideRepository
        val cfg = SyncConfigStore.load(repo)
        if (!cfg.active) return
        SyncClient.registerPush(cfg, repo.deviceId(), "")
        repo.setMeta("push_registered", "0")
        repo.setMeta("push_endpoint", "")
        repo.setMeta("push_error", "")
    }
}
