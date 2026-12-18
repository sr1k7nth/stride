package dev.sr1k7nth.stride.data

import android.content.ContentValues
import android.content.Context
import android.database.Cursor
import java.time.LocalDate
import java.time.ZoneId
import java.util.UUID

private fun Cursor.str(name: String): String? {
    val i = getColumnIndexOrThrow(name)
    return if (isNull(i)) null else getString(i)
}

private fun Cursor.lng(name: String): Long = getLong(getColumnIndexOrThrow(name))

private fun Cursor.lngOrNull(name: String): Long? {
    val i = getColumnIndexOrThrow(name)
    return if (isNull(i)) null else getLong(i)
}

private fun Cursor.toTask(): Task = Task(
    uuid = str("uuid") ?: "",
    title = str("title") ?: "",
    createdAt = lng("created_at"),
    updatedAt = lng("updated_at"),
    deletedAt = lngOrNull("deleted_at"),
    doneAt = lngOrNull("done_at"),
    recurrence = str("recurrence"),
    position = lng("position").toInt(),
    reminderTime = str("reminder_time"),
    reminderDate = str("reminder_date"),
)

private fun Cursor.toCompletion(): Completion = Completion(
    taskUuid = str("task_uuid") ?: "",
    day = str("day") ?: "",
    completedAt = lng("completed_at"),
    updatedAt = lng("updated_at"),
    deletedAt = lngOrNull("deleted_at"),
)

/**
 * App-wide data access. All methods are synchronous and thread-safe
 * (`@Synchronized`); call them from a background dispatcher, a Worker or a
 * Glance ActionCallback (all suspend/worker contexts), never on the main thread.
 */
object StrideRepository {
    @Volatile
    private var appContext: Context? = null

    @Synchronized
    fun init(context: Context) {
        if (appContext == null) appContext = context.applicationContext
    }

    private fun db(): StrideDb {
        val ctx = appContext ?: error("StrideRepository.init(context) was not called")
        return StrideDb.get(ctx)
    }

    // ------------------------------------------------------------------ meta

    @Synchronized
    fun getMeta(key: String): String? =
        db().readableDatabase.rawQuery("SELECT value FROM meta WHERE key = ?", arrayOf(key)).use { c ->
            if (c.moveToFirst()) c.getString(0) else null
        }

    @Synchronized
    fun setMeta(key: String, value: String?) {
        val w = db().writableDatabase
        if (value == null) {
            w.delete("meta", "key = ?", arrayOf(key))
        } else {
            w.insertWithOnConflict(
                "meta", null,
                ContentValues().apply { put("key", key); put("value", value) },
                android.database.sqlite.SQLiteDatabase.CONFLICT_REPLACE,
            )
        }
    }

    @Synchronized
    fun deviceId(): String {
        getMeta("device_id")?.takeIf { it.isNotBlank() }?.let { return it }
        val id = UUID.randomUUID().toString()
        setMeta("device_id", id)
        return id
    }

    fun isSyncConfigured(): Boolean =
        !getMeta("server_url").isNullOrBlank() && !getMeta("server_token").isNullOrBlank() &&
            getMeta("sync_enabled") == "1"

    // ----------------------------------------------------------------- reads

    @Synchronized
    fun tasks(includeDeleted: Boolean = false): List<Task> {
        val where = if (includeDeleted) "" else "WHERE deleted_at IS NULL "
        val out = ArrayList<Task>()
        db().readableDatabase.rawQuery(
            "SELECT * FROM tasks ${where}ORDER BY position, created_at, uuid", null
        ).use { c -> while (c.moveToNext()) out.add(c.toTask()) }
        return out
    }

    @Synchronized
    fun task(uuid: String): Task? =
        db().readableDatabase.rawQuery("SELECT * FROM tasks WHERE uuid = ? AND deleted_at IS NULL", arrayOf(uuid)).use { c ->
            if (c.moveToFirst()) c.toTask() else null
        }

    @Synchronized
    fun completions(): List<Completion> {
        val out = ArrayList<Completion>()
        db().readableDatabase.rawQuery(
            "SELECT * FROM completions ORDER BY day, task_uuid", null
        ).use { c -> while (c.moveToNext()) out.add(c.toCompletion()) }
        return out
    }

    @Synchronized
    fun liveCompletions(): List<Completion> = completions().filter { it.deletedAt == null }

    /** Open tasks with their next due date, due ones first (same rules as desktop). */
    @Synchronized
    fun openTasks(today: LocalDate = LocalDate.now()): List<OpenTask> {
        val live = liveCompletions()
        val todayS = today.toString()
        val doneToday = live.filter { it.day == todayS }.map { it.taskUuid }.toSet()
        val lastLive = live.groupBy { it.taskUuid }.mapValues { entry -> entry.value.maxOf { it.day } }
        val out = ArrayList<OpenTask>()
        for (t in tasks()) {
            if (t.doneAt != null) continue
            if (!t.isRecurring && t.uuid in doneToday) continue
            val due: LocalDate = if (t.isRecurring) {
                val rec = t.rec
                val anchor = lastLive[t.uuid]
                if (rec != null && anchor != null) rec.advance(LocalDate.parse(anchor)) else localDay(t.createdAt)
            } else {
                localDay(t.createdAt)
            }
            out.add(OpenTask(t, due, t.uuid in doneToday))
        }
        out.sortWith(
            compareBy<OpenTask>(
                { if (it.isDue(today)) 0 else 1 },
                { it.task.position },
                { it.dueDay },
                { it.task.createdAt },
            )
        )
        return out
    }

    @Synchronized
    fun completedOn(day: LocalDate, zone: ZoneId = ZoneId.systemDefault()): List<Task> {
        val dayS = day.toString()
        val start = day.atStartOfDay(zone).toInstant().toEpochMilli()
        val end = day.plusDays(1).atStartOfDay(zone).toInstant().toEpochMilli()
        val live = liveCompletions().filter { it.day == dayS }.associateBy { it.taskUuid }
        return tasks()
            .filter { t ->
                (t.doneAt != null && t.doneAt >= start && t.doneAt < end) || t.uuid in live
            }
            .sortedBy { t -> live[t.uuid]?.completedAt ?: t.doneAt ?: start }
    }

    @Synchronized
    fun dailyCounts(): Map<LocalDate, Int> {
        val counts = HashMap<LocalDate, Int>()
        for (c in liveCompletions()) {
            val day = try { LocalDate.parse(c.day) } catch (_: Exception) { continue }
            counts[day] = (counts[day] ?: 0) + 1
        }
        return counts
    }

    @Synchronized
    fun totalCompleted(): Int = liveCompletions().size

    /** (current, best) streak of consecutive days with at least one completion. */
    fun streaks(counts: Map<LocalDate, Int>, today: LocalDate = LocalDate.now()): Pair<Int, Int> {
        val days = counts.filterValues { it > 0 }.keys.sorted()
        if (days.isEmpty()) return 0 to 0
        var best = 1
        var run = 1
        for (i in 1 until days.size) {
            run = if (java.time.temporal.ChronoUnit.DAYS.between(days[i - 1], days[i]) == 1L) run + 1 else 1
            if (run > best) best = run
        }
        val daySet = days.toSet()
        var cursor = if (today in daySet) today else today.minusDays(1)
        var current = 0
        while (cursor in daySet) {
            current++
            cursor = cursor.minusDays(1)
        }
        return current to best
    }

    // ------------------------------------------------------------- mutations

    private fun validateTitle(title: String): String {
        val clean = title.trim()
        require(clean.isNotEmpty()) { "Task title must not be empty" }
        require(clean.length <= 1000) { "Task title is too long" }
        return clean
    }

    @Synchronized
    fun addTask(
        title: String,
        recurrence: Recurrence? = null,
        reminderTime: String? = null,
        reminderDate: String? = null,
        createdAtMs: Long = nowMs(),
    ): Task {
        val clean = validateTitle(title)
        val (time, date) = normalizeReminder(reminderTime, reminderDate, recurrence != null)
        val w = db().writableDatabase
        val uuid = UUID.randomUUID().toString()
        val stamp = nowMs()
        val position = w.rawQuery("SELECT COALESCE(MAX(position) + 1, 0) FROM tasks", null).use { c ->
            if (c.moveToFirst()) c.getInt(0) else 0
        }
        w.insertOrThrow("tasks", null, ContentValues().apply {
            put("uuid", uuid)
            put("title", clean)
            put("created_at", createdAtMs)
            put("updated_at", stamp)
            putNull("deleted_at")
            putNull("done_at")
            put("recurrence", recurrence?.encode())
            put("position", position)
            put("reminder_time", time)
            put("reminder_date", date)
        })
        return Task(uuid, clean, createdAtMs, stamp, null, null, recurrence?.encode(), position, time, date)
    }

    /** Save the whole editable state from the task sheet in one update. */
    @Synchronized
    fun updateTask(
        uuid: String,
        title: String,
        recurrence: Recurrence?,
        reminderTime: String?,
        reminderDate: String?,
    ): Boolean {
        val clean = validateTitle(title)
        val (time, date) = normalizeReminder(reminderTime, reminderDate, recurrence != null)
        val w = db().writableDatabase
        val values = ContentValues().apply {
            put("title", clean)
            put("recurrence", recurrence?.encode())
            put("reminder_time", time)
            put("reminder_date", date)
            put("updated_at", nowMs())
        }
        return w.update("tasks", values, "uuid = ? AND deleted_at IS NULL", arrayOf(uuid)) > 0
    }

    @Synchronized
    fun rename(uuid: String, title: String): Boolean {
        val clean = validateTitle(title)
        val w = db().writableDatabase
        val existing = task(uuid) ?: return false
        if (existing.title == clean) return false
        return w.update(
            "tasks",
            ContentValues().apply { put("title", clean); put("updated_at", nowMs()) },
            "uuid = ? AND deleted_at IS NULL", arrayOf(uuid),
        ) > 0
    }

    @Synchronized
    fun setReminder(uuid: String, reminderTime: String?, reminderDate: String? = null): Boolean {
        val existing = task(uuid) ?: return false
        val (time, date) = normalizeReminder(reminderTime, reminderDate, existing.isRecurring)
        return db().writableDatabase.update(
            "tasks",
            ContentValues().apply {
                put("reminder_time", time)
                put("reminder_date", date)
                put("updated_at", nowMs())
            },
            "uuid = ?", arrayOf(uuid),
        ) > 0
    }

    @Synchronized
    fun deleteTask(uuid: String): Boolean {
        val stamp = nowMs()
        return db().writableDatabase.update(
            "tasks",
            ContentValues().apply { put("deleted_at", stamp); put("updated_at", stamp) },
            "uuid = ? AND deleted_at IS NULL", arrayOf(uuid),
        ) > 0
    }

    /** Persist manual order; positions that did not change are left alone. */
    @Synchronized
    fun reorder(orderedUuids: List<String>) {
        val w = db().writableDatabase
        val current = HashMap<String, Int>()
        w.rawQuery("SELECT uuid, position FROM tasks", null).use { c ->
            while (c.moveToNext()) current[c.getString(0)] = c.getInt(1)
        }
        val stamp = nowMs()
        w.beginTransaction()
        try {
            orderedUuids.forEachIndexed { index, uuid ->
                val old = current[uuid] ?: return@forEachIndexed
                if (old != index) {
                    w.update(
                        "tasks",
                        ContentValues().apply { put("position", index); put("updated_at", stamp) },
                        "uuid = ?", arrayOf(uuid),
                    )
                }
            }
            w.setTransactionSuccessful()
        } finally {
            w.endTransaction()
        }
    }

    /** Complete [uuid] for the local day of [whenMs]. One-off tasks also get done_at. */
    @Synchronized
    fun complete(uuid: String, whenMs: Long = nowMs(), zone: ZoneId = ZoneId.systemDefault()) {
        val w = db().writableDatabase
        val t = task(uuid) ?: return
        val day = localDay(whenMs, zone).toString()
        val stamp = nowMs()
        w.beginTransaction()
        try {
            val existing = w.rawQuery(
                "SELECT deleted_at FROM completions WHERE task_uuid = ? AND day = ?", arrayOf(uuid, day)
            ).use { c -> if (c.moveToFirst()) c.isNull(0) to true else false to false }
            val exists = existing.second
            val live = exists && existing.first
            if (!live) {
                val values = ContentValues().apply {
                    put("task_uuid", uuid)
                    put("day", day)
                    put("completed_at", whenMs)
                    put("updated_at", stamp)
                    putNull("deleted_at")
                }
                w.insertWithOnConflict("completions", null, values, android.database.sqlite.SQLiteDatabase.CONFLICT_REPLACE)
                if (!t.isRecurring) {
                    w.update(
                        "tasks",
                        ContentValues().apply { put("done_at", whenMs); put("updated_at", stamp) },
                        "uuid = ?", arrayOf(uuid),
                    )
                }
            }
            w.setTransactionSuccessful()
        } finally {
            w.endTransaction()
        }
    }

    /** Un-complete a day (tombstone the completion); clears done_at if it was on that day. */
    @Synchronized
    fun uncomplete(uuid: String, day: String, whenMs: Long = nowMs(), zone: ZoneId = ZoneId.systemDefault()) {
        val w = db().writableDatabase
        val stamp = nowMs()
        val t = task(uuid) ?: return
        w.beginTransaction()
        try {
            w.update(
                "completions",
                ContentValues().apply { put("deleted_at", stamp); put("updated_at", stamp) },
                "task_uuid = ? AND day = ? AND deleted_at IS NULL", arrayOf(uuid, day),
            )
            val done = t.doneAt
            if (done != null && localDay(done, zone).toString() == day) {
                w.update(
                    "tasks",
                    ContentValues().apply { putNull("done_at"); put("updated_at", stamp) },
                    "uuid = ?", arrayOf(uuid),
                )
            }
            w.setTransactionSuccessful()
        } finally {
            w.endTransaction()
        }
    }

    @Synchronized
    fun toggleToday(uuid: String, whenMs: Long = nowMs(), zone: ZoneId = ZoneId.systemDefault()) {
        val day = localDay(whenMs, zone).toString()
        val live = db().readableDatabase.rawQuery(
            "SELECT 1 FROM completions WHERE task_uuid = ? AND day = ? AND deleted_at IS NULL",
            arrayOf(uuid, day),
        ).use { it.moveToFirst() }
        if (live) uncomplete(uuid, day, whenMs, zone) else complete(uuid, whenMs, zone)
    }

    /** Upsert a merged snapshot from the server. Local edits newer than the snapshot are kept. */
    @Synchronized
    fun applySnapshot(tasks: List<Task>, completions: List<Completion>): Pair<Int, Int> {
        val w = db().writableDatabase
        var tCount = 0
        var cCount = 0
        val existingTasks = HashMap<String, Long>()
        w.rawQuery("SELECT uuid, updated_at FROM tasks", null).use { c ->
            while (c.moveToNext()) existingTasks[c.getString(0)] = c.getLong(1)
        }
        val existingComps = HashMap<Pair<String, String>, Long>()
        w.rawQuery("SELECT task_uuid, day, updated_at FROM completions", null).use { c ->
            while (c.moveToNext()) existingComps[c.getString(0) to c.getString(1)] = c.getLong(2)
        }
        w.beginTransaction()
        try {
            for (t in tasks) {
                if (t.uuid.isBlank() || t.title.isBlank()) continue
                val local = existingTasks[t.uuid]
                if (local != null && local > t.updatedAt) continue
                val values = ContentValues().apply {
                    put("uuid", t.uuid)
                    put("title", t.title.trim())
                    put("created_at", t.createdAt)
                    put("updated_at", t.updatedAt)
                    put("deleted_at", t.deletedAt)
                    put("done_at", t.doneAt)
                    put("recurrence", t.recurrence)
                    put("position", t.position)
                    put("reminder_time", validTimeOrNull(t.reminderTime))
                    put(
                        "reminder_date",
                        if (t.isRecurring) null else validDateOrNull(t.reminderDate),
                    )
                }
                w.insertWithOnConflict("tasks", null, values, android.database.sqlite.SQLiteDatabase.CONFLICT_REPLACE)
                tCount++
            }
            for (c in completions) {
                if (c.day.isEmpty() || c.taskUuid !in existingTasks && c.taskUuid !in tasks.map { it.uuid }) continue
                val key = c.taskUuid to c.day
                val local = existingComps[key]
                if (local != null && local > c.updatedAt) continue
                val values = ContentValues().apply {
                    put("task_uuid", c.taskUuid)
                    put("day", c.day)
                    put("completed_at", c.completedAt)
                    put("updated_at", c.updatedAt)
                    put("deleted_at", c.deletedAt)
                }
                w.insertWithOnConflict("completions", null, values, android.database.sqlite.SQLiteDatabase.CONFLICT_REPLACE)
                cCount++
            }
            w.setTransactionSuccessful()
        } finally {
            w.endTransaction()
        }
        return tCount to cCount
    }

    // ------------------------------------------------------------ reminder log

    @Synchronized
    fun reminderLog(): Set<Pair<String, String>> {
        val out = HashSet<Pair<String, String>>()
        db().readableDatabase.rawQuery("SELECT task_uuid, occurrence FROM reminder_log", null).use { c ->
            while (c.moveToNext()) out.add(c.getString(0) to c.getString(1))
        }
        return out
    }

    @Synchronized
    fun markReminderSent(taskUuid: String, occurrence: String, firedAt: Long = nowMs()) {
        db().writableDatabase.insertWithOnConflict(
            "reminder_log", null,
            ContentValues().apply {
                put("task_uuid", taskUuid)
                put("occurrence", occurrence)
                put("fired_at", firedAt)
            },
            android.database.sqlite.SQLiteDatabase.CONFLICT_IGNORE,
        )
    }

    @Synchronized
    fun pruneReminderLog(beforeDay: String): Int =
        db().writableDatabase.delete("reminder_log", "occurrence < ?", arrayOf(beforeDay))
}
