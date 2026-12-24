package com.ipreent

import android.Manifest
import android.app.Activity
import android.app.DatePickerDialog
import android.app.TimePickerDialog
import android.content.Context
import android.content.ContextWrapper
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.util.LruCache
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.annotation.StringRes
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyGridState
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.grid.rememberLazyGridState
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.*
import androidx.compose.material.icons.outlined.Settings
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.isSpecified
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.FilterQuality
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.layout.boundsInRoot
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.text.DateFormat
import java.time.LocalDateTime
import java.util.Date
import java.util.Locale
import kotlin.math.roundToInt

private val BabyBlue = Color(0xFF89CFF0)
private val DeepBlue = Color(0xFF4A90B8)

class MainActivity : ComponentActivity() {
    /** Content shared from another app, consumed once by the UI. */
    private val shared = mutableStateOf<Sources.Loaded?>(null)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        Printers.init(this)
        TemplateArt.init(this)
        Codes.init(this)
        handle(intent)
        setContent {
            val dark = androidx.compose.foundation.isSystemInDarkTheme()
            // Material You: wallpaper colours on Android 12+, brand baby blue before that. Follows the system theme.
            val scheme = when {
                Build.VERSION.SDK_INT >= 31 -> if (dark) dynamicDarkColorScheme(this) else dynamicLightColorScheme(this)
                dark -> darkColorScheme(primary = BabyBlue, onPrimary = Color(0xFF00344C), primaryContainer = Color(0xFF1F5878))
                else -> lightColorScheme(primary = DeepBlue, primaryContainer = BabyBlue, onPrimaryContainer = Color(0xFF00344C))
            }
            MaterialTheme(colorScheme = scheme) { App(shared) }
        }
    }

    /** Applies the language chosen in the debug settings (otherwise the system's). */
    override fun attachBaseContext(base: Context) { super.attachBaseContext(Lang.wrap(base)) }

    override fun onNewIntent(intent: Intent) { super.onNewIntent(intent); handle(intent) }

    private fun handle(intent: Intent?) {
        if (intent?.action != Intent.ACTION_SEND) return
        val text = intent.getStringExtra(Intent.EXTRA_TEXT)
        @Suppress("DEPRECATION")
        val uri = intent.getParcelableExtra<Uri>(Intent.EXTRA_STREAM)
        Thread {
            shared.value = try {
                if (uri != null) Sources.load(this, uri, Printers.width) else text?.let { Sources.Loaded.Text(it) }
            } catch (e: Exception) { Sources.Loaded.Text(getString(R.string.shared_open_failed, Lang.text(this, e))) }
        }.start()
    }
}

private val PERMS = if (Build.VERSION.SDK_INT >= 31)
    arrayOf(Manifest.permission.BLUETOOTH_SCAN, Manifest.permission.BLUETOOTH_CONNECT)
else arrayOf(Manifest.permission.ACCESS_FINE_LOCATION)

/** Everything the app can print. Order on the home screen comes from [Features.ANDROID] weights + usage. */
private enum class Tool(val key: String, @StringRes val label: Int, @StringRes val blurb: Int, val icon: ImageVector) {
    PHOTO("photo", R.string.tool_photo, R.string.tool_photo_blurb, Icons.Default.Image),
    DOCUMENT("document", R.string.tool_document, R.string.tool_document_blurb, Icons.Default.Description),
    TEXT("text", R.string.tool_text, R.string.tool_text_blurb, Icons.Default.TextFields),
    RECEIPT("receipt", R.string.tool_receipt, R.string.tool_receipt_blurb, Icons.Default.Receipt),
    TEMPLATE("template", R.string.tool_template, R.string.tool_template_blurb, Icons.Default.AutoAwesome),
    LIST("list", R.string.tool_list, R.string.tool_list_blurb, Icons.Default.Checklist),
    CODE("code", R.string.tool_code, R.string.tool_code_blurb, Icons.Default.QrCode2),
    BANNER("banner", R.string.tool_banner, R.string.tool_banner_blurb, Icons.Default.ViewDay),
    RULER("ruler", R.string.tool_ruler, R.string.tool_ruler_blurb, Icons.Default.Straighten);

    companion object { fun of(key: String) = entries.first { it.key == key } }
}

/** The three top-level destinations: Material 3 asks for 3-5 in a navigation bar. */
private enum class Dest(@StringRes val label: Int, val icon: ImageVector) {
    CREATE(R.string.nav_create, Icons.Default.Apps), QUEUE(R.string.nav_queue, Icons.Default.Print), HISTORY(R.string.nav_history, Icons.Default.History)
}

/** How often each tool is used (decayed counts), and the home-screen order worked out once per run. */
private object Usage {
    private var order: List<Tool>? = null
    private fun prefs(ctx: Context) = ctx.getSharedPreferences("usage", Context.MODE_PRIVATE)
    private fun load(ctx: Context): Map<String, Double> = runCatching {
        val o = JSONObject(prefs(ctx).getString("counts", "{}")!!)
        o.keys().asSequence().associateWith { o.getDouble(it) }
    }.getOrDefault(emptyMap())

    /** Fixed for the whole run, so tiles never move while you look at them. */
    fun order(ctx: Context) = order ?: Features.ranked(Features.ANDROID, load(ctx)).map(Tool::of).also { order = it }

    fun record(ctx: Context, tool: Tool) {
        prefs(ctx).edit().putString("counts", JSONObject(Features.recordUse(load(ctx), tool.key)).toString()).apply()
    }
}

/** A paper slip that flies from the Print button to the Queue tab when a job is added. */
private class Fly {
    var from by mutableStateOf(Offset.Unspecified)
    var to by mutableStateOf(Offset.Unspecified)
    val t = Animatable(0f)
    var flying by mutableStateOf(false)
    var landed by mutableIntStateOf(0)

    suspend fun go() {
        if (from.isSpecified && to.isSpecified) {
            flying = true
            t.snapTo(0f)
            t.animateTo(1f, tween(700, easing = FastOutSlowInEasing))
            flying = false
        }
        landed++
    }
}

private val LocalFly = staticCompositionLocalOf { Fly() }

/** Wall clock that ticks twice a second while shown, for countdowns. */
@Composable
private fun rememberNow(): Long {
    val now by produceState(System.currentTimeMillis()) { while (isActive) { value = System.currentTimeMillis(); delay(500) } }
    return now
}

private fun eta(seconds: Double) = Protocol.formatEta(seconds)

/** "about 0:12 left" (or "0:12 left" with [about] false), or "finishing" once the estimate has run out but the printer hasn't said it's done. */
private fun left(ctx: Context, e: QueueEntry, now: Long, about: Boolean = true) = e.remaining(now).let {
    if (it > 0) ctx.getString(if (about) R.string.left_about else R.string.left_short, eta(it)) else ctx.getString(R.string.left_finishing)
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun App(shared: MutableState<Sources.Loaded?>) {
    val ctx = LocalContext.current
    val order = remember { Usage.order(ctx) }
    var dest by rememberSaveable { mutableStateOf(Dest.CREATE) }
    var tool by rememberSaveable { mutableStateOf<Tool?>(null) }
    var photo by remember { mutableStateOf<List<Bitmap>>(emptyList()) }
    var docs by remember { mutableStateOf<List<Bitmap>>(emptyList()) }
    var text by remember { mutableStateOf("") }
    var pending by remember { mutableStateOf<Pair<Job, Boolean>?>(null) }     // job, save to history
    var sheet by rememberSaveable { mutableStateOf(false) }      // saved, so it survives a language change
    val snack = remember { SnackbarHostState() }
    val scope = rememberCoroutineScope()
    val fly = remember { Fly() }
    val queue by Printers.queue.collectAsState()
    val active = queue.count { it.active }
    var granted by remember { mutableStateOf(false) }
    val askPerms = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { r ->
        granted = r.values.all { it }
    }
    LaunchedEffect(Unit) { askPerms.launch(PERMS) }

    shared.value?.let { s ->
        when (s) {
            is Sources.Loaded.Pages -> if (s.document) { docs = s.bitmaps; tool = Tool.DOCUMENT } else { photo = s.bitmaps; tool = Tool.PHOTO }
            is Sources.Loaded.Text -> { text = s.text; tool = Tool.TEXT }
        }
        dest = Dest.CREATE
        shared.value = null
    }

    var template by remember { mutableStateOf<Pair<Job, String>?>(null) }      // the last job made from a template, and its id
    fun submit(job: Job, save: Boolean = true) {
        if (save) tool?.let { Usage.record(ctx, it) }
        template?.let { (j, id) -> if (j === job) RecentTemplates.add(ctx, id) }
        scope.launch { fly.go() }
        scope.launch {
            try { Printers.enqueue(job, saveToHistory = save).await(); snack.showSnackbar(ctx.getString(R.string.snack_printed, job.title)) }
            catch (e: CancellationException) { if (isActive) snack.showSnackbar(ctx.getString(R.string.snack_removed, job.title)) else throw e }
            catch (e: Throwable) { snack.showSnackbar(e.message?.let { Lang.text(ctx, e) } ?: ctx.getString(R.string.snack_print_failed)) }
        }
    }
    // Something already printing? Ask first: the printer's own progress is easy to miss.
    fun print(job: Job, save: Boolean) {
        when {
            !granted -> askPerms.launch(PERMS)
            Printers.busy -> pending = job to save
            else -> submit(job, save)
        }
    }
    val print: (Job) -> Unit = { print(it, true) }

    BackHandler(dest == Dest.CREATE && tool != null) { tool = null }
    BackHandler(dest != Dest.CREATE) { dest = Dest.CREATE }

    CompositionLocalProvider(LocalFly provides fly) {
        Box(Modifier.fillMaxSize()) {
            Scaffold(
                topBar = {
                    val t = tool.takeIf { dest == Dest.CREATE }
                    TopAppBar(
                        title = {
                            Text(stringResource(t?.label ?: if (dest == Dest.CREATE) R.string.app_name else dest.label), fontWeight = FontWeight.Bold)
                        },
                        navigationIcon = {
                            if (t != null) IconButton({ tool = null }) { Icon(Icons.AutoMirrored.Filled.ArrowBack, stringResource(R.string.back_to_tools)) }
                        },
                        actions = { PrinterChip(active > 0) { sheet = true } },
                    )
                },
                bottomBar = {
                    NavigationBar {
                        Dest.entries.forEach { d ->
                            NavigationBarItem(
                                selected = dest == d,
                                onClick = { if (d == Dest.CREATE && dest == Dest.CREATE) tool = null; dest = d },
                                icon = { if (d == Dest.QUEUE) QueueIcon(active) else Icon(d.icon, null) },
                                label = { Text(stringResource(d.label)) },
                            )
                        }
                    }
                },
                snackbarHost = { SnackbarHost(snack) },
            ) { pad ->
                Column(Modifier.padding(pad).fillMaxSize()) {
                    if (dest == Dest.CREATE) NowPrinting(queue) { dest = Dest.QUEUE }
                    Box(Modifier.weight(1f)) {
                        when (dest) {
                            Dest.QUEUE -> QueueScreen(queue)
                            Dest.HISTORY -> HistoryTab { print(Printers.reprintJob(it), false) }
                            Dest.CREATE -> when (tool) {
                                null -> HomeScreen(order) { tool = it }
                                Tool.PHOTO -> ImageTab(false, photo, { photo = it }, print)
                                Tool.DOCUMENT -> ImageTab(true, docs, { docs = it }, print)
                                Tool.TEXT -> TextTab(text, { text = it }, print)
                                Tool.LIST -> ListTab(print)
                                Tool.BANNER -> BannerTab(print)
                                Tool.CODE -> CodeTab { job, save -> print(job, save) }
                                Tool.RECEIPT -> ReceiptTab(print)
                                Tool.TEMPLATE -> TemplatesTab { job, id -> template = job to id; print(job) }
                                Tool.RULER -> RulerTab(print)
                            }
                        }
                    }
                }
            }
            FlyingSlip(fly)
        }
    }

    pending?.let { (job, save) -> BusyDialog(job, onAdd = { pending = null; submit(job, save) }, onCancel = { pending = null }) }
    if (sheet) PrinterSheet(granted, snack) { sheet = false }
}

@Composable
private fun QueueIcon(active: Int) {
    val fly = LocalFly.current
    val pulse = remember { Animatable(1f) }
    LaunchedEffect(fly.landed) {
        if (fly.landed > 0) {
            pulse.animateTo(1.35f, tween(140))
            pulse.animateTo(1f, spring(dampingRatio = Spring.DampingRatioMediumBouncy))
        }
    }
    BadgedBox(badge = { if (active > 0) Badge { Text("$active") } },
        modifier = Modifier.onGloballyPositioned { fly.to = it.boundsInRoot().center }
            .graphicsLayer { scaleX = pulse.value; scaleY = pulse.value }) {
        Icon(Dest.QUEUE.icon, null)
    }
}

@Composable
private fun FlyingSlip(fly: Fly) {
    if (!fly.flying) return
    val t = fly.t.value
    val a = fly.from
    val b = fly.to
    val c = Offset((a.x + b.x) / 2, minOf(a.y, b.y) - 220f)       // arc up and over
    val p = a * ((1 - t) * (1 - t)) + c * (2 * (1 - t) * t) + b * (t * t)
    val sizeDp = 36f - 14f * t
    val half = with(LocalDensity.current) { (sizeDp / 2).dp.toPx() }
    Box(
        Modifier.offset { IntOffset((p.x - half).roundToInt(), (p.y - half).roundToInt()) }
            .size(sizeDp.dp)
            .graphicsLayer { rotationZ = -12f * (1 - t); alpha = if (t > 0.92f) (1 - t) / 0.08f else 1f }
            .clip(CircleShape).background(MaterialTheme.colorScheme.primary),
        contentAlignment = Alignment.Center,
    ) { Icon(Icons.Default.Description, null, Modifier.size((sizeDp * 0.55f).dp), tint = MaterialTheme.colorScheme.onPrimary) }
}

@Composable
private fun BusyDialog(job: Job, onAdd: () -> Unit, onCancel: () -> Unit) {
    val now = rememberNow()
    val queue by Printers.queue.collectAsState()
    val active = queue.filter { it.active }
    val cur = active.firstOrNull { it.state != JobState.WAITING } ?: active.firstOrNull()
    if (cur == null) {      // it finished while we were asking
        AlertDialog(onDismissRequest = onCancel, icon = { Icon(Icons.Default.Print, null) },
            title = { Text(stringResource(R.string.busy_free_title)) }, text = { Text(stringResource(R.string.busy_free_text, job.title)) },
            confirmButton = { TextButton(onAdd) { Text(stringResource(R.string.action_print)) } },
            dismissButton = { TextButton(onCancel) { Text(stringResource(R.string.action_cancel)) } })
        return
    }
    val left = cur.remaining(now)
    val head = if (left > 0) stringResource(R.string.busy_printing_left, cur.title, eta(left))
               else stringResource(R.string.busy_printing_almost, cur.title)
    val more = if (active.size > 1) " " + pluralStringResource(R.plurals.busy_more_waiting, active.size - 1, active.size - 1) else ""
    val ask = stringResource(R.string.busy_add_question, job.title, eta(Printers.queueRemaining(now)),
        eta(Printers.estimate(job.rows.size, job.copies)))
    AlertDialog(
        onDismissRequest = onCancel,
        icon = { Icon(Icons.Default.HourglassTop, null) },
        title = { Text(stringResource(R.string.busy_title)) },
        text = { Text("$head$more\n\n$ask") },
        confirmButton = { TextButton(onAdd) { Text(stringResource(R.string.busy_add)) } },
        dismissButton = { TextButton(onCancel) { Text(stringResource(R.string.action_cancel)) } },
    )
}

/** Printer name + gear in the top bar: clearly a button that opens the printer settings. */
@Composable
private fun PrinterChip(printing: Boolean, onClick: () -> Unit) {
    val name by Printers.printerName.collectAsState()
    AssistChip(
        onClick = onClick,
        label = { Text(name ?: stringResource(R.string.printer_setup), maxLines = 1, overflow = TextOverflow.Ellipsis) },
        leadingIcon = {
            if (printing) CircularProgressIndicator(Modifier.size(16.dp), strokeWidth = 2.dp)
            else Icon(Icons.Default.Print, null, Modifier.size(18.dp))
        },
        trailingIcon = { Icon(Icons.Outlined.Settings, stringResource(R.string.printer_settings), Modifier.size(18.dp)) },
        colors = if (name == null) AssistChipDefaults.assistChipColors(containerColor = MaterialTheme.colorScheme.primaryContainer)
                 else AssistChipDefaults.assistChipColors(),
        modifier = Modifier.padding(end = 8.dp).widthIn(max = 200.dp),
    )
}

/** Paper speed for time estimates and the language override (opened by tapping the printer's name 7 times in [PrinterSheet]). */
@Composable
private fun DebugSettings(debugSpeed: Double?, onHide: () -> Unit) {
    val ctx = LocalContext.current
    val nominal = Protocol.NOMINAL_MM_PER_S.toFloat()
    var value by remember(debugSpeed) { mutableFloatStateOf((debugSpeed ?: Protocol.NOMINAL_MM_PER_S).toFloat().coerceIn(2f, 30f)) }
    HorizontalDivider(Modifier.padding(vertical = 12.dp))
    Text(stringResource(R.string.debug_title), style = MaterialTheme.typography.titleSmall)
    Spacer(Modifier.height(4.dp))
    Text(stringResource(R.string.debug_speed_info, "%.0f".format(nominal)),
        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    Spacer(Modifier.height(8.dp))
    Row {
        Text(stringResource(R.string.debug_paper_speed), style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f))
        Text(stringResource(R.string.debug_speed_value, "%.1f".format(value)), style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.primary)
    }
    // 2 to 30 mm/s, snapped to 0.5 (no tick marks: 56 of them would just be noise).
    Slider(value, { value = (it * 2).roundToInt() / 2f }, valueRange = 2f..30f,
        onValueChangeFinished = { Printers.setDebugSpeed(value.toDouble()) })
    Printers.lastMeasuredSpeed?.let {
        Text(stringResource(R.string.debug_last_measured, "%.1f".format(it)),
            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
    Row {
        TextButton({ value = nominal; Printers.setDebugSpeed(null) }, enabled = debugSpeed != null) {
            Text(stringResource(R.string.debug_back_to, "%.0f".format(nominal)))
        }
    }
    // Language: system (the default), or English / Spanish to test a translation. Applied by recreating the activity.
    Spacer(Modifier.height(8.dp))
    Text(stringResource(R.string.debug_language), style = MaterialTheme.typography.bodyMedium)
    Text(stringResource(R.string.debug_language_hint), style = MaterialTheme.typography.bodySmall,
        color = MaterialTheme.colorScheme.onSurfaceVariant)
    val chosen = remember { Lang.choice(ctx) }
    Row(Modifier.padding(top = 4.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Lang.CHOICES.forEach { c ->
            FilterChip(chosen == c, {
                if (c != chosen) { Lang.set(ctx, c); Printers.languageChanged(); ctx.findActivity()?.recreate() }
            }, { Text(stringResource(languageName(c))) })
        }
    }
    Row {
        Spacer(Modifier.weight(1f))
        TextButton(onHide) { Text(stringResource(R.string.debug_hide)) }
    }
}

@StringRes
private fun languageName(choice: String) = when (choice) {
    "en" -> R.string.language_en
    "es" -> R.string.language_es
    else -> R.string.language_system
}

private tailrec fun Context.findActivity(): Activity? = when (this) {
    is Activity -> this
    is ContextWrapper -> baseContext.findActivity()
    else -> null
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun PrinterSheet(granted: Boolean, snack: SnackbarHostState, onClose: () -> Unit) {
    val scope = rememberCoroutineScope()
    val name by Printers.printerName.collectAsState()
    val darkness by Printers.darkness.collectAsState()
    val status by Printers.status.collectAsState()
    val debugSpeed by Printers.debugSpeed.collectAsState()
    var found by remember { mutableStateOf<List<Found>?>(null) }
    var scanning by remember { mutableStateOf(false) }
    // Hidden debug settings: tap the printer's name 7 times, like Android's "build number".
    val context = LocalContext.current
    var debugOpen by remember { mutableStateOf(Printers.debugUnlocked) }
    var taps by remember { mutableIntStateOf(0) }
    var toast by remember { mutableStateOf<Toast?>(null) }
    fun say(text: String) { toast?.cancel(); toast = Toast.makeText(context, text, Toast.LENGTH_SHORT).also { it.show() } }
    ModalBottomSheet(onDismissRequest = onClose) {
        Column(Modifier.verticalScroll(rememberScrollState()).padding(horizontal = 24.dp).padding(bottom = 24.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.clickable(
                interactionSource = remember { MutableInteractionSource() }, indication = null) {
                taps++
                when {
                    debugOpen -> if (taps == 1) say(context.getString(R.string.sheet_debug_open))
                    taps >= 7 -> { Printers.debugUnlocked = true; debugOpen = true; say(context.getString(R.string.sheet_debug_unlocked)) }
                    taps >= 3 -> say(context.resources.getQuantityString(R.plurals.sheet_debug_taps, 7 - taps, 7 - taps))
                }
            }) {
                Box(Modifier.size(48.dp).clip(CircleShape).background(MaterialTheme.colorScheme.primaryContainer), contentAlignment = Alignment.Center) {
                    Icon(Icons.Default.Print, null, tint = MaterialTheme.colorScheme.onPrimaryContainer)
                }
                Column(Modifier.padding(start = 16.dp).weight(1f)) {
                    Text(name ?: stringResource(R.string.sheet_no_printer), style = MaterialTheme.typography.titleMedium)
                    Text(if (name == null) stringResource(R.string.sheet_no_printer_hint)
                         else stringResource(R.string.sheet_printer_info, Printers.model().name, status),
                        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
            Spacer(Modifier.height(24.dp))
            Row {
                Text(stringResource(R.string.sheet_darkness), style = MaterialTheme.typography.titleSmall, modifier = Modifier.weight(1f))
                Text(stringResource(darkness.label), style = MaterialTheme.typography.titleSmall, color = MaterialTheme.colorScheme.primary)
            }
            Slider(darkness.ordinal.toFloat(), { Printers.setDarkness(Darkness.entries[it.roundToInt()]) },
                valueRange = 0f..(Darkness.entries.size - 1).toFloat(), steps = Darkness.entries.size - 2)
            Row {
                Text(stringResource(R.string.sheet_lighter), style = MaterialTheme.typography.labelSmall, modifier = Modifier.weight(1f))
                Text(stringResource(R.string.sheet_darker), style = MaterialTheme.typography.labelSmall)
            }
            Spacer(Modifier.height(8.dp))
            Text(stringResource(if (debugSpeed != null) R.string.sheet_estimates_debug else R.string.sheet_estimates, "%.1f".format(Printers.speed())),
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            if (name != null) {
                // Which paper to buy and what the printer can do; transport tuning is left out (Model.details).
                Spacer(Modifier.height(16.dp))
                Text(stringResource(R.string.sheet_details), style = MaterialTheme.typography.titleSmall)
                Spacer(Modifier.height(4.dp))
                Printers.model().details(context).forEach { (label, value) ->
                    Row(Modifier.padding(vertical = 2.dp)) {
                        Text(label, style = MaterialTheme.typography.bodySmall, modifier = Modifier.width(120.dp))
                        Text(value, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                            modifier = Modifier.weight(1f))
                    }
                }
            }
            if (debugOpen) DebugSettings(debugSpeed, onHide = { Printers.debugUnlocked = false; debugOpen = false; taps = 0 })
            HorizontalDivider(Modifier.padding(vertical = 12.dp))
            ListItem(headlineContent = { Text(stringResource(R.string.sheet_check_status)) },
                leadingContent = { Icon(Icons.Default.BatteryStd, null) },
                modifier = Modifier.clickable(enabled = granted && !Printers.busy) {
                    scope.launch { snack.showSnackbar(runCatching { Printers.readStatus() }.getOrElse { Lang.text(context, it, R.string.sheet_error) }) }
                    onClose()
                })
            ListItem(headlineContent = { Text(stringResource(if (scanning) R.string.sheet_scanning else R.string.sheet_find)) },
                leadingContent = { if (scanning) CircularProgressIndicator(Modifier.size(24.dp), strokeWidth = 2.dp) else Icon(Icons.Default.BluetoothSearching, null) },
                modifier = Modifier.clickable(enabled = granted && !scanning) {
                    scanning = true
                    scope.launch {
                        found = runCatching { Printers.scan() }.getOrElse { snack.showSnackbar(Lang.text(context, it, R.string.sheet_scan_failed)); null }
                        scanning = false
                    }
                })
            if (name != null) ListItem(headlineContent = { Text(stringResource(R.string.sheet_forget)) },
                leadingContent = { Icon(Icons.Default.LinkOff, null) },
                modifier = Modifier.clickable { Printers.forget() })
        }
    }
    found?.let { list ->
        AlertDialog(onDismissRequest = { found = null }, confirmButton = { TextButton({ found = null }) { Text(stringResource(R.string.action_close)) } },
            title = { Text(stringResource(if (list.isEmpty()) R.string.sheet_none_found else R.string.sheet_pick)) },
            text = {
                Column {
                    if (list.isEmpty()) Text(stringResource(R.string.sheet_none_found_hint))
                    list.forEach { f ->
                        TextButton({ Printers.remember(f); found = null }) { Text("${f.name}  ·  ${f.address}") }
                    }
                }
            })
    }
}

/** Shown above the tools while something prints; tap to open the queue. */
@Composable
private fun NowPrinting(queue: List<QueueEntry>, open: () -> Unit) {
    val active = queue.filter { it.active }
    val cur = active.firstOrNull { it.state != JobState.WAITING } ?: active.firstOrNull() ?: return
    val now = rememberNow()
    val ctx = LocalContext.current
    Surface(color = MaterialTheme.colorScheme.secondaryContainer, shape = MaterialTheme.shapes.medium,
        modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 4.dp).clip(MaterialTheme.shapes.medium).clickable(onClick = open)) {
        Column(Modifier.padding(horizontal = 16.dp, vertical = 10.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(stateText(ctx, cur) + " “${cur.title}”", Modifier.weight(1f), maxLines = 1, overflow = TextOverflow.Ellipsis,
                    style = MaterialTheme.typography.labelLarge)
                Text(left(ctx, cur, now, about = false) + if (active.size > 1) " · " + stringResource(R.string.now_waiting, active.size - 1) else "",
                    style = MaterialTheme.typography.labelMedium)
            }
            LinearProgressIndicator({ cur.timeFraction(now) }, Modifier.fillMaxWidth().padding(top = 6.dp))
        }
    }
}

private fun stateText(ctx: Context, e: QueueEntry) = when (e.state) {
    JobState.WAITING -> ctx.getString(R.string.state_waiting)
    JobState.CONNECTING -> ctx.getString(R.string.state_connecting)
    else -> if (e.copies > 1) ctx.getString(R.string.state_printing_copy, e.copy, e.copies) else ctx.getString(R.string.state_printing)
}

/** Home: every tool on one screen. The two most likely ones get big tiles, the rest a compact grid. */
@Composable
private fun HomeScreen(order: List<Tool>, open: (Tool) -> Unit) {
    LazyVerticalGrid(GridCells.Fixed(2), contentPadding = PaddingValues(16.dp),
        horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        item(span = { GridItemSpan(maxLineSpan) }) {
            Text(stringResource(R.string.home_title), style = MaterialTheme.typography.titleMedium)
        }
        items(order.take(2), key = { it.key }) { t ->
            Card(onClick = { open(t) }, colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.primaryContainer),
                modifier = Modifier.height(148.dp)) {
                Column(Modifier.fillMaxSize().padding(16.dp), verticalArrangement = Arrangement.SpaceBetween) {
                    Box(Modifier.size(48.dp).clip(CircleShape).background(MaterialTheme.colorScheme.primary), contentAlignment = Alignment.Center) {
                        Icon(t.icon, null, tint = MaterialTheme.colorScheme.onPrimary)
                    }
                    Column {
                        Text(stringResource(t.label), style = MaterialTheme.typography.titleLarge)
                        Text(stringResource(t.blurb), style = MaterialTheme.typography.bodySmall, maxLines = 2)
                    }
                }
            }
        }
        item(span = { GridItemSpan(maxLineSpan) }) {
            Text(stringResource(R.string.home_more), style = MaterialTheme.typography.labelLarge, modifier = Modifier.padding(top = 8.dp))
        }
        items(order.drop(2), key = { it.key }) { t ->
            Card(onClick = { open(t) }, colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainerHigh)) {
                Row(Modifier.fillMaxWidth().heightIn(min = 72.dp).padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
                    Icon(t.icon, null, tint = MaterialTheme.colorScheme.primary)
                    Column(Modifier.padding(start = 12.dp)) {
                        Text(stringResource(t.label), style = MaterialTheme.typography.titleSmall, maxLines = 1)
                        Text(stringResource(t.blurb), style = MaterialTheme.typography.bodySmall, maxLines = 2,
                            color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
            }
        }
    }
}

@Composable
private fun QueueScreen(queue: List<QueueEntry>) {
    val now = rememberNow()
    val ctx = LocalContext.current
    val active = queue.filter { it.active }
    val done = queue.filterNot { it.active }.reversed()
    if (queue.isEmpty()) {
        Column(Modifier.fillMaxSize().padding(32.dp), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.Center) {
            Icon(Icons.Default.Print, null, Modifier.size(48.dp), tint = MaterialTheme.colorScheme.outline)
            Text(stringResource(R.string.queue_empty_title), style = MaterialTheme.typography.titleMedium, modifier = Modifier.padding(top = 12.dp))
            Text(stringResource(R.string.queue_empty_text), color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        return
    }
    LazyColumn(Modifier.fillMaxSize()) {
        if (active.isNotEmpty()) item {
            Text(stringResource(R.string.queue_all_done, eta(active.sumOf { it.remaining(now) })), style = MaterialTheme.typography.titleMedium,
                modifier = Modifier.padding(16.dp, 12.dp))
        }
        var ahead = 0.0
        items(active, key = { it.id }) { e ->
            val startsIn = ahead
            ahead += e.remaining(now)
            ListItem(
                leadingContent = { Thumb(e.thumb) },
                headlineContent = { Text(e.title, maxLines = 1, overflow = TextOverflow.Ellipsis) },
                supportingContent = {
                    Column {
                        Text(when (e.state) {
                            JobState.WAITING -> stringResource(R.string.queue_starts_in, eta(startsIn), eta(e.seconds))
                            JobState.CONNECTING -> stringResource(R.string.queue_connecting, left(ctx, e, now))
                            else -> "${stateText(ctx, e)} · ${left(ctx, e, now)}"
                        })
                        if (e.state != JobState.WAITING) LinearProgressIndicator({ e.timeFraction(now) }, Modifier.fillMaxWidth().padding(top = 6.dp))
                    }
                },
                trailingContent = {
                    if (e.state == JobState.WAITING) IconButton({ Printers.cancel(e.id) }) { Icon(Icons.Default.Close, stringResource(R.string.queue_remove)) }
                },
            )
        }
        if (done.isNotEmpty()) item {
            Row(Modifier.fillMaxWidth().padding(start = 16.dp, end = 8.dp, top = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                Text(stringResource(R.string.queue_finished), style = MaterialTheme.typography.labelLarge, modifier = Modifier.weight(1f))
                TextButton({ Printers.clearFinished() }) { Text(stringResource(R.string.queue_clear)) }
            }
        }
        items(done, key = { it.id }) { e ->
            val time = DateFormat.getTimeInstance(DateFormat.SHORT).format(Date(e.finishedAt))
            ListItem(
                leadingContent = { Thumb(e.thumb) },
                headlineContent = { Text(e.title, maxLines = 1, overflow = TextOverflow.Ellipsis) },
                supportingContent = {
                    Text(when (e.state) {
                        JobState.DONE -> stringResource(R.string.queue_printed_at, time)
                        JobState.CANCELLED -> stringResource(R.string.queue_removed_at, time)
                        else -> stringResource(R.string.queue_failed, e.error ?: "")
                    }, color = if (e.state == JobState.FAILED) MaterialTheme.colorScheme.error else Color.Unspecified)
                },
                trailingContent = {
                    Icon(when (e.state) { JobState.DONE -> Icons.Default.CheckCircle; JobState.FAILED -> Icons.Default.Error; else -> Icons.Default.RemoveCircleOutline }, null,
                        tint = if (e.state == JobState.FAILED) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.primary)
                },
            )
        }
    }
}

@Composable
private fun Thumb(bmp: Bitmap?) {
    val img = remember(bmp) { bmp?.asImageBitmap() }
    Box(Modifier.size(48.dp).background(Color.White).border(1.dp, Color(0xFFDDDDDD)), contentAlignment = Alignment.TopCenter) {
        img?.let { Image(it, null, Modifier.fillMaxWidth(), contentScale = ContentScale.FillWidth, alignment = Alignment.TopCenter) }
    }
}

/** Paper-like preview of exactly what will print. */
@Composable
private fun Preview(bmp: Bitmap?, modifier: Modifier = Modifier) {
    Box(modifier.fillMaxWidth().background(Color(0xFFE6E6E1)).padding(12.dp), contentAlignment = Alignment.TopCenter) {
        if (bmp == null) Text(stringResource(R.string.preview_empty), color = Color.Gray, modifier = Modifier.padding(32.dp))
        else Image(bmp.asImageBitmap(), null, Modifier.widthIn(max = 384.dp).fillMaxWidth().background(Color.White)
            .border(1.dp, Color(0xFFCCCCCC)), alignment = Alignment.TopCenter,   // a long print shows its start
            contentScale = ContentScale.FillWidth, filterQuality = FilterQuality.None)
    }
}

/** Renders [source] to rows off the main thread whenever its inputs change. */
@Composable
private fun rememberRows(vararg keys: Any?, source: suspend (Int) -> List<ByteArray>?): List<ByteArray>? {
    var rows by remember { mutableStateOf<List<ByteArray>?>(null) }
    LaunchedEffect(*keys) { rows = withContext(Dispatchers.Default) { source(Printers.width) } }
    return rows
}

/** Copies, time estimate and the Print button (the start point of the flying slip). */
@Composable
private fun PrintBar(lines: Int?, onPrint: (copies: Int) -> Unit) {
    val fly = LocalFly.current
    var copies by remember { mutableIntStateOf(1) }
    val debugSpeed by Printers.debugSpeed.collectAsState()   // re-estimate when the debug speed changes
    Row(Modifier.fillMaxWidth().padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
        IconButton({ if (copies > 1) copies-- }) { Icon(Icons.Default.Remove, stringResource(R.string.copies_fewer)) }
        Text("×$copies")
        IconButton({ copies++ }) { Icon(Icons.Default.Add, stringResource(R.string.copies_more)) }
        if (lines != null) Text(stringResource(R.string.print_estimate, eta(Printers.estimate(lines, copies, mmPerS = Protocol.speedFor(debugSpeed)))), style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant)
        Spacer(Modifier.weight(1f))
        Button({ onPrint(copies) }, enabled = lines != null,
            modifier = Modifier.onGloballyPositioned { fly.from = it.boundsInRoot().center }) {
            Icon(Icons.Default.Print, null); Spacer(Modifier.width(8.dp)); Text(stringResource(R.string.action_print))
        }
    }
}

private fun textRows(bmp: Bitmap, width: Int): List<ByteArray> {
    val (g, h) = Imaging.toGray(bmp, width, autoRotate = false)
    return Imaging.rows(g, width, h, Dither.THRESHOLD)
}

/** Photo (dithered, wide pictures turned to fit) or Document (PDF pages, sharp, never rotated). */
@Composable
private fun ImageTab(document: Boolean, pages: List<Bitmap>, setPages: (List<Bitmap>) -> Unit, print: (Job) -> Unit) {
    val ctx = LocalContext.current
    var error by remember { mutableStateOf<String?>(null) }
    val pick = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        uri?.let {
            Thread {
                runCatching {
                    when (val l = Sources.load(ctx, it, Printers.width)) {
                        is Sources.Loaded.Pages -> l.bitmaps
                        is Sources.Loaded.Text -> listOf(Imaging.textBitmap(l.text, Printers.width, 24f))
                    }
                }.onSuccess { b -> error = null; setPages(b) }.onFailure { e -> error = ctx.getString(R.string.image_cant_open, Lang.text(ctx, e)) }
            }.start()
        }
    }
    var dither by remember(document) { mutableStateOf(if (document) Dither.THRESHOLD else Dither.FLOYD) }
    var bright by remember { mutableFloatStateOf(0f) }
    var contrast by remember { mutableFloatStateOf(1f) }
    val rows = rememberRows(pages, dither, bright, contrast) { w ->
        pages.takeIf { it.isNotEmpty() }?.flatMap {
            val (g, h) = Imaging.toGray(it, w, autoRotate = !document, brightness = bright, contrast = contrast)
            Imaging.rows(g, w, h, dither)
        }
    }
    Column(Modifier.fillMaxSize()) {
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState())) {
            Row(Modifier.padding(16.dp, 8.dp), horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                if (document) OutlinedButton({ pick.launch(arrayOf("application/pdf", "text/plain", "image/*")) }) { Text(stringResource(R.string.image_pick_file)) }
                else OutlinedButton({ pick.launch(arrayOf("image/*")) }) { Text(stringResource(R.string.image_pick_photo)) }
                if (document && pages.isNotEmpty()) Text(pluralStringResource(R.plurals.pages, pages.size, pages.size), style = MaterialTheme.typography.bodySmall)
            }
            error?.let { Text(it, Modifier.padding(horizontal = 16.dp), color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
            Row(Modifier.padding(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                Dither.entries.forEach { FilterChip(dither == it, { dither = it }, { Text(stringResource(it.label)) }) }
            }
            if (!document) {
                LabeledSlider(stringResource(R.string.image_brightness), bright, -0.5f..0.5f) { bright = it }
                LabeledSlider(stringResource(R.string.image_contrast), contrast, 0.5f..2f) { contrast = it }
            }
            Preview(rows?.let { Imaging.preview(it, Printers.width) })
        }
        val title = if (document) stringResource(R.string.tool_document) + if (pages.size > 1) " (${pluralStringResource(R.plurals.pages, pages.size, pages.size)})" else ""
                    else stringResource(R.string.tool_photo)
        PrintBar(rows?.size) { n -> rows?.let { print(Job(title, it, Printers.width, copies = n)) } }
    }
}

@Composable
private fun LabeledSlider(label: String, v: Float, range: ClosedFloatingPointRange<Float>, set: (Float) -> Unit) {
    Row(Modifier.padding(horizontal = 16.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(label, Modifier.width(90.dp), style = MaterialTheme.typography.bodySmall)
        Slider(v, set, valueRange = range, modifier = Modifier.weight(1f))
    }
}

@Composable
private fun TextTab(text: String, setText: (String) -> Unit, print: (Job) -> Unit) {
    var size by remember { mutableFloatStateOf(28f) }
    var bold by remember { mutableStateOf(false) }
    val rows = rememberRows(text, size, bold) { w -> text.takeIf { it.isNotBlank() }?.let { textRows(Imaging.textBitmap(it, w, size, bold), w) } }
    Column(Modifier.fillMaxSize()) {
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState())) {
            OutlinedTextField(text, setText, Modifier.fillMaxWidth().padding(16.dp), label = { Text(stringResource(R.string.text_note)) }, minLines = 3)
            Row(Modifier.padding(horizontal = 16.dp), verticalAlignment = Alignment.CenterVertically) {
                FilterChip(bold, { bold = !bold }, { Text(stringResource(R.string.text_bold)) })
                Slider(size, { size = it }, valueRange = 18f..72f, modifier = Modifier.weight(1f).padding(start = 12.dp))
            }
            Preview(rows?.let { Imaging.preview(it, Printers.width) })
        }
        PrintBar(rows?.size) { n -> rows?.let { print(Job(text.lineSequence().first(), it, Printers.width, Protocol.MODE_TEXT, n)) } }
    }
}

@Composable
private fun ListTab(print: (Job) -> Unit) {
    val defaultTitle = stringResource(R.string.list_default_title)
    var title by remember { mutableStateOf(defaultTitle) }
    var items by remember { mutableStateOf("") }
    val rows = rememberRows(title, items) { w ->
        items.lines().filter { it.isNotBlank() }.takeIf { it.isNotEmpty() }?.let { textRows(Imaging.checklistBitmap(title, it, w), w) }
    }
    Column(Modifier.fillMaxSize()) {
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState())) {
            OutlinedTextField(title, { title = it }, Modifier.fillMaxWidth().padding(16.dp, 8.dp), label = { Text(stringResource(R.string.list_title)) }, singleLine = true)
            OutlinedTextField(items, { items = it }, Modifier.fillMaxWidth().padding(16.dp, 8.dp), label = { Text(stringResource(R.string.one_item_per_line)) }, minLines = 4)
            Preview(rows?.let { Imaging.preview(it, Printers.width) })
        }
        PrintBar(rows?.size) { n -> rows?.let { print(Job(title, it, Printers.width, Protocol.MODE_TEXT, n)) } }
    }
}

@Composable
private fun BannerTab(print: (Job) -> Unit) {
    val ctx = LocalContext.current
    var text by remember { mutableStateOf("") }
    val rows = rememberRows(text) { w -> text.takeIf { it.isNotBlank() }?.let { textRows(Imaging.bannerBitmap(it, w), w) } }
    Column(Modifier.fillMaxSize()) {
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState())) {
            OutlinedTextField(text, { text = it }, Modifier.fillMaxWidth().padding(16.dp), label = { Text(stringResource(R.string.banner_text)) }, singleLine = true)
            Preview(rows?.let { Imaging.preview(it, Printers.width) }, Modifier.heightIn(max = 600.dp))
        }
        PrintBar(rows?.size) { n -> rows?.let { print(Job(ctx.getString(R.string.job_banner, text), it, Printers.width, Protocol.MODE_TEXT, n)) } }
    }
}

/** Measurements (Ruler.kt): a gallery of thumbnails in two sections, measuring templates and drilling guides, then
 *  the chosen one's fields over an exact preview; back returns to the gallery. Everything typed is remembered in
 *  SharedPreferences `ruler`: `mm`, `rect_w`, `rect_h`, `measured_100mm` and one string per drilling field
 *  (`drill_<field>`, see [DRILL_FIELDS]). */
@Composable
private fun RulerTab(print: (Job) -> Unit) {
    var chosen by rememberSaveable { mutableStateOf<String?>(null) }
    val kind = chosen
    if (kind == null) MeasureGallery { chosen = it }
    else {
        BackHandler { chosen = null }
        MeasureEditor(kind, print)
    }
}

@StringRes
private fun measureName(kind: String) = when (kind) {
    "grid" -> R.string.ruler_kind_grid
    "rectangle" -> R.string.ruler_kind_rectangle
    "holes" -> R.string.ruler_kind_holes
    "rings" -> R.string.ruler_kind_rings
    "protractor" -> R.string.ruler_kind_protractor
    "hole" -> R.string.ruler_kind_hole
    "pair" -> R.string.ruler_kind_pair
    "row" -> R.string.ruler_kind_row
    "corners" -> R.string.ruler_kind_corners
    "circle" -> R.string.ruler_kind_circle
    "holegrid" -> R.string.ruler_kind_holegrid
    else -> R.string.ruler_kind_ruler
}

/** Gallery thumbnails of the measuring kinds, made once per run and printer width. */
private object MeasureThumbs {
    private val cache = HashMap<String, Bitmap>()
    @Synchronized fun get(kind: String, width: Int, dpi: Int): Bitmap =
        cache.getOrPut("$kind/$width/$dpi") { Imaging.preview(Ruler.thumbRows(kind, width, dpi), width) }
}

@Composable
private fun MeasureGallery(pick: (String) -> Unit) {
    val width = Printers.width
    val dpi = Printers.model().dpi
    LazyVerticalGrid(GridCells.Adaptive(150.dp), contentPadding = PaddingValues(16.dp, 4.dp, 16.dp, 16.dp),
        horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        for ((section, kinds) in Ruler.GALLERY) {
            item(key = "section/$section", span = { GridItemSpan(maxLineSpan) }) {
                Text(stringResource(if (section == "drill") R.string.measure_section_drill else R.string.measure_section_measure),
                    Modifier.padding(top = 8.dp), style = MaterialTheme.typography.titleSmall, color = MaterialTheme.colorScheme.primary)
            }
            items(kinds, key = { it }) { kind ->
                val thumb by produceState<Bitmap?>(null, kind, width, dpi) {
                    value = withContext(Dispatchers.Default) { MeasureThumbs.get(kind, width, dpi) }
                }
                val name = stringResource(measureName(kind))
                Card(onClick = { pick(kind) }, colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainerHigh)) {
                    Box(Modifier.fillMaxWidth().aspectRatio(1f).padding(8.dp).clip(MaterialTheme.shapes.small).background(Color.White),
                        contentAlignment = Alignment.Center) {
                        thumb?.let { Image(it.asImageBitmap(), name, Modifier.fillMaxSize().padding(6.dp), contentScale = ContentScale.Fit) }
                            ?: CircularProgressIndicator(Modifier.size(24.dp), strokeWidth = 2.dp)
                    }
                    Text(name, Modifier.padding(start = 12.dp, end = 12.dp, bottom = 10.dp), style = MaterialTheme.typography.titleSmall,
                        maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
            }
        }
    }
}

/** A drilling field: its key (SharedPreferences `drill_<key>`), label, whether it is a count, its range, a hint. */
private class DrillField(val key: String, @StringRes val label: Int, val lo: Double, val hi: Double,
                         val count: Boolean = false, @StringRes val hint: Int? = null)

private val DRILL_FIELDS = listOf(
    DrillField("d", R.string.drill_d, Ruler.MIN_D, Ruler.MAX_D, hint = R.string.drill_d_hint),
    DrillField("pair", R.string.drill_distance, 0.0, Ruler.MAX_MM.toDouble()),
    DrillField("count", R.string.drill_count, 2.0, 50.0, count = true, hint = R.string.drill_count_range),
    DrillField("pitch", R.string.drill_distance, 0.0, Ruler.MAX_MM.toDouble()),
    DrillField("across", R.string.drill_across, 0.0, Ruler.MAX_MM.toDouble()),
    DrillField("along", R.string.drill_along, 0.0, Ruler.MAX_MM.toDouble()),
    DrillField("pcd", R.string.drill_pcd, 1.0, Ruler.MAX_MM.toDouble(), hint = R.string.drill_pcd_hint),
    DrillField("bolts", R.string.drill_count, 2.0, 24.0, count = true, hint = R.string.drill_count_range),
    DrillField("cols", R.string.drill_cols, 1.0, 20.0, count = true, hint = R.string.drill_count_range),
    DrillField("rows", R.string.drill_rows, 1.0, 50.0, count = true, hint = R.string.drill_count_range),
    DrillField("step_x", R.string.drill_step_x, 0.0, Ruler.MAX_MM.toDouble()),
    DrillField("step_y", R.string.drill_step_y, 0.0, Ruler.MAX_MM.toDouble()),
    DrillField("centre", R.string.drill_centre, 0.0, Ruler.MAX_D, hint = R.string.drill_centre_hint),
    DrillField("edge", R.string.drill_edge, 0.0, Ruler.MAX_MM.toDouble(), hint = R.string.drill_edge_hint),
    DrillField("start", R.string.drill_start, 0.0, Ruler.MAX_MM.toDouble(), hint = R.string.drill_start_hint),
    DrillField("gauge_from", R.string.gauge_from, Ruler.MIN_D, Ruler.MAX_D),
    DrillField("gauge_to", R.string.gauge_to, Ruler.MIN_D, Ruler.MAX_D),
).associateBy { it.key }

/** Which drilling fields each kind shows, in order, and which ways of measuring it offers. */
private val KIND_FIELDS = mapOf(
    "holes" to listOf("gauge_from", "gauge_to"),
    "hole" to listOf("d", "edge", "start"),
    "pair" to listOf("d", "pair", "edge", "start"),
    "row" to listOf("d", "count", "pitch", "edge", "start"),
    "corners" to listOf("d", "centre", "across", "along"),
    "circle" to listOf("d", "centre", "pcd", "bolts"),
    "holegrid" to listOf("d", "cols", "rows", "step_x", "step_y"),
)
private val KIND_MODES = mapOf(
    "pair" to listOf("centres", "edges", "outside"),
    "row" to listOf("centres", "span", "outside", "edges"),
    "corners" to listOf("centres", "edges", "outside"),
)

private fun drillDefault(key: String): String {
    val d = Ruler.Drill()
    return when (key) {
        "count" -> d.count.toString(); "bolts" -> d.bolts.toString(); "cols" -> d.cols.toString(); "rows" -> d.rows.toString()
        else -> Ruler.mmText(when (key) {
            "d" -> d.d; "edge" -> d.edge; "start" -> d.start; "pair" -> d.pair; "pitch" -> d.pitch; "across" -> d.across
            "along" -> d.along; "centre" -> d.centre; "pcd" -> d.pcd; "step_x" -> d.stepX; "step_y" -> d.stepY
            "gauge_from" -> d.gaugeFrom; else -> d.gaugeTo
        })
    }
}

@Composable
private fun MeasureEditor(kind: String, print: (Job) -> Unit) {
    val ctx = LocalContext.current
    val prefs = remember { ctx.getSharedPreferences("ruler", Context.MODE_PRIVATE) }
    var length by remember { mutableStateOf(prefs.getInt("mm", Ruler.DEFAULT_MM).toString()) }
    fun mmField(key: String, default: Double) = Ruler.mmText(prefs.getFloat(key, default.toFloat()).toDouble())
    var rectW by remember { mutableStateOf(mmField("rect_w", Ruler.DEFAULT_RECT_W)) }
    var rectH by remember { mutableStateOf(mmField("rect_h", Ruler.DEFAULT_RECT_H)) }
    var measured by remember { mutableStateOf(prefs.getFloat("measured_100mm", Ruler.DEFAULT_MEASURED.toFloat()).toDouble().let {
        if (it == Ruler.DEFAULT_MEASURED) "" else "%.1f".format(java.util.Locale.ROOT, it) }) }
    val texts = remember { mutableStateMapOf<String, String>().apply {
        DRILL_FIELDS.keys.forEach { put(it, prefs.getString("drill_$it", null) ?: drillDefault(it)) }
    } }
    var mode by remember { mutableStateOf(prefs.getString("drill_mode", "centres") ?: "centres") }
    var turn by remember { mutableStateOf(prefs.getBoolean("drill_turn", false)) }
    val modes = KIND_MODES[kind].orEmpty()
    val kindMode = if (mode in modes) mode else "centres"

    val dpi = Printers.model().dpi
    val head = Math.floor(Ruler.headMm(Printers.width, dpi) * 10) / 10
    val mm = length.toIntOrNull()?.takeIf { it in Ruler.MIN_MM..Ruler.MAX_MM }
    val w = rectW.replace(',', '.').toDoubleOrNull()?.takeIf { it in Ruler.MIN_SIDE..head }
    val h = rectH.replace(',', '.').toDoubleOrNull()?.takeIf { it in Ruler.MIN_SIDE..Ruler.MAX_MM.toDouble() }
    val m100 = measured.replace(',', '.').toDoubleOrNull()
    val correction = if (measured.isBlank()) Ruler.DEFAULT_MEASURED else m100?.takeIf { it in Ruler.MIN_MEASURED..Ruler.MAX_MEASURED }
    /** A drilling field's value, or null when it isn't a number in its range. */
    fun value(key: String): Double? {
        val f = DRILL_FIELDS.getValue(key)
        val t = texts[key].orEmpty().replace(',', '.')
        val v = (if (f.count) t.toIntOrNull()?.toDouble() else t.toDoubleOrNull()) ?: return null
        return v.takeIf { it in f.lo..f.hi }
    }
    val shown = KIND_FIELDS[kind].orEmpty()
    val fieldsOk = shown.all { value(it) != null }
    fun num(key: String) = value(key) ?: drillDefault(key).toDouble()
    val drill = Ruler.Drill(d = num("d"), edge = num("edge"), start = num("start"), mode = kindMode, pair = num("pair"),
        count = num("count").toInt(), pitch = num("pitch"), across = num("across"), along = num("along"),
        centre = num("centre"), pcd = num("pcd"), bolts = num("bolts").toInt(), turn = turn, cols = num("cols").toInt(),
        rows = num("rows").toInt(), stepX = num("step_x"), stepY = num("step_y"), gaugeFrom = num("gauge_from"),
        gaugeTo = num("gauge_to"))
    val problem = if (kind in KIND_FIELDS && kind != "holes" && fieldsOk) Ruler.drillCheck(kind, drill, Printers.width, dpi) else null
    LaunchedEffect(mm, w, h, correction, texts.toMap(), mode, turn) {
        prefs.edit().apply {
            mm?.let { putInt("mm", it) }; w?.let { putFloat("rect_w", it.toFloat()) }; h?.let { putFloat("rect_h", it.toFloat()) }
            correction?.let { putFloat("measured_100mm", it.toFloat()) }
            texts.forEach { (k, v) -> if (value(k) != null) putString("drill_$k", v) }
            putString("drill_mode", mode); putBoolean("drill_turn", turn)
        }.apply()
    }
    val ready = correction != null && problem == null && fieldsOk && when (kind) {
        "ruler", "grid" -> mm != null; "rectangle" -> w != null && h != null; else -> true }
    val rows = rememberRows(kind, mm, w, h, correction, dpi, drill, ready) { width ->
        if (ready) Ruler.shapeRows(kind, width, dpi, mm ?: Ruler.DEFAULT_MM, w ?: Ruler.DEFAULT_RECT_W, h ?: Ruler.DEFAULT_RECT_H,
            correction ?: Ruler.DEFAULT_MEASURED, drill) else null
    }
    val help = stringResource(when (kind) {
        "grid" -> R.string.ruler_help_grid; "rectangle" -> R.string.ruler_help_rectangle; "holes" -> R.string.ruler_help_holes
        "rings" -> R.string.ruler_help_rings; "protractor" -> R.string.ruler_help_protractor; "hole" -> R.string.ruler_help_hole
        "pair" -> R.string.ruler_help_pair; "row" -> R.string.ruler_help_row; "corners" -> R.string.ruler_help_corners
        "circle" -> R.string.ruler_help_circle; "holegrid" -> R.string.ruler_help_holegrid; else -> R.string.ruler_help
    }, Ruler.mmText(head))
    val decimal = KeyboardOptions(keyboardType = KeyboardType.Decimal)
    val number = KeyboardOptions(keyboardType = KeyboardType.Number)

    @Composable
    fun DrillInput(key: String, modifier: Modifier) {
        val f = DRILL_FIELDS.getValue(key)
        OutlinedTextField(texts[key].orEmpty(), { texts[key] = it.take(6) }, modifier,
            label = { Text(stringResource(f.label)) }, suffix = if (f.count) null else ({ Text("mm") }), singleLine = true,
            isError = value(key) == null, keyboardOptions = if (f.count) number else decimal,
            supportingText = if (f.hint == null) null else ({
                Text(when (f.hint) {
                    R.string.drill_d_hint -> stringResource(f.hint, Ruler.mmText(f.lo), Ruler.mmText(f.hi))
                    R.string.drill_count_range -> stringResource(f.hint, f.lo.toInt(), f.hi.toInt())
                    else -> stringResource(f.hint)
                }, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }))
    }

    Column(Modifier.fillMaxSize()) {
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState())) {
            Text(stringResource(measureName(kind)), Modifier.padding(start = 16.dp, top = 4.dp), style = MaterialTheme.typography.titleMedium)
            if (modes.isNotEmpty()) Row(Modifier.horizontalScroll(rememberScrollState()).padding(horizontal = 16.dp, vertical = 4.dp),
                horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                modes.forEach { m ->
                    FilterChip(kindMode == m, { mode = m }, { Text(stringResource(when (m) {
                        "edges" -> R.string.drill_mode_edges; "outside" -> R.string.drill_mode_outside
                        "span" -> R.string.drill_mode_span; else -> R.string.drill_mode_centres })) })
                }
            }
            val inputs = mutableListOf<@Composable (Modifier) -> Unit>()
            when (kind) {
                "ruler", "grid" -> inputs.add { m -> OutlinedTextField(length, { length = it.filter(Char::isDigit).take(4) }, m,
                    label = { Text(stringResource(R.string.ruler_length)) }, suffix = { Text("mm") }, singleLine = true,
                    isError = mm == null, keyboardOptions = number,
                    supportingText = { Text(stringResource(R.string.ruler_length_range, Ruler.MIN_MM, Ruler.MAX_MM)) }) }
                "rectangle" -> {
                    inputs.add { m -> OutlinedTextField(rectW, { rectW = it.take(6) }, m,
                        label = { Text(stringResource(R.string.ruler_rect_w)) }, suffix = { Text("mm") }, singleLine = true,
                        isError = w == null, keyboardOptions = decimal,
                        supportingText = { Text(stringResource(R.string.ruler_rect_range, Ruler.mmText(Ruler.MIN_SIDE), Ruler.mmText(head))) }) }
                    inputs.add { m -> OutlinedTextField(rectH, { rectH = it.take(6) }, m,
                        label = { Text(stringResource(R.string.ruler_rect_h)) }, suffix = { Text("mm") }, singleLine = true,
                        isError = h == null, keyboardOptions = decimal,
                        supportingText = { Text(stringResource(R.string.ruler_rect_range, Ruler.mmText(Ruler.MIN_SIDE), Ruler.MAX_MM.toString())) }) }
                }
                else -> shown.forEach { key -> inputs.add { m -> DrillInput(key, m) } }
            }
            inputs.add { m -> OutlinedTextField(measured, { measured = it.take(6) }, m,
                label = { Text(stringResource(R.string.ruler_measured)) }, suffix = { Text("mm") }, singleLine = true,
                placeholder = { Text("100.0") }, isError = correction == null, keyboardOptions = decimal,
                supportingText = { Text(stringResource(R.string.ruler_measured_hint)) }) }
            inputs.chunked(2).forEach { pair ->
                Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 2.dp), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    pair.forEach { it(Modifier.weight(1f)) }
                    if (pair.size == 1) Spacer(Modifier.weight(1f))
                }
            }
            if (kind == "circle") Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp), verticalAlignment = Alignment.CenterVertically) {
                Text(stringResource(R.string.drill_turn), Modifier.weight(1f))
                Switch(turn, { turn = it })
            }
            problem?.let {
                Text(when (it.code) {
                    "overlap" -> stringResource(R.string.drill_overlap)
                    "wide" -> stringResource(R.string.drill_wide, Ruler.mmText(it.need), Ruler.mmText(it.head))
                    else -> stringResource(R.string.drill_long, Ruler.MAX_MM)
                }, Modifier.padding(horizontal = 16.dp, vertical = 4.dp), color = MaterialTheme.colorScheme.error,
                    style = MaterialTheme.typography.bodySmall)
            }
            Text(help, Modifier.padding(horizontal = 16.dp), style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
            Preview(rows?.let { Imaging.preview(it, Printers.width) }, Modifier.heightIn(max = 600.dp))
        }
        PrintBar(rows?.size) { n ->
            rows?.let {
                val dr = drill.clamped()
                val name = when (kind) {
                    "grid" -> ctx.getString(R.string.job_grid, mm ?: 0)
                    "rectangle" -> ctx.getString(R.string.job_rectangle, Ruler.mmText(w ?: 0.0), Ruler.mmText(h ?: 0.0))
                    "holes" -> ctx.getString(R.string.job_holes)
                    "rings" -> ctx.getString(R.string.job_rings)
                    "protractor" -> ctx.getString(R.string.job_protractor)
                    "hole" -> ctx.getString(R.string.job_hole, Ruler.mmText(dr.d))
                    "pair" -> ctx.getString(R.string.job_pair, Ruler.mmText(Ruler.spacing(dr.pair, kindMode, dr.d, 2)))
                    "row" -> ctx.getString(R.string.job_row, dr.count, Ruler.mmText(Ruler.spacing(dr.pitch, kindMode, dr.d, dr.count)))
                    "corners" -> ctx.getString(R.string.job_corners, Ruler.mmText(Ruler.spacing(dr.across, kindMode, dr.d, 2)),
                        Ruler.mmText(Ruler.spacing(dr.along, kindMode, dr.d, 2)))
                    "circle" -> ctx.getString(R.string.job_circle, dr.bolts, Ruler.mmText(dr.pcd))
                    "holegrid" -> ctx.getString(R.string.job_holegrid, dr.cols, dr.rows)
                    else -> ctx.getString(R.string.job_ruler, mm ?: 0)
                }
                print(Job(name, it, Printers.width, Protocol.MODE_TEXT, n))
            }
        }
    }
}

/** QR codes and barcodes: the kind, its fields and all texts come from codes.json ([Codes]). [print] gets the job and
 *  whether to keep it in the history. What you type is remembered, except passwords and secret keys. */
@Composable
private fun CodeTab(print: (Job, Boolean) -> Unit) {
    val ctx = LocalContext.current
    val lang = remember { Lang.code(ctx) }
    val prefs = remember { ctx.getSharedPreferences("codes", Context.MODE_PRIVATE) }
    var group by remember { mutableStateOf(prefs.getString("group", "qr").takeIf { it == "bar" } ?: "qr") }
    val kinds = remember(group) { Codes.kinds(group) }
    val chosen = remember { mutableStateMapOf("qr" to prefs.getString("kind_qr", null).orEmpty(), "bar" to prefs.getString("kind_bar", null).orEmpty()) }
    val kind = kinds.firstOrNull { it.id == chosen[group] } ?: kinds[0]
    val sizes = remember { mutableStateMapOf("qr" to (prefs.getString("size_qr", null) ?: "medium"), "bar" to (prefs.getString("size_bar", null) ?: "large")) }
    val size = sizes.getValue(group)
    var level by remember { mutableStateOf(prefs.getString("level", null)?.takeIf { it in Codes.LEVELS } ?: "M") }
    var details by remember { mutableStateOf(prefs.getBoolean("details", true)) }
    var turn by remember { mutableStateOf(prefs.getBoolean("turn", false)) }
    var caption by remember { mutableStateOf("") }
    val typed = remember {            // "kind/field" -> text
        mutableStateMapOf<String, String>().apply {
            runCatching { JSONObject(prefs.getString("values", "{}")!!).let { o -> o.keys().forEach { put(it, o.getString(it)) } } }
        }
    }
    val values = kind.fields.associate { it.key to typed["${kind.id}/${it.key}"].orEmpty() }
    LaunchedEffect(group, kind, size, level, details, turn, typed.toMap()) {
        val secret = (Codes.kinds()).flatMap { k -> k.fields.filter { it.type == "secret" }.map { "${k.id}/${it.key}" } }.toSet()
        prefs.edit().putString("group", group).putString("kind_$group", kind.id).putString("size_$group", size).putString("level", level)
            .putBoolean("details", details).putBoolean("turn", turn)
            .putString("values", JSONObject(typed.toMap().filter { (k, v) -> v.isNotEmpty() && k !in secret }).toString()).apply()
    }
    var error by remember { mutableStateOf<Codes.CodeError?>(null) }
    var note by remember { mutableStateOf<String?>(null) }
    val rows = rememberRows(kind, values, size, level, details, turn, caption) { w ->
        try {
            val code = CodeArt.make(kind.id, values, w, size, level, caption, turn, details && group == "qr", lang)
            error = null
            note = code.note(Printers.model().dpi, lang)
            textRows(code.bitmap, w)
        } catch (e: Codes.CodeError) { error = e; note = null; null }
    }
    val chips = Modifier.horizontalScroll(rememberScrollState()).padding(horizontal = 16.dp)
    val gap = Arrangement.spacedBy(6.dp)
    Column(Modifier.fillMaxSize()) {
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState())) {
            SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth().padding(16.dp, 8.dp)) {
                listOf("qr" to R.string.code_qr, "bar" to R.string.code_barcode).forEachIndexed { i, (g, label) ->
                    SegmentedButton(group == g, { group = g }, SegmentedButtonDefaults.itemShape(i, 2)) { Text(stringResource(label)) }
                }
            }
            val list = rememberLazyListState()
            LaunchedEffect(group) { list.scrollToItem(kinds.indexOf(kind).coerceAtLeast(0)) }
            LazyRow(state = list, contentPadding = PaddingValues(horizontal = 16.dp), horizontalArrangement = gap) {
                items(kinds, key = { it.id }) { k -> FilterChip(kind == k, { chosen[group] = k.id }, { Text(k.name[lang]) }) }
            }
            Text(kind.help[lang], Modifier.padding(16.dp, 4.dp), style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
            for (f in kind.fields.filter { it.shown(values) }) key(kind.id, f.key) {
                CodeField(f, values.getValue(f.key), lang) { typed["${kind.id}/${f.key}"] = it }
            }
            OutlinedTextField(caption, { caption = it }, Modifier.fillMaxWidth().padding(16.dp, 4.dp),
                label = { Text(Codes.text("caption", lang)) })
            if (group == "qr") SwitchRow(Codes.text("details", lang), details) { details = it }
            else if (!kind.square) SwitchRow(Codes.text("turn", lang), turn) { turn = it }
            Row(chips, gap, Alignment.CenterVertically) {
                Text(Codes.text("size", lang), style = MaterialTheme.typography.labelLarge)
                Codes.SIZES.forEach { s -> FilterChip(size == s, { sizes[group] = s }, { Text(Codes.text(s, lang)) }) }
            }
            if (group == "qr" && kind.id != "sepa") Row(chips, gap, Alignment.CenterVertically) {
                Text(Codes.text("level", lang), style = MaterialTheme.typography.labelLarge)
                Codes.LEVELS.zip(listOf(7, 15, 25, 30)).forEach { (l, share) -> FilterChip(level == l, { level = l }, { Text("$share %") }) }
            }
            // Fields still empty are not an error to shout about.
            (error?.text(lang) ?: note)?.let {
                val calm = error?.key in setOf("need", "need_name")
                Text(it, Modifier.padding(16.dp, 4.dp), style = MaterialTheme.typography.bodySmall,
                    color = if (calm) MaterialTheme.colorScheme.onSurfaceVariant else MaterialTheme.colorScheme.error)
            }
            Preview(rows?.let { Imaging.preview(it, Printers.width) }, Modifier.heightIn(max = 600.dp))
        }
        // A two-step login key stays out of the history: its picture would hold the key.
        PrintBar(rows?.size) { n -> rows?.let { print(Job(kind.name[lang], it, Printers.width, Protocol.MODE_TEXT, n), kind.id != "otp") } }
    }
}

@Composable
private fun SwitchRow(label: String, on: Boolean, set: (Boolean) -> Unit) {
    Row(Modifier.fillMaxWidth().toggleable(on, role = Role.Switch, onValueChange = set).padding(16.dp, 4.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(label, Modifier.weight(1f))
        Switch(on, null)
    }
}

/** One field of a code, with the keyboard its type needs. */
@Composable
private fun CodeField(f: Codes.Field, value: String, lang: String, set: (String) -> Unit) {
    val ctx = LocalContext.current
    val label = f.label[lang]
    val wide = Modifier.fillMaxWidth().padding(16.dp, 4.dp)
    val hint: (@Composable () -> Unit)? = f.hint?.let { { Text(it[lang]) } }
    when (f.type) {
        "check" -> SwitchRow(label, value == "yes") { set(if (it) "yes" else "") }
        "choice" -> Row(Modifier.horizontalScroll(rememberScrollState()).padding(horizontal = 16.dp), Arrangement.spacedBy(6.dp), Alignment.CenterVertically) {
            Text(label, style = MaterialTheme.typography.labelLarge)
            f.choices.forEachIndexed { i, (id, name) -> FilterChip(value == id || value.isEmpty() && i == 0, { set(id) }, { Text(name[lang]) }) }
        }
        "date" -> OutlinedTextField(value, set, wide, label = { Text(label) }, placeholder = hint, singleLine = true,
            trailingIcon = { IconButton({ pickDateTime(ctx, value, set) }) { Icon(Icons.Default.DateRange, stringResource(R.string.code_pick_date)) } })
        else -> OutlinedTextField(value, set, wide, label = { Text(label) }, placeholder = hint, singleLine = f.type != "lines",
            keyboardOptions = when (f.type) {
                "digits" -> KeyboardOptions(keyboardType = KeyboardType.Number)
                "number" -> KeyboardOptions(keyboardType = KeyboardType.Decimal)
                "phone" -> KeyboardOptions(keyboardType = KeyboardType.Phone)
                "email" -> KeyboardOptions(keyboardType = KeyboardType.Email)
                "url" -> KeyboardOptions(keyboardType = KeyboardType.Uri)
                "secret" -> KeyboardOptions(keyboardType = KeyboardType.Password)     // shown, but the keyboard doesn't learn it
                else -> KeyboardOptions.Default
            })
    }
}

/** The system's date and then time dialogs; gives "2027-03-20 19:30". */
private fun pickDateTime(ctx: Context, value: String, set: (String) -> Unit) {
    val old = runCatching { LocalDateTime.parse(value.replace(' ', 'T')) }.getOrNull() ?: LocalDateTime.now().plusHours(1).withMinute(0)
    DatePickerDialog(ctx, { _, y, m, d ->
        val day = "%04d-%02d-%02d".format(Locale.ROOT, y, m + 1, d)
        set(day)
        TimePickerDialog(ctx, { _, h, min -> set(day + " %02d:%02d".format(Locale.ROOT, h, min)) }, old.hour, old.minute, android.text.format.DateFormat.is24HourFormat(ctx)).show()
    }, old.year, old.monthValue - 1, old.dayOfMonth).show()
}

/** One product row in the receipt editor, as typed. */
private data class ItemRow(val name: String = "", val qty: String = "1", val price: String = "")

@Composable
private fun ReceiptTab(print: (Job) -> Unit) {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    val prefs = remember { ctx.getSharedPreferences("receipt", Context.MODE_PRIVATE) }
    var business by remember { mutableStateOf(prefs.getString("business", "").orEmpty()) }
    var address by remember { mutableStateOf(prefs.getString("address", "").orEmpty()) }
    var url by remember { mutableStateOf(prefs.getString("url", "").orEmpty()) }
    var footer by remember { mutableStateOf(prefs.getString("footer", DEFAULT_FOOTER) ?: DEFAULT_FOOTER) }
    var showBusiness by remember { mutableStateOf(business.isBlank()) }
    val items = remember {
        mutableStateListOf<ItemRow>().apply {
            runCatching {
                val a = JSONArray(prefs.getString("items", "[]"))
                for (i in 0 until a.length()) a.getJSONArray(i).let { add(ItemRow(it.getString(0), it.getString(1), it.getString(2))) }
            }
            if (isEmpty()) add(ItemRow())
        }
    }
    val list = items.toList()
    fun build() = Receipt.fromRows(business, address, url, footer, list.map { Triple(it.name, it.qty, it.price) })
    val built = remember(business, address, url, footer, list) { runCatching { build() } }

    LaunchedEffect(business, address, url, footer, list) {
        val a = JSONArray()
        list.forEach { a.put(JSONArray(listOf(it.name, it.qty, it.price))) }
        prefs.edit().putString("business", business).putString("address", address).putString("url", url)
            .putString("footer", footer).putString("items", a.toString()).apply()
    }
    val rows = rememberRows(built) { w -> built.getOrNull()?.let { textRows(ReceiptArt.bitmap(it, w), w) } }

    Column(Modifier.fillMaxSize()) {
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState())) {
            TextButton({ showBusiness = !showBusiness }, Modifier.padding(horizontal = 8.dp)) {
                Text(if (business.isBlank()) stringResource(R.string.receipt_business_details) else business, Modifier.weight(1f, fill = false))
                Icon(if (showBusiness) Icons.Default.ExpandLess else Icons.Default.ExpandMore, null)
            }
            if (showBusiness) {
                OutlinedTextField(business, { business = it }, Modifier.fillMaxWidth().padding(16.dp, 2.dp), label = { Text(stringResource(R.string.receipt_business_name)) }, singleLine = true)
                OutlinedTextField(address, { address = it }, Modifier.fillMaxWidth().padding(16.dp, 2.dp), label = { Text(stringResource(R.string.receipt_address)) }, singleLine = true)
                OutlinedTextField(url, { url = it }, Modifier.fillMaxWidth().padding(16.dp, 2.dp), label = { Text(stringResource(R.string.receipt_website)) }, singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri))
                OutlinedTextField(footer, { footer = it }, Modifier.fillMaxWidth().padding(16.dp, 2.dp), label = { Text(stringResource(R.string.receipt_footer)) }, singleLine = true)
            }
            Text(stringResource(R.string.receipt_products), Modifier.padding(16.dp, 8.dp, 16.dp, 0.dp), style = MaterialTheme.typography.labelLarge)
            items.forEachIndexed { i, it ->
                Column(Modifier.padding(16.dp, 4.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        OutlinedTextField(it.name, { v -> items[i] = it.copy(name = v) }, Modifier.weight(1f),
                            label = { Text(stringResource(R.string.receipt_product_n, i + 1)) }, singleLine = true)
                        IconButton({ items.removeAt(i); if (items.isEmpty()) items.add(ItemRow()) }) { Icon(Icons.Default.Close, stringResource(R.string.receipt_remove)) }
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(end = 48.dp)) {
                        OutlinedTextField(it.qty, { v -> items[i] = it.copy(qty = v) }, Modifier.weight(1f), label = { Text(stringResource(R.string.receipt_qty)) },
                            singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal))
                        OutlinedTextField(it.price, { v -> items[i] = it.copy(price = v) }, Modifier.weight(2f), label = { Text(stringResource(R.string.receipt_price)) },
                            prefix = { Text("$") }, singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number))
                    }
                }
            }
            Row(Modifier.fillMaxWidth().padding(horizontal = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                TextButton({ items.add(ItemRow()) }) { Icon(Icons.Default.Add, null); Spacer(Modifier.width(4.dp)); Text(stringResource(R.string.receipt_add)) }
                Spacer(Modifier.weight(1f))
                built.getOrNull()?.let {
                    Text(stringResource(R.string.receipt_total, Clp.format(it.total)), Modifier.padding(end = 8.dp), style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold)
                }
            }
            built.exceptionOrNull()?.let {
                Text(Lang.text(ctx, it, R.string.receipt_cant), Modifier.padding(16.dp, 0.dp), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
            }
            Preview(rows?.let { Imaging.preview(it, Printers.width) })
        }
        PrintBar(rows?.size) { n ->
            // Rebuilt at print time so the date, time and receipt number are the moment it prints.
            scope.launch {
                val job = withContext(Dispatchers.Default) {
                    runCatching { build() }.getOrNull()?.let {
                        Job(ctx.getString(R.string.job_receipt, Clp.format(it.total)), textRows(ReceiptArt.bitmap(it, Printers.width), Printers.width), Printers.width, Protocol.MODE_TEXT, n)
                    }
                }
                job?.let(print)
            }
        }
    }
}

/** Templates: a gallery (search, category chips, thumbnails, "your own SVG"), then the chosen one's text boxes over
 *  an exact preview. Back from the editor returns to the gallery as you left it. */
@Composable
private fun TemplatesTab(print: (Job, String) -> Unit) {
    val ctx = LocalContext.current
    val lang = Lang.code(ctx)
    val scope = rememberCoroutineScope()
    var all by remember { mutableStateOf(TemplateArt.ready(lang)) }      // null while the SVGs are being read
    LaunchedEffect(lang) { all = withContext(Dispatchers.IO) { TemplateArt.all(lang) } }
    var chosenId by rememberSaveable { mutableStateOf<String?>(null) }
    // The gallery's state lives here so it is still there after visiting the editor.
    var category by rememberSaveable { mutableStateOf("all") }
    var query by rememberSaveable { mutableStateOf("") }
    var searched by rememberSaveable { mutableStateOf("") }
    var found by remember { mutableStateOf<Results?>(null) }
    val grid = rememberLazyGridState()
    val typed = query.trim()
    LaunchedEffect(typed, all) {      // a new letter cancels the search before it
        val items = all ?: return@LaunchedEffect
        found = if (typed.isEmpty()) null else {
            delay(150)
            Results(typed, TemplateSearch.search(ctx, lang, items, typed))
        }
        if (searched != typed) { searched = typed; grid.requestScrollToItem(0) }
    }
    val chosen = all?.firstOrNull { it.id == chosenId }
    if (chosen == null) {
        BackHandler(query.isNotEmpty()) { query = "" }
        // After a rotation the same search runs again: blank cards meanwhile, not the whole gallery (it would lose your place).
        val again = typed.isNotEmpty() && found == null && searched == typed
        TemplateGallery(all.takeUnless { again }, grid, category, { category = it; grid.requestScrollToItem(0) }, query, { query = it },
            found.takeIf { typed.isNotEmpty() }, pick = { chosenId = it.id },
            imported = { t -> all = withContext(Dispatchers.IO) { TemplateArt.all(lang) }; chosenId = t.id })
    } else {
        BackHandler { chosenId = null }
        TemplateEditor(chosen, print, removed = {
            scope.launch {
                all = withContext(Dispatchers.IO) { TemplateArt.delete(chosen); TemplateArt.all(lang) }
                chosenId = null
            }
        })
    }
}

/** The last templates printed, newest first (SharedPreferences "recent_templates"). */
private object RecentTemplates {
    private const val MOST = 12
    private fun prefs(ctx: Context) = ctx.getSharedPreferences("recent_templates", Context.MODE_PRIVATE)
    fun ids(ctx: Context): List<String> = prefs(ctx).getString("ids", "")!!.split('\n').filter { it.isNotEmpty() }
    fun add(ctx: Context, id: String) {
        prefs(ctx).edit().putString("ids", (listOf(id) + (ids(ctx) - id)).take(MOST).joinToString("\n")).apply()
    }
}

/** What a search found: [hits] has the templates with the typed words first, then the similar ones. */
private class Results(val query: String, hits: List<Search.Hit>) {
    val exact = hits.filter { !it.similar }.map { it.template }
    val similar = hits.filter { it.similar }.map { it.template }
}

/** One search at a time, off the main thread. The index and the word vectors are made on the first one. */
private object TemplateSearch {
    private val worker = Dispatchers.Default.limitedParallelism(1)
    private var made: Triple<String, List<Templates.Template>, Search.Index>? = null

    suspend fun search(ctx: Context, lang: String, items: List<Templates.Template>, query: String): List<Search.Hit> = withContext(worker) {
        val index = made?.takeIf { it.first == lang && it.second == items }?.third
            ?: Search.Index(items, TemplateArt.vectors) { ctx.getString(categoryRes(it)) }.also { made = Triple(lang, items, it) }
        index.search(query)
    }
}

/** Gallery thumbnails. They take a few milliseconds each, so the latest ones are kept, up to 1/16 of the app's memory. */
private object Thumbs {
    private val cache = object : LruCache<String, Bitmap>((Runtime.getRuntime().maxMemory() / 16).coerceAtMost(12L shl 20).toInt()) {
        override fun sizeOf(key: String, value: Bitmap) = value.allocationByteCount
    }
    /** Two at a time: the ones scrolled past are cancelled while they wait, before any drawing. */
    private val worker = Dispatchers.Default.limitedParallelism(2)

    private fun key(t: Templates.Template) = "${t.category}/${t.id}/${t.svg.hashCode()}/" + t.fields.joinToString("|") { it.default }
    fun ready(t: Templates.Template): Bitmap? = cache.get(key(t))
    suspend fun get(t: Templates.Template): Bitmap? = ready(t) ?: withContext(worker) {
        runCatching {
            val full = TemplateArt.render(t, null, 240)
            // Black on white needs no alpha: half the memory.
            (full.copy(Bitmap.Config.RGB_565, false) ?: full).also { if (it !== full) full.recycle() }
        }.getOrNull()?.also { cache.put(key(t), it) }
    }
}

@Composable
private fun TemplateGallery(
    all: List<Templates.Template>?, grid: LazyGridState, category: String, setCategory: (String) -> Unit,
    query: String, setQuery: (String) -> Unit, found: Results?,
    pick: (Templates.Template) -> Unit, imported: suspend (Templates.Template) -> Unit,
) {
    val ctx = LocalContext.current
    var error by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    val open = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        uri?.let {
            scope.launch {
                runCatching { withContext(Dispatchers.IO) { TemplateArt.import(ctx, it) } }
                    .onSuccess { t -> error = null; imported(t) }
                    .onFailure { e -> error = ctx.getString(R.string.templates_cant_use, Lang.text(ctx, e)) }
            }
        }
    }
    // In-season templates (Christmas in November and December, ...) and their chip come first.
    val today = remember { java.time.LocalDate.now() }
    val items = all.orEmpty()
    val ordered = remember(items, today) { Templates.galleryOrder(items, today.monthValue, today.dayOfMonth) }
    val recent = remember(items) { items.associateBy { it.id }.let { byId -> RecentTemplates.ids(ctx).mapNotNull(byId::get) } }
    val cats = remember(items, today, recent) {
        listOf("all") + (if (recent.isEmpty()) emptyList() else listOf("recent")) +
            Templates.categoryOrder(items, today.monthValue, today.dayOfMonth)
    }
    val current = if (all == null || category in cats) category else "all"
    val shown = remember(ordered, recent, current) {
        when (current) {
            "all" -> ordered
            "recent" -> recent
            else -> ordered.filter { current in it.categories }
        }
    }
    val searching = query.isNotBlank()
    Column(Modifier.fillMaxSize()) {
        SearchField(query, setQuery)
        if (!searching) LazyRow(contentPadding = PaddingValues(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            items(cats, key = { it }) { key -> FilterChip(current == key, { setCategory(key) }, { Text(stringResource(categoryRes(key))) }) }
        }
        error?.let { Text(it, Modifier.padding(horizontal = 16.dp), color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
        if (all == null) {
            GalleryPlaceholder()
            return@Column
        }
        LazyVerticalGrid(GridCells.Adaptive(150.dp), state = grid, contentPadding = PaddingValues(16.dp),
            horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            fun cells(list: List<Templates.Template>) =
                items(list, key = { it.category + "/" + it.id }, contentType = { "template" }) { t -> TemplateCard(t, pick) }
            // Until the first results are in, the gallery stays as it was.
            if (searching && found != null) {
                if (found.exact.isEmpty() && found.similar.isEmpty())
                    item(key = "none", span = { GridItemSpan(maxLineSpan) }, contentType = "none") { NothingFound(found.query) { setQuery("") } }
                cells(found.exact)
                if (found.similar.isNotEmpty()) item(key = "similar", span = { GridItemSpan(maxLineSpan) }, contentType = "heading") {
                    Column(Modifier.padding(top = if (found.exact.isEmpty()) 0.dp else 8.dp)) {
                        Text(stringResource(R.string.templates_similar), Modifier.semantics { heading() }, style = MaterialTheme.typography.titleMedium)
                        if (found.exact.isEmpty()) Text(stringResource(R.string.templates_only_similar, found.query),
                            style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
                cells(found.similar)
                return@LazyVerticalGrid
            }
            cells(shown)
            if (current == "all" || current == "mine") item(key = "add", contentType = "add") {
                OutlinedCard(onClick = { open.launch(arrayOf("image/svg+xml")) }) {
                    Column(Modifier.fillMaxWidth().aspectRatio(0.86f).padding(12.dp), verticalArrangement = Arrangement.Center,
                        horizontalAlignment = Alignment.CenterHorizontally) {
                        Icon(Icons.Default.Add, null, tint = MaterialTheme.colorScheme.primary)
                        Text(stringResource(R.string.templates_own_svg), style = MaterialTheme.typography.titleSmall, modifier = Modifier.padding(top = 8.dp))
                        Text(stringResource(R.string.templates_own_svg_hint), style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant, textAlign = TextAlign.Center)
                    }
                }
            }
        }
    }
}

/** Finds templates by their words and by meaning, over the whole collection. */
@Composable
private fun SearchField(query: String, setQuery: (String) -> Unit) {
    val keyboard = LocalSoftwareKeyboardController.current
    val label = stringResource(R.string.templates_search)
    TextField(
        query, setQuery,
        Modifier.fillMaxWidth().padding(start = 16.dp, end = 16.dp, bottom = 8.dp).semantics { contentDescription = label },
        placeholder = { Text(stringResource(R.string.templates_search_hint), maxLines = 1, overflow = TextOverflow.Ellipsis) },
        leadingIcon = { Icon(Icons.Default.Search, null) },
        trailingIcon = if (query.isEmpty()) null else ({
            IconButton({ setQuery("") }) { Icon(Icons.Default.Close, stringResource(R.string.templates_search_clear)) }
        }),
        singleLine = true, shape = CircleShape,
        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
        // Only hide it: without focus here, a hardware keyboard's Enter would go on to press the back arrow.
        keyboardActions = KeyboardActions(onSearch = { keyboard?.hide() }),
        colors = TextFieldDefaults.colors(
            focusedContainerColor = MaterialTheme.colorScheme.surfaceContainerHigh, unfocusedContainerColor = MaterialTheme.colorScheme.surfaceContainerHigh,
            focusedIndicatorColor = Color.Transparent, unfocusedIndicatorColor = Color.Transparent,
        ),
    )
}

@Composable
private fun TemplateCard(t: Templates.Template, pick: (Templates.Template) -> Unit) {
    var thumb by remember(t) { mutableStateOf(Thumbs.ready(t)?.asImageBitmap()) }
    LaunchedEffect(t) { if (thumb == null) thumb = Thumbs.get(t)?.asImageBitmap() }
    Card(onClick = { pick(t) }, colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainerHigh)) {
        // Blank paper until the thumbnail is drawn: nothing moving, nothing to animate.
        Box(Modifier.fillMaxWidth().aspectRatio(1f).padding(8.dp).clip(MaterialTheme.shapes.small).background(Color.White)) {
            thumb?.let { Image(it, t.name, Modifier.fillMaxSize().padding(6.dp), contentScale = ContentScale.Fit) }
        }
        Text(t.name, Modifier.padding(start = 12.dp, end = 12.dp, bottom = 10.dp), style = MaterialTheme.typography.titleSmall,
            maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
}

/** Empty cards shaped like the gallery's while the templates are read for the first time. */
@Composable
private fun GalleryPlaceholder() {
    val loading = stringResource(R.string.templates_loading)
    LazyVerticalGrid(GridCells.Adaptive(150.dp), Modifier.semantics { contentDescription = loading }, contentPadding = PaddingValues(16.dp),
        horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(12.dp), userScrollEnabled = false) {
        items(8) {
            Box(Modifier.fillMaxWidth().aspectRatio(0.86f).clip(MaterialTheme.shapes.medium).background(MaterialTheme.colorScheme.surfaceContainerHigh))
        }
    }
}

@Composable
private fun NothingFound(query: String, clear: () -> Unit) {
    Column(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 32.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        Text(stringResource(R.string.templates_none, query), Modifier.semantics { liveRegion = LiveRegionMode.Polite },
            style = MaterialTheme.typography.titleMedium, textAlign = TextAlign.Center)
        Text(stringResource(R.string.templates_none_hint), Modifier.padding(top = 4.dp, bottom = 16.dp), textAlign = TextAlign.Center,
            style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        FilledTonalButton(clear) { Text(stringResource(R.string.templates_search_clear)) }
    }
}

@StringRes
private fun categoryRes(key: String) = when (key) {
    "all" -> R.string.templates_all
    "recent" -> R.string.templates_recent
    "love" -> R.string.category_love
    "frames" -> R.string.category_frames
    "lists" -> R.string.category_lists
    "notes" -> R.string.category_notes
    "party" -> R.string.category_party
    "food" -> R.string.category_food
    "labels" -> R.string.category_labels
    "journal" -> R.string.category_journal
    "coupons" -> R.string.category_coupons
    "games" -> R.string.category_games
    "seals" -> R.string.category_seals
    "stamps" -> R.string.category_stamps
    "christmas" -> R.string.category_christmas
    "holidays" -> R.string.category_holidays
    else -> R.string.category_mine
}

@Composable
private fun TemplateEditor(t: Templates.Template, print: (Job, String) -> Unit, removed: () -> Unit) {
    val ctx = LocalContext.current
    val prefs = remember { ctx.getSharedPreferences("templates", Context.MODE_PRIVATE) }
    // What you typed is kept per template (SharedPreferences "templates": id -> JSON of box -> text).
    val values = remember(t.id) {
        mutableStateMapOf<String, String>().apply {
            putAll(t.defaults())
            runCatching { JSONObject(prefs.getString(t.id, "{}")!!).let { o -> o.keys().forEach { k -> if (k in this) put(k, o.getString(k)) } } }
        }
    }
    // Only what differs from the example text is kept, so untouched boxes follow the app's language.
    fun save() = prefs.edit().putString(t.id, JSONObject(values.toMap().filter { (k, v) -> v != t.defaults()[k] }).toString()).apply()
    var error by remember(t.id) { mutableStateOf<String?>(null) }
    val snapshot = values.toMap()
    val rows = rememberRows(t.id, snapshot) { w ->
        runCatching { textRows(TemplateArt.render(t, snapshot, w), w) }
            .onSuccess { error = null }.onFailure { error = ctx.getString(R.string.templates_cant_draw, Lang.text(ctx, it)) }.getOrNull()
    }
    Column(Modifier.fillMaxSize()) {
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState())) {
            Text(t.name, Modifier.padding(start = 16.dp, top = 4.dp), style = MaterialTheme.typography.titleMedium)
            for (f in t.fields) {
                OutlinedTextField(values[f.key] ?: "", { values[f.key] = it; save() },
                    Modifier.fillMaxWidth().padding(16.dp, 4.dp), label = { Text(f.label) }, singleLine = !f.multiline,
                    minLines = if (f.list != "none") 3 else 1,
                    supportingText = if (f.list != "none") ({ Text(stringResource(R.string.one_item_per_line)) }) else null)
            }
            Row(Modifier.padding(horizontal = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                if (t.fields.isNotEmpty()) TextButton({ values.putAll(t.defaults()); prefs.edit().remove(t.id).apply() }) { Text(stringResource(R.string.templates_example)) }
                if (t.category == "mine") TextButton(removed) { Text(stringResource(R.string.templates_remove)) }
                Spacer(Modifier.weight(1f))
                if (t.stretch != null) Text(stringResource(R.string.templates_grows), Modifier.padding(end = 8.dp), style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            error?.let { Text(it, Modifier.padding(horizontal = 16.dp), color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
            Preview(rows?.let { Imaging.preview(it, Printers.width) })
        }
        val first = t.fields.firstNotNullOfOrNull { f -> values[f.key]?.lineSequence()?.firstOrNull { it.isNotBlank() } }
        PrintBar(rows?.size) { n -> rows?.let { print(Job(listOfNotNull(t.name, first).joinToString(": "), it, Printers.width, Protocol.MODE_TEXT, n), t.id) } }
    }
}

@Composable
private fun HistoryTab(reprint: (HistoryItem) -> Unit) {
    val items by Printers.history.collectAsState()
    val fly = LocalFly.current
    if (items.isEmpty()) Text(stringResource(R.string.history_empty), Modifier.padding(24.dp), color = Color.Gray)
    LazyColumn(Modifier.fillMaxSize()) {
        items(items, key = { it.file.name }) { item ->
            val thumb = remember(item.file) { BitmapFactory.decodeFile(item.file.path)?.asImageBitmap() }
            var at by remember { mutableStateOf(Offset.Unspecified) }
            ListItem(
                leadingContent = { thumb?.let { Image(it, null, Modifier.size(56.dp).background(Color.White), contentScale = ContentScale.Fit) } },
                headlineContent = { Text(item.title, maxLines = 1) },
                supportingContent = { Text(DateFormat.getDateTimeInstance(DateFormat.SHORT, DateFormat.SHORT).format(Date(item.time))) },
                trailingContent = {
                    Row {
                        IconButton({ fly.from = at; reprint(item) }, Modifier.onGloballyPositioned { at = it.boundsInRoot().center }) {
                            Icon(Icons.Default.Print, stringResource(R.string.history_reprint))
                        }
                        IconButton({ Printers.deleteHistory(item) }) { Icon(Icons.Default.Delete, stringResource(R.string.history_delete)) }
                    }
                },
            )
        }
    }
}
