package dev.sr1k7nth.stride.sync

import android.content.Context
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import dev.sr1k7nth.stride.data.StrideRepository
import dev.sr1k7nth.stride.data.SyncConfigStore
import dev.sr1k7nth.stride.data.SyncEngine
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.util.concurrent.TimeUnit

/** Background full-state sync. WorkManager's minimum periodic interval is 15 minutes. */
class SyncWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result = withContext(Dispatchers.IO) {
        StrideRepository.init(applicationContext)
        val outcome = SyncEngine.syncOnce(applicationContext)
        if (outcome.ok || outcome.skipped) {
            Result.success()
        } else if (runAttemptCount < 2) {
            Result.retry()
        } else {
            Result.success()
        }
    }

    companion object {
        const val PERIODIC_WORK = "stride-sync-periodic"
        const val ONE_SHOT_WORK = "stride-sync-now"

        private val network = Constraints.Builder()
            .setRequiredNetworkType(NetworkType.CONNECTED)
            .build()

        /** (Re)schedule the periodic worker after setup or an interval change. */
        fun schedulePeriodic(context: Context) {
            val ctx = context.applicationContext
            val cfg = SyncConfigStore.load()
            val manager = WorkManager.getInstance(ctx)
            if (!cfg.active) {
                manager.cancelUniqueWork(PERIODIC_WORK)
                return
            }
            val seconds = cfg.intervalSeconds.coerceAtLeast(900)
            val request = PeriodicWorkRequestBuilder<SyncWorker>(seconds.toLong(), TimeUnit.SECONDS)
                .setConstraints(network)
                .build()
            manager.enqueueUniquePeriodicWork(
                PERIODIC_WORK,
                ExistingPeriodicWorkPolicy.UPDATE,
                request,
            )
        }

        fun cancel(context: Context) {
            WorkManager.getInstance(context.applicationContext).cancelUniqueWork(PERIODIC_WORK)
        }

        /** Run a sync as soon as the network is available (local edit, push nudge, button). */
        fun syncNow(context: Context) {
            val request = OneTimeWorkRequestBuilder<SyncWorker>()
                .setConstraints(network)
                .build()
            WorkManager.getInstance(context.applicationContext)
                .enqueueUniqueWork(ONE_SHOT_WORK, ExistingWorkPolicy.REPLACE, request)
        }
    }
}
