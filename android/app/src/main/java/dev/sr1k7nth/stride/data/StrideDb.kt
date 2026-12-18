package dev.sr1k7nth.stride.data

import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper

/** Local SQLite cache mirroring the sync wire schema (docs/sync.md). */
class StrideDb private constructor(context: Context) :
    SQLiteOpenHelper(context.applicationContext, "stride.db", null, 1) {

    override fun onCreate(db: SQLiteDatabase) {
        db.execSQL(
            """
            CREATE TABLE tasks (
                uuid          TEXT PRIMARY KEY,
                title         TEXT NOT NULL,
                created_at    INTEGER NOT NULL,
                updated_at    INTEGER NOT NULL,
                deleted_at    INTEGER,
                done_at       INTEGER,
                recurrence    TEXT,
                position      INTEGER NOT NULL DEFAULT 0,
                reminder_time TEXT,
                reminder_date TEXT
            )
            """.trimIndent()
        )
        db.execSQL(
            """
            CREATE TABLE completions (
                task_uuid    TEXT NOT NULL,
                day          TEXT NOT NULL,
                completed_at INTEGER NOT NULL,
                updated_at   INTEGER NOT NULL,
                deleted_at   INTEGER,
                PRIMARY KEY (task_uuid, day)
            )
            """.trimIndent()
        )
        db.execSQL("CREATE INDEX idx_completions_day ON completions (day)")
        db.execSQL("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        db.execSQL(
            """
            CREATE TABLE reminder_log (
                task_uuid  TEXT NOT NULL,
                occurrence TEXT NOT NULL,
                fired_at   INTEGER NOT NULL,
                PRIMARY KEY (task_uuid, occurrence)
            )
            """.trimIndent()
        )
    }

    override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) = Unit

    companion object {
        @Volatile
        private var instance: StrideDb? = null

        fun get(context: Context): StrideDb =
            instance ?: synchronized(this) {
                instance ?: StrideDb(context).also { instance = it }
            }
    }
}
