package dev.sr1k7nth.stride.data

import android.content.Context
import dev.sr1k7nth.stride.widget.WidgetUpdater
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URI
import java.net.URL

/** Connection settings. The background interval is in seconds; Android's floor is 900 (15 min). */
data class SyncConfig(
    val url: String = "",
    val token: String = "",
    val intervalSeconds: Int = DEFAULT_INTERVAL_SECONDS,
    val enabled: Boolean = false,
) {
    val active: Boolean get() = enabled && url.isNotBlank() && token.isNotBlank()
}

const val MIN_INTERVAL_SECONDS = 900
const val MAX_INTERVAL_SECONDS = 3600
const val DEFAULT_INTERVAL_SECONDS = 900

data class SyncOutcome(
    val ok: Boolean,
    val message: String,
    val skipped: Boolean = false,
    val taskCount: Int = 0,
    val completionCount: Int = 0,
)

class SyncException(message: String) : Exception(message)

/** Read and write SyncConfig using the `meta` table (keys shared with the desktop app). */
object SyncConfigStore {
    fun load(repo: StrideRepository = StrideRepository): SyncConfig {
        val url = repo.getMeta("server_url")?.trim().orEmpty()
        val token = repo.getMeta("server_token")?.trim().orEmpty()
        val interval = repo.getMeta("sync_interval")?.toIntOrNull()
            ?.coerceIn(MIN_INTERVAL_SECONDS, MAX_INTERVAL_SECONDS)
            ?: DEFAULT_INTERVAL_SECONDS
        return SyncConfig(
            url = url,
            token = token,
            intervalSeconds = interval,
            enabled = repo.getMeta("sync_enabled") == "1" && url.isNotBlank() && token.isNotBlank(),
        )
    }

    fun normalizeBaseUrl(raw: String): String {
        var url = raw.trim().trimEnd('/')
        for (suffix in listOf("/api/v1", "/api")) {
            if (url.endsWith(suffix)) {
                url = url.removeSuffix(suffix).trimEnd('/')
                break
            }
        }
        val uri = try {
            URI(url)
        } catch (_: Exception) {
            throw IllegalArgumentException("Server URL is not valid")
        }
        if (uri.scheme != "http" && uri.scheme != "https") {
            throw IllegalArgumentException("Server URL must start with http:// or https://")
        }
        if (uri.host.isNullOrBlank()) throw IllegalArgumentException("Server URL needs a host")
        if (url.any { it.isWhitespace() }) throw IllegalArgumentException("Server URL must not contain spaces")
        return url
    }

    fun validate(url: String, token: String, intervalSeconds: Int): SyncConfig {
        val cleanUrl = normalizeBaseUrl(url)
        val cleanToken = token.trim()
        if (cleanToken.isEmpty()) throw IllegalArgumentException("Bearer token is required")
        if (cleanToken.any { it.isWhitespace() }) throw IllegalArgumentException("Bearer token must not contain spaces")
        val cleanInterval = intervalSeconds.coerceIn(MIN_INTERVAL_SECONDS, MAX_INTERVAL_SECONDS)
        return SyncConfig(cleanUrl, cleanToken, cleanInterval, enabled = true)
    }

    /** Save, or forget when both URL and token are blank. Returns the stored config. */
    fun save(repo: StrideRepository, url: String, token: String, intervalSeconds: Int): SyncConfig {
        if (url.isBlank() && token.isBlank()) {
            forget(repo)
            return SyncConfig()
        }
        val clean = validate(url, token, intervalSeconds)
        repo.setMeta("server_url", clean.url)
        repo.setMeta("server_token", clean.token)
        repo.setMeta("sync_interval", clean.intervalSeconds.toString())
        repo.setMeta("sync_enabled", "1")
        repo.setMeta("last_sync_error", "")
        return clean
    }

    fun forget(repo: StrideRepository) {
        repo.setMeta("server_url", "")
        repo.setMeta("server_token", "")
        repo.setMeta("sync_interval", DEFAULT_INTERVAL_SECONDS.toString())
        repo.setMeta("sync_enabled", "0")
        repo.setMeta("last_sync_ms", "")
        repo.setMeta("last_sync_error", "")
    }
}

private fun Task.toJson(): JSONObject = JSONObject().apply {
    put("uuid", uuid)
    put("title", title)
    put("created_at", createdAt)
    put("updated_at", updatedAt)
    put("deleted_at", deletedAt ?: JSONObject.NULL)
    put("done_at", doneAt ?: JSONObject.NULL)
    put("recurrence", recurrence ?: JSONObject.NULL)
    put("position", position)
    put("reminder_time", reminderTime ?: JSONObject.NULL)
    put("reminder_date", if (isRecurring) JSONObject.NULL else (reminderDate ?: JSONObject.NULL))
}

private fun Completion.toJson(): JSONObject = JSONObject().apply {
    put("task_uuid", taskUuid)
    put("day", day)
    put("completed_at", completedAt)
    put("updated_at", updatedAt)
    put("deleted_at", deletedAt ?: JSONObject.NULL)
}

private fun JSONObject.nullableString(key: String): String? =
    if (!has(key) || isNull(key)) null else optString(key, "").takeIf { it.isNotEmpty() }

private fun JSONObject.nullableLong(key: String): Long? =
    if (!has(key) || isNull(key)) null else optLong(key)

private fun parseTasks(root: JSONObject): List<Task> {
    val arr = root.optJSONArray("tasks") ?: JSONArray()
    val out = ArrayList<Task>(arr.length())
    for (i in 0 until arr.length()) {
        val o = arr.optJSONObject(i) ?: continue
        val uuid = o.nullableString("uuid") ?: continue
        val title = o.nullableString("title")?.trim().orEmpty()
        if (uuid.isBlank() || title.isEmpty()) continue
        out.add(
            Task(
                uuid = uuid,
                title = title,
                createdAt = o.optLong("created_at"),
                updatedAt = o.optLong("updated_at"),
                deletedAt = o.nullableLong("deleted_at"),
                doneAt = o.nullableLong("done_at"),
                recurrence = o.nullableString("recurrence"),
                position = o.optInt("position", 0),
                reminderTime = o.nullableString("reminder_time"),
                reminderDate = o.nullableString("reminder_date"),
            )
        )
    }
    return out
}

private fun parseCompletions(root: JSONObject): List<Completion> {
    val arr = root.optJSONArray("completions") ?: JSONArray()
    val out = ArrayList<Completion>(arr.length())
    for (i in 0 until arr.length()) {
        val o = arr.optJSONObject(i) ?: continue
        val taskUuid = o.nullableString("task_uuid") ?: continue
        val day = o.nullableString("day") ?: continue
        if (taskUuid.isBlank() || day.isBlank()) continue
        out.add(
            Completion(
                taskUuid = taskUuid,
                day = day,
                completedAt = o.optLong("completed_at"),
                updatedAt = o.optLong("updated_at"),
                deletedAt = o.nullableLong("deleted_at"),
            )
        )
    }
    return out
}

/** Minimal HTTP client for the Stride sync API. Network only; never touches the database. */
object SyncClient {
    private const val CONNECT_TIMEOUT_MS = 10_000
    private const val READ_TIMEOUT_MS = 20_000
    private const val USER_AGENT = "stride-android/1.0"

    private fun request(
        method: String,
        url: String,
        token: String? = null,
        body: JSONObject? = null,
        timeoutMs: Int = READ_TIMEOUT_MS,
    ): JSONObject {
        val bytes = body?.toString()?.toByteArray(Charsets.UTF_8)
        val conn = (URL(url).openConnection() as HttpURLConnection).apply {
            requestMethod = method
            connectTimeout = minOf(CONNECT_TIMEOUT_MS, timeoutMs)
            readTimeout = timeoutMs
            useCaches = false
            instanceFollowRedirects = false
            setRequestProperty("Accept", "application/json")
            setRequestProperty("User-Agent", USER_AGENT)
            if (!token.isNullOrBlank()) setRequestProperty("Authorization", "Bearer $token")
            if (bytes != null) {
                doOutput = true
                setRequestProperty("Content-Type", "application/json; charset=utf-8")
                setFixedLengthStreamingMode(bytes.size)
            }
        }
        try {
            if (bytes != null) {
                conn.outputStream.use { it.write(bytes) }
            }
            val code = conn.responseCode
            val stream = if (code in 200..299) conn.inputStream else conn.errorStream
            val text = stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() }.orEmpty()
            if (code !in 200..299) {
                val detail = try {
                    JSONObject(text).optString("error", "").takeIf { it.isNotBlank() }
                } catch (_: Exception) {
                    null
                }
                throw SyncException(detail ?: "Server returned HTTP $code")
            }
            if (text.isBlank()) return JSONObject()
            return try {
                JSONObject(text)
            } catch (_: Exception) {
                throw SyncException("Server returned an invalid JSON response")
            }
        } catch (e: SyncException) {
            throw e
        } catch (e: IOException) {
            throw SyncException("Cannot reach server: ${e.message ?: e.javaClass.simpleName}")
        } catch (e: Exception) {
            throw SyncException(e.message ?: "Sync request failed")
        } finally {
            conn.disconnect()
        }
    }

    fun ping(config: SyncConfig): JSONObject {
        val base = SyncConfigStore.normalizeBaseUrl(config.url)
        return request("GET", "$base/api/v1/ping", token = config.token.trim(), timeoutMs = 10_000)
    }

    fun sync(
        config: SyncConfig,
        deviceId: String,
        tasks: List<Task>,
        completions: List<Completion>,
    ): JSONObject {
        val base = SyncConfigStore.normalizeBaseUrl(config.url)
        val body = JSONObject().apply {
            put("device_id", deviceId)
            put("tasks", JSONArray().apply { tasks.forEach { put(it.toJson()) } })
            put("completions", JSONArray().apply { completions.forEach { put(it.toJson()) } })
        }
        return request("POST", "$base/api/v1/sync", token = config.token.trim(), body = body)
    }

    fun registerPush(config: SyncConfig, deviceId: String, endpoint: String) {
        val base = SyncConfigStore.normalizeBaseUrl(config.url)
        val body = JSONObject().apply {
            put("device_id", deviceId)
            put("endpoint", endpoint)
        }
        request("POST", "$base/api/v1/push/register", token = config.token.trim(), body = body, timeoutMs = 10_000)
    }
}

/** One full-state exchange. Synchronized so the worker, push nudges and the button cannot overlap. */
object SyncEngine {
    @Synchronized
    fun syncOnce(context: Context): SyncOutcome {
        val repo = StrideRepository
        val cfg = SyncConfigStore.load(repo)
        if (!cfg.active) return SyncOutcome(true, "Sync is not configured", skipped = true)
        return try {
            val response = SyncClient.sync(cfg, repo.deviceId(), repo.tasks(includeDeleted = true), repo.completions())
            val tasks = parseTasks(response)
            val completions = parseCompletions(response)
            val (taskCount, completionCount) = repo.applySnapshot(tasks, completions)
            repo.setMeta("last_sync_ms", nowMs().toString())
            repo.setMeta("last_sync_error", "")
            ReminderSchedulerBridge.reschedule(context)
            WidgetUpdater.updateAll(context)
            SyncOutcome(
                ok = true,
                message = "Synced $taskCount tasks and $completionCount completions",
                taskCount = taskCount,
                completionCount = completionCount,
            )
        } catch (e: Exception) {
            val message = e.message ?: "Sync failed"
            repo.setMeta("last_sync_error", message)
            SyncOutcome(false, message)
        }
    }
}

/** Keeps the data layer free of notification/reminder imports; wired in [dev.sr1k7nth.stride.StrideApp]. */
object ReminderSchedulerBridge {
    @Volatile
    var reschedule: (Context) -> Unit = {}
}
