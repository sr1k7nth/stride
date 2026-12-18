@file:OptIn(androidx.compose.material3.ExperimentalMaterial3Api::class)

package dev.sr1k7nth.stride.ui

import android.app.AlarmManager
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FloatingActionButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.sr1k7nth.stride.data.OpenTask
import dev.sr1k7nth.stride.data.RECURRENCE_PRESETS
import dev.sr1k7nth.stride.data.StrideRepository
import dev.sr1k7nth.stride.data.SyncClient
import dev.sr1k7nth.stride.data.SyncConfigStore
import dev.sr1k7nth.stride.data.SyncEngine
import dev.sr1k7nth.stride.data.Task
import dev.sr1k7nth.stride.data.relativeDay
import dev.sr1k7nth.stride.push.PushManager
import dev.sr1k7nth.stride.reminders.ReminderNotifier
import dev.sr1k7nth.stride.reminders.ReminderScheduler
import dev.sr1k7nth.stride.sync.SyncWorker
import dev.sr1k7nth.stride.widget.WidgetUpdater
import java.text.SimpleDateFormat
import java.time.LocalDate
import java.time.format.DateTimeFormatter
import java.util.Date
import java.util.Locale
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

private data class UiData(
    val allTasks: List<Task>,
    val due: List<OpenTask>,
    val upcoming: List<OpenTask>,
    val doneToday: List<Task>,
    val counts: Map<LocalDate, Int>,
    val currentStreak: Int,
    val bestStreak: Int,
    val doneTodayCount: Int,
    val syncLabel: String,
)

private fun loadUiData(): UiData {
    val repo = StrideRepository
    val today = LocalDate.now()
    val open = repo.openTasks(today)
    val counts = repo.dailyCounts()
    val (current, best) = repo.streaks(counts, today)
    val cfg = SyncConfigStore.load(repo)
    val last = repo.getMeta("last_sync_ms")?.toLongOrNull()
    val error = repo.getMeta("last_sync_error").orEmpty()
    val label = when {
        !cfg.active -> "Sync off"
        error.isNotBlank() -> "Sync offline"
        last != null -> "Synced " + SimpleDateFormat("HH:mm", Locale.getDefault()).format(Date(last))
        else -> "Sync ready"
    }
    return UiData(
        allTasks = repo.tasks(),
        due = open.filter { it.isDue(today) },
        upcoming = open.filter { !it.isDue(today) },
        doneToday = repo.completedOn(today),
        counts = counts,
        currentStreak = current,
        bestStreak = best,
        doneTodayCount = counts[today] ?: 0,
        syncLabel = label,
    )
}

@Composable
fun StrideRoot(
    initialQuickAdd: Boolean,
    initialEditUuid: String?,
    initialDay: String?,
    onIntentConsumed: () -> Unit,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var refreshKey by remember { mutableIntStateOf(0) }
    var data by remember { mutableStateOf<UiData?>(null) }
    var showSettings by remember { mutableStateOf(false) }
    var sheetOpen by remember { mutableStateOf(false) }
    var sheetUuid by remember { mutableStateOf<String?>(null) }
    var quickTitle by remember { mutableStateOf("") }

    LaunchedEffect(refreshKey) {
        data = withContext(Dispatchers.IO) { loadUiData() }
    }

    LaunchedEffect(initialQuickAdd, initialEditUuid, initialDay) {
        if (initialQuickAdd) {
            sheetUuid = null
            sheetOpen = true
        } else if (initialEditUuid != null) {
            sheetUuid = initialEditUuid
            sheetOpen = true
        }
        if (initialQuickAdd || initialEditUuid != null || initialDay != null) {
            onIntentConsumed()
        }
    }

    fun afterChange() {
        scope.launch {
            withContext(Dispatchers.IO) { ReminderScheduler.scheduleNext(context) }
            SyncWorker.syncNow(context)
            WidgetUpdater.updateAll(context)
            refreshKey++
        }
    }

    fun addQuick() {
        val title = quickTitle.trim()
        if (title.isEmpty()) return
        quickTitle = ""
        scope.launch {
            try {
                withContext(Dispatchers.IO) { StrideRepository.addTask(title) }
                afterChange()
            } catch (_: Exception) {
            }
        }
    }

    fun toggle(task: Task) {
        scope.launch {
            withContext(Dispatchers.IO) { StrideRepository.toggleToday(task.uuid) }
            afterChange()
        }
    }

    fun delete(task: Task) {
        scope.launch {
            withContext(Dispatchers.IO) { StrideRepository.deleteTask(task.uuid) }
            afterChange()
        }
    }

    if (showSettings) {
        SettingsScreen(
            onBack = { showSettings = false },
            onChanged = { refreshKey++ },
        )
        return
    }

    val ui = data
    Scaffold(
        containerColor = StrideBg,
        topBar = {
            TopAppBar(
                colors = TopAppBarDefaults.topAppBarColors(
                    containerColor = StrideBg,
                    titleContentColor = StrideText,
                ),
                title = {
                    Column {
                        Text("Stride", fontWeight = FontWeight.Bold, fontSize = 20.sp)
                        Text(
                            LocalDate.now().format(DateTimeFormatter.ofPattern("EEEE d MMMM", Locale.getDefault())),
                            color = StrideDim,
                            fontSize = 11.sp,
                        )
                    }
                },
                actions = {
                    TextButton(onClick = { showSettings = true }) {
                        Text(ui?.syncLabel ?: "Sync", color = StrideAccent, fontSize = 11.sp)
                    }
                    TextButton(onClick = { showSettings = true }) {
                        Text("Settings", color = StrideDim, fontSize = 11.sp)
                    }
                },
            )
        },
        floatingActionButton = {
            FloatingActionButton(
                onClick = {
                    sheetUuid = null
                    sheetOpen = true
                },
                containerColor = StrideAccent,
                contentColor = StrideBg,
            ) {
                Text("+", fontSize = 24.sp, fontWeight = FontWeight.Bold)
            }
        },
    ) { inner ->
        if (ui == null) {
            Box(
                modifier = Modifier.fillMaxSize().padding(inner),
                contentAlignment = Alignment.Center,
            ) {
                CircularProgressIndicator(color = StrideAccent)
            }
        } else {
            LazyColumn(
                modifier = Modifier.fillMaxSize().padding(inner),
                contentPadding = PaddingValues(start = 16.dp, end = 16.dp, top = 8.dp, bottom = 90.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                item {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        OutlinedTextField(
                            value = quickTitle,
                            onValueChange = { quickTitle = it },
                            modifier = Modifier.weight(1f),
                            singleLine = true,
                            shape = RoundedCornerShape(12.dp),
                            placeholder = { Text("Add a task…", color = StrideFaint) },
                        )
                        Spacer(Modifier.width(8.dp))
                        Button(
                            onClick = { addQuick() },
                            enabled = quickTitle.isNotBlank(),
                        ) {
                            Text("Add")
                        }
                    }
                }

                item {
                    StreakCard(ui)
                }

                item {
                    HeatmapCard(ui)
                }

                if (ui.due.isEmpty() && ui.doneToday.isEmpty() && ui.upcoming.isEmpty()) {
                    item {
                        Card(colors = CardDefaults.cardColors(containerColor = StrideRaised)) {
                            Text(
                                "No tasks yet. Add one above, or tap + to set a repeat and a reminder.",
                                modifier = Modifier.padding(18.dp),
                                color = StrideDim,
                                fontSize = 13.sp,
                            )
                        }
                    }
                }

                if (ui.due.isNotEmpty()) {
                    item { SectionHeader("TO DO", ui.due.size) }
                    items(ui.due, key = { it.task.uuid }) { open ->
                        TaskRow(
                            task = open.task,
                            hint = relativeDay(open.dueDay, LocalDate.now()),
                            late = open.isOverdue(LocalDate.now()),
                            completed = false,
                            onToggle = { toggle(open.task) },
                            onEdit = {
                                sheetUuid = open.task.uuid
                                sheetOpen = true
                            },
                            onDelete = { delete(open.task) },
                        )
                    }
                }

                if (ui.doneToday.isNotEmpty()) {
                    item {
                        SectionHeader("DONE TODAY", ui.doneToday.size)
                    }
                    items(ui.doneToday, key = { "done-" + it.uuid }) { task ->
                        TaskRow(
                            task = task,
                            hint = "done today",
                            late = false,
                            completed = true,
                            onToggle = { toggle(task) },
                            onEdit = {
                                sheetUuid = task.uuid
                                sheetOpen = true
                            },
                            onDelete = { delete(task) },
                        )
                    }
                }

                if (ui.upcoming.isNotEmpty()) {
                    item { SectionHeader("UPCOMING", ui.upcoming.size) }
                    items(ui.upcoming, key = { it.task.uuid }) { open ->
                        TaskRow(
                            task = open.task,
                            hint = relativeDay(open.dueDay, LocalDate.now()),
                            late = false,
                            completed = false,
                            onToggle = { toggle(open.task) },
                            onEdit = {
                                sheetUuid = open.task.uuid
                                sheetOpen = true
                            },
                            onDelete = { delete(open.task) },
                        )
                    }
                }
            }
        }
    }

    if (sheetOpen) {
        val editing = sheetUuid?.let { id -> ui?.allTasks?.firstOrNull { it.uuid == id } }
        LaunchedEffect(sheetUuid, ui, sheetOpen) {
            if (sheetOpen && sheetUuid != null && ui != null && editing == null) {
                sheetOpen = false
            }
        }
        key(sheetUuid, editing?.uuid, sheetOpen) {
            TaskSheet(
                task = editing,
                onDismiss = { sheetOpen = false },
                onChanged = { afterChange() },
            )
        }
    }
}

@Composable
private fun SectionHeader(label: String, count: Int) {
    Row(
        modifier = Modifier.fillMaxWidth().padding(top = 10.dp, bottom = 2.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(label, color = StrideDim, fontSize = 11.sp, fontWeight = FontWeight.Medium)
        Spacer(Modifier.weight(1f))
        Text("$count", color = StrideFaint, fontSize = 11.sp)
    }
}

@Composable
private fun StreakCard(ui: UiData) {
    Card(colors = CardDefaults.cardColors(containerColor = StrideRaised)) {
        Row(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 18.dp, vertical = 14.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(modifier = Modifier.weight(1f)) {
                Text("CURRENT STREAK", color = StrideDim, fontSize = 10.sp)
                Text(
                    if (ui.currentStreak == 1) "1 day" else "${ui.currentStreak} days",
                    color = StrideHeat,
                    fontSize = 22.sp,
                    fontWeight = FontWeight.Bold,
                )
            }
            Column(modifier = Modifier.weight(1f)) {
                Text("BEST", color = StrideDim, fontSize = 10.sp)
                Text(
                    if (ui.bestStreak == 1) "1 day" else "${ui.bestStreak} days",
                    color = StrideText,
                    fontSize = 16.sp,
                    fontWeight = FontWeight.Medium,
                )
            }
            Column(horizontalAlignment = Alignment.End) {
                Text("DONE TODAY", color = StrideDim, fontSize = 10.sp)
                Text(
                    "${ui.doneTodayCount}",
                    color = StrideAccent,
                    fontSize = 22.sp,
                    fontWeight = FontWeight.Bold,
                )
            }
        }
    }
}

@Composable
private fun HeatmapCard(ui: UiData) {
    Card(colors = CardDefaults.cardColors(containerColor = StrideRaised)) {
        Column(modifier = Modifier.fillMaxWidth().padding(14.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("LAST 12 WEEKS", color = StrideDim, fontSize = 10.sp)
                Spacer(Modifier.weight(1f))
                Text(
                    "current ${ui.currentStreak}d · best ${ui.bestStreak}d",
                    color = StrideDim,
                    fontSize = 10.sp,
                )
            }
            Spacer(Modifier.height(10.dp))
            HeatmapGrid(ui.counts)
            Spacer(Modifier.height(8.dp))
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("less", color = StrideFaint, fontSize = 9.sp)
                for (count in 0..4) {
                    Box(
                        modifier = Modifier
                            .padding(start = 3.dp)
                            .size(9.dp)
                            .clip(RoundedCornerShape(2.dp))
                            .background(heatColor(count)),
                    )
                }
                Text("more", modifier = Modifier.padding(start = 3.dp), color = StrideFaint, fontSize = 9.sp)
            }
        }
    }
}

@Composable
private fun HeatmapGrid(counts: Map<LocalDate, Int>) {
    val today = LocalDate.now()
    val start = today.minusDays((today.dayOfWeek.value - 1).toLong()).minusWeeks(11)
    Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.Center) {
        Column {
            for (day in 0 until 7) {
                Row {
                    for (week in 0 until 12) {
                        val date = start.plusDays((week * 7 + day).toLong())
                        val count = counts[date] ?: 0
                        Box(
                            modifier = Modifier
                                .padding(1.dp)
                                .size(15.dp)
                                .clip(RoundedCornerShape(2.dp))
                                .background(heatColor(count)),
                        )
                    }
                }
            }
        }
    }
}

private fun heatColor(count: Int): Color = when {
    count <= 0 -> StrideLine
    count == 1 -> Color(0xFF40583A)
    count == 2 -> Color(0xFF5D824B)
    count <= 4 -> Color(0xFF7DA95E)
    else -> StrideHeat
}

@Composable
private fun TaskRow(
    task: Task,
    hint: String?,
    late: Boolean,
    completed: Boolean,
    onToggle: () -> Unit,
    onEdit: () -> Unit,
    onDelete: () -> Unit,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(10.dp))
            .clickable(onClick = onEdit)
            .padding(vertical = 3.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Checkbox(checked = completed, onCheckedChange = { onToggle() })
        Column(modifier = Modifier.weight(1f)) {
            Text(
                task.title,
                color = if (completed) StrideDim else StrideText,
                fontSize = 14.sp,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
                textDecoration = if (completed) TextDecoration.LineThrough else null,
            )
            val bits = buildList {
                task.rec?.let { add(it.label()) }
                task.reminderTime?.let { add(it) }
                hint?.let { add(it) }
            }
            if (bits.isNotEmpty()) {
                Text(
                    bits.joinToString(" · "),
                    color = if (late) StrideLate else StrideFaint,
                    fontSize = 10.sp,
                )
            }
        }
        Text(
            "×",
            modifier = Modifier.clickable(onClick = onDelete).padding(horizontal = 12.dp, vertical = 6.dp),
            color = StrideDim,
            fontSize = 18.sp,
        )
    }
}

@Composable
private fun TaskSheet(
    task: Task?,
    onDismiss: () -> Unit,
    onChanged: () -> Unit,
) {
    val scope = rememberCoroutineScope()
    val sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)
    var title by remember { mutableStateOf(task?.title.orEmpty()) }
    var recurrence by remember { mutableStateOf(task?.rec) }
    var reminderOn by remember { mutableStateOf(task?.reminderTime != null) }
    var time by remember { mutableStateOf(task?.reminderTime.orEmpty()) }
    var date by remember { mutableStateOf(task?.reminderDate.orEmpty()) }
    var error by remember { mutableStateOf<String?>(null) }
    var saving by remember { mutableStateOf(false) }
    var confirmDelete by remember { mutableStateOf(false) }

    ModalBottomSheet(
        onDismissRequest = onDismiss,
        sheetState = sheetState,
        containerColor = StrideRaised,
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .verticalScroll(rememberScrollState())
                .imePadding()
                .padding(start = 20.dp, end = 20.dp, bottom = 28.dp),
        ) {
            Text(
                if (task == null) "New task" else "Edit task",
                color = StrideText,
                fontSize = 18.sp,
                fontWeight = FontWeight.Bold,
            )
            Spacer(Modifier.height(12.dp))
            OutlinedTextField(
                value = title,
                onValueChange = { title = it },
                modifier = Modifier.fillMaxWidth(),
                label = { Text("Title") },
                singleLine = true,
            )
            Spacer(Modifier.height(14.dp))
            Text("REPEAT", color = StrideDim, fontSize = 10.sp)
            Spacer(Modifier.height(6.dp))
            LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                items(RECURRENCE_PRESETS) { preset ->
                    FilterChip(
                        selected = recurrence == preset.second,
                        onClick = {
                            recurrence = preset.second
                            if (recurrence != null) date = ""
                        },
                        label = { Text(preset.first, fontSize = 12.sp) },
                    )
                }
            }
            Spacer(Modifier.height(8.dp))
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    Text("Reminder", color = StrideText, fontSize = 14.sp)
                    Text(
                        if (recurrence == null) {
                            "Rings once on the chosen date."
                        } else {
                            "Rings at this time on every due day."
                        },
                        color = StrideDim,
                        fontSize = 11.sp,
                    )
                }
                Switch(
                    checked = reminderOn,
                    onCheckedChange = { on ->
                        reminderOn = on
                        if (on && time.isBlank()) time = "09:00"
                        if (!on) {
                            time = ""
                            date = ""
                        }
                    },
                )
            }
            if (reminderOn) {
                Spacer(Modifier.height(8.dp))
                OutlinedTextField(
                    value = time,
                    onValueChange = { time = it },
                    modifier = Modifier.fillMaxWidth(),
                    label = { Text("Time (HH:MM)") },
                    singleLine = true,
                )
                if (recurrence == null) {
                    Spacer(Modifier.height(8.dp))
                    OutlinedTextField(
                        value = date,
                        onValueChange = { date = it },
                        modifier = Modifier.fillMaxWidth(),
                        label = { Text("Date (YYYY-MM-DD)") },
                        singleLine = true,
                    )
                }
            }
            error?.let {
                Spacer(Modifier.height(8.dp))
                Text(it, color = StrideLate, fontSize = 12.sp)
            }
            Spacer(Modifier.height(16.dp))
            Row(verticalAlignment = Alignment.CenterVertically) {
                Button(
                    onClick = {
                        val cleanTitle = title.trim()
                        if (cleanTitle.isEmpty()) {
                            error = "Title is required"
                            return@Button
                        }
                        if (reminderOn && time.isBlank()) {
                            error = "Reminder needs a time"
                            return@Button
                        }
                        if (reminderOn && recurrence == null && date.isBlank()) {
                            error = "One-off reminders need a date"
                            return@Button
                        }
                        val reminderTime = if (reminderOn) time.trim() else null
                        val reminderDate = if (reminderOn && recurrence == null) date.trim() else null
                        saving = true
                        error = null
                        scope.launch {
                            try {
                                withContext(Dispatchers.IO) {
                                    if (task == null) {
                                        StrideRepository.addTask(
                                            title = cleanTitle,
                                            recurrence = recurrence,
                                            reminderTime = reminderTime,
                                            reminderDate = reminderDate,
                                        )
                                    } else {
                                        StrideRepository.updateTask(
                                            uuid = task.uuid,
                                            title = cleanTitle,
                                            recurrence = recurrence,
                                            reminderTime = reminderTime,
                                            reminderDate = reminderDate,
                                        )
                                    }
                                }
                                onChanged()
                                onDismiss()
                            } catch (e: Exception) {
                                error = e.message ?: "Could not save task"
                                saving = false
                            }
                        }
                    },
                    enabled = !saving,
                ) {
                    Text(if (task == null) "Add" else "Save")
                }
                if (task != null) {
                    TextButton(onClick = { confirmDelete = true }) {
                        Text("Delete", color = StrideLate)
                    }
                }
                Spacer(Modifier.weight(1f))
                TextButton(onClick = onDismiss) {
                    Text("Cancel", color = StrideDim)
                }
            }
        }
    }

    if (confirmDelete && task != null) {
        AlertDialog(
            onDismissRequest = { confirmDelete = false },
            title = { Text("Delete task?") },
            text = { Text("This removes it from every synced device.") },
            confirmButton = {
                TextButton(
                    onClick = {
                        confirmDelete = false
                        scope.launch {
                            withContext(Dispatchers.IO) { StrideRepository.deleteTask(task.uuid) }
                            onChanged()
                            onDismiss()
                        }
                    },
                ) {
                    Text("Delete", color = StrideLate)
                }
            },
            dismissButton = {
                TextButton(onClick = { confirmDelete = false }) { Text("Cancel") }
            },
        )
    }
}

@Composable
private fun SettingsScreen(onBack: () -> Unit, onChanged: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var loaded by remember { mutableStateOf(false) }
    var url by remember { mutableStateOf("") }
    var token by remember { mutableStateOf("") }
    var intervalMinutes by remember { mutableIntStateOf(15) }
    var status by remember { mutableStateOf<String?>(null) }
    var statusError by remember { mutableStateOf(false) }
    var pushStatus by remember { mutableStateOf("") }
    var notificationsAllowed by remember { mutableStateOf(true) }
    var working by remember { mutableStateOf(false) }

    LaunchedEffect(Unit) {
        withContext(Dispatchers.IO) {
            val cfg = SyncConfigStore.load()
            url = cfg.url
            token = cfg.token
            intervalMinutes = (cfg.intervalSeconds / 60).coerceAtLeast(15)
            pushStatus = PushManager.status(context)
            notificationsAllowed = ReminderNotifier.hasPermission(context)
        }
        loaded = true
    }

    BackHandler(onBack = onBack)

    Scaffold(
        containerColor = StrideBg,
        topBar = {
            TopAppBar(
                colors = TopAppBarDefaults.topAppBarColors(
                    containerColor = StrideBg,
                    titleContentColor = StrideText,
                ),
                title = { Text("Settings", fontWeight = FontWeight.Bold) },
                navigationIcon = {
                    TextButton(onClick = onBack) { Text("Back", color = StrideAccent) }
                },
            )
        },
    ) { inner ->
        if (!loaded) {
            Box(Modifier.fillMaxSize().padding(inner), contentAlignment = Alignment.Center) {
                CircularProgressIndicator(color = StrideAccent)
            }
            return@Scaffold
        }
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(inner)
                .verticalScroll(rememberScrollState())
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Text("SYNC SERVER", color = StrideDim, fontSize = 10.sp)
            OutlinedTextField(
                value = url,
                onValueChange = { url = it },
                modifier = Modifier.fillMaxWidth(),
                label = { Text("Server URL") },
                placeholder = { Text("https://stride.example.org") },
                singleLine = true,
            )
            OutlinedTextField(
                value = token,
                onValueChange = { token = it },
                modifier = Modifier.fillMaxWidth(),
                label = { Text("Bearer token") },
                singleLine = true,
                visualTransformation = PasswordVisualTransformation(),
            )
            Text("BACKGROUND SYNC", color = StrideDim, fontSize = 10.sp)
            LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                items(listOf(15, 30, 60)) { minutes ->
                    FilterChip(
                        selected = intervalMinutes == minutes,
                        onClick = { intervalMinutes = minutes },
                        label = { Text("$minutes min", fontSize = 12.sp) },
                    )
                }
            }
            Text(
                "Android checks at most every 15 minutes. Push nudges and local alarms make edits and reminders feel immediate.",
                color = StrideFaint,
                fontSize = 11.sp,
            )
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(
                    onClick = {
                        working = true
                        status = "Testing…"
                        statusError = false
                        scope.launch {
                            status = try {
                                val cfg = SyncConfigStore.validate(url, token, intervalMinutes * 60)
                                val pong = withContext(Dispatchers.IO) { SyncClient.ping(cfg) }
                                statusError = false
                                "Connected · server ${pong.optString("version", "ok")}"
                            } catch (e: Exception) {
                                statusError = true
                                e.message ?: "Connection failed"
                            } finally {
                                working = false
                            }
                        }
                    },
                    enabled = !working,
                ) { Text("Test") }
                Button(
                    onClick = {
                        working = true
                        scope.launch {
                            try {
                                val cfg = withContext(Dispatchers.IO) {
                                    SyncConfigStore.save(StrideRepository, url, token, intervalMinutes * 60)
                                }
                                SyncWorker.schedulePeriodic(context)
                                if (cfg.active) {
                                    SyncWorker.syncNow(context)
                                    withContext(Dispatchers.IO) { PushManager.registerWithServer(context) }
                                } else {
                                    SyncWorker.cancel(context)
                                }
                                statusError = false
                                status = if (cfg.active) {
                                    "Saved. Syncing in the background every ${cfg.intervalSeconds / 60} min."
                                } else {
                                    "Sync forgotten."
                                }
                                onChanged()
                            } catch (e: Exception) {
                                statusError = true
                                status = e.message ?: "Could not save settings"
                            } finally {
                                working = false
                            }
                        }
                    },
                    enabled = !working,
                ) { Text("Save") }
                TextButton(
                    onClick = {
                        scope.launch {
                            withContext(Dispatchers.IO) {
                                SyncConfigStore.forget(StrideRepository)
                            }
                            SyncWorker.cancel(context)
                            url = ""
                            token = ""
                            statusError = false
                            status = "Sync forgotten."
                            onChanged()
                        }
                    },
                    enabled = !working,
                ) { Text("Forget", color = StrideDim) }
            }
            TextButton(
                onClick = {
                    scope.launch {
                        status = "Syncing…"
                        val outcome = withContext(Dispatchers.IO) { SyncEngine.syncOnce(context) }
                        statusError = !outcome.ok
                        status = outcome.message
                        onChanged()
                    }
                },
            ) { Text("Sync now", color = StrideAccent) }

            status?.let {
                Text(it, color = if (statusError) StrideLate else StrideDim, fontSize = 12.sp)
            }

            HorizontalDivider(color = StrideLine)

            Text("PUSH (NTFY / UNIFIEDPUSH)", color = StrideDim, fontSize = 10.sp)
            Text(pushStatus, color = StrideText, fontSize = 13.sp)
            Text(
                "Optional. Install the ntfy app (or another UnifiedPush distributor) for instant sync nudges and server reminders. Local alarms and 15-minute polling work without it.",
                color = StrideFaint,
                fontSize = 11.sp,
            )
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(
                    onClick = {
                        PushManager.enable(context)
                        pushStatus = "Waiting for a distributor…"
                    },
                ) { Text("Enable push") }
                TextButton(
                    onClick = {
                        PushManager.disable(context)
                        pushStatus = "Push is off"
                    },
                ) { Text("Turn off", color = StrideDim) }
                TextButton(
                    onClick = {
                        scope.launch {
                            pushStatus = withContext(Dispatchers.IO) { PushManager.status(context) }
                        }
                    },
                ) { Text("Refresh", color = StrideAccent) }
            }

            HorizontalDivider(color = StrideLine)

            Text("REMINDERS", color = StrideDim, fontSize = 10.sp)
            if (!notificationsAllowed) {
                Text(
                    "Notifications are blocked. Stride cannot show reminder notifications until you allow them.",
                    color = StrideLate,
                    fontSize = 12.sp,
                )
                TextButton(
                    onClick = {
                        val intent = Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS)
                            .putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName)
                        context.startActivity(intent)
                    },
                ) { Text("Open notification settings", color = StrideAccent) }
            } else {
                Text("Notifications are allowed.", color = StrideDim, fontSize = 12.sp)
            }
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                val alarms = context.getSystemService(Context.ALARM_SERVICE) as AlarmManager
                if (!alarms.canScheduleExactAlarms()) {
                    Text(
                        "Exact alarms are off. Reminders still fire, but Android may delay them by a few minutes.",
                        color = StrideDim,
                        fontSize = 12.sp,
                    )
                    TextButton(
                        onClick = {
                            try {
                                context.startActivity(
                                    Intent(
                                        Settings.ACTION_REQUEST_SCHEDULE_EXACT_ALARM,
                                        Uri.parse("package:${context.packageName}"),
                                    )
                                )
                            } catch (_: Exception) {
                            }
                        },
                    ) { Text("Allow exact alarms", color = StrideAccent) }
                }
            }

            HorizontalDivider(color = StrideLine)
            Text(
                "Stride syncs full snapshots with last-write-wins per record. The server is the authority; tombstones make deletes and un-ticks propagate. See docs/sync.md.",
                color = StrideFaint,
                fontSize = 10.sp,
            )
        }
    }
}
