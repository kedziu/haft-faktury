package pl.vault.app

import android.annotation.SuppressLint
import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.Intent
import android.graphics.Color
import android.net.Uri
import android.os.Bundle
import android.os.SystemClock
import android.text.InputType
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.inputmethod.EditorInfo
import android.webkit.CookieManager
import android.webkit.RenderProcessGoneDetail
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.OnBackPressedCallback
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.content.FileProvider
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import kotlin.concurrent.thread

private const val ACTION_ADDRESS = "pl.vault.app.ADRES"

/** Vault z kontenera na pełnym ekranie. Wygląd i funkcje są po stronie serwera; tu jest tylko to, czego strona sama nie umie. */
class MainActivity : ComponentActivity() {
    private lateinit var root: FrameLayout
    private lateinit var web: WebView
    private var panel: View? = null          // ekran adresu albo błędu, przykrywa stronę
    private var failed = false               // ostatnie wczytanie strony się nie udało
    private var lastCrash = -60_000L
    private var fileCallback: ValueCallback<Array<Uri>>? = null

    private val prefs by lazy { getSharedPreferences("vault", MODE_PRIVATE) }
    private var address: String?
        get() = prefs.getString("address", null)
        set(v) = prefs.edit().putString("address", v).apply()

    private val pickFiles = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { r ->
        val clip = r.data?.clipData
        val uris = when {
            r.resultCode != Activity.RESULT_OK -> emptyList()
            clip != null -> List(clip.itemCount) { clip.getItemAt(it).uri }
            else -> listOfNotNull(r.data?.data)
        }
        fileCallback?.onReceiveValue(uris.toTypedArray()); fileCallback = null
    }

    private val back = object : OnBackPressedCallback(true) {
        override fun handleOnBackPressed() {
            if (panel != null && !failed && web.url != null) closePanel()
            else if (panel == null && web.canGoBack()) web.goBack()
            else moveTaskToBack(true)
        }
    }

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        enableEdgeToEdge(); window.isNavigationBarContrastEnforced = false // tło pasków rysuje root
        root = FrameLayout(this)
        web = createWeb()
        root.addView(web, MATCH_PARENT, MATCH_PARENT)
        ViewCompat.setOnApplyWindowInsetsListener(root) { v, i ->
            val b = i.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout() or WindowInsetsCompat.Type.ime())
            v.setPadding(b.left, b.top, b.right, b.bottom); WindowInsetsCompat.CONSUMED
        }
        setContentView(root)
        paintBars(getColor(R.color.panel))
        onBackPressedDispatcher.addCallback(this, back)

        val a = address
        if (a == null || intent.action == ACTION_ADDRESS) showAddress()
        if (a != null && (state == null || web.restoreState(state) == null)) web.loadUrl("$a/pulpit")
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        if (intent.action == ACTION_ADDRESS) showAddress()
    }

    override fun onSaveInstanceState(out: Bundle) { super.onSaveInstanceState(out); web.saveState(out) }
    override fun onPause() { super.onPause(); CookieManager.getInstance().flush() } // żeby logowanie przetrwało zamknięcie
    override fun onDestroy() { root.removeView(web); web.destroy(); super.onDestroy() }

    @SuppressLint("SetJavaScriptEnabled")
    private fun createWeb(): WebView = WebView(this).apply {
        settings.javaScriptEnabled = true
        settings.domStorageEnabled = true
        settings.allowFileAccess = false
        settings.allowContentAccess = false
        setBackgroundColor(getColor(R.color.panel))
        webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                if (isOwn(request.url.toString(), address.orEmpty())) return false
                openOutside(request.url); return true
            }
            override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
                if (request.isForMainFrame) { failed = true; showError(error.description.toString()) }
            }
            // system ubił silnik strony (np. brak pamięci w tle): bez tego Android zamknąłby całą aplikację
            override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
                val last = view.url?.takeIf { isOwn(it, address.orEmpty()) }
                root.removeView(view); view.destroy()
                web = createWeb().also { it.visibility = if (panel == null) View.VISIBLE else View.INVISIBLE }
                root.addView(web, 0, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
                val again = SystemClock.elapsedRealtime() - lastCrash < 60_000 // pada raz za razem: nie wczytujemy w kółko
                lastCrash = SystemClock.elapsedRealtime()
                if (again) { failed = true; showError("Silnik stron (Android System WebView) przestał działać.") }
                else address?.let { web.loadUrl(last ?: "$it/pulpit") }
                return true
            }
            override fun onPageFinished(view: WebView, url: String) {
                if (failed) return
                if (panel?.tag == "error") closePanel()
                matchBars()
            }
        }
        webChromeClient = object : WebChromeClient() {
            override fun onShowFileChooser(view: WebView, callback: ValueCallback<Array<Uri>>, params: FileChooserParams): Boolean {
                fileCallback?.onReceiveValue(null); fileCallback = callback
                val types = params.acceptTypes.filter { '/' in it }.toTypedArray()
                val pick = Intent(Intent.ACTION_GET_CONTENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*")
                    .putExtra(Intent.EXTRA_ALLOW_MULTIPLE, params.mode == FileChooserParams.MODE_OPEN_MULTIPLE)
                if (types.isNotEmpty()) pick.putExtra(Intent.EXTRA_MIME_TYPES, types)
                try { pickFiles.launch(pick) } catch (e: ActivityNotFoundException) {
                    fileCallback = null; callback.onReceiveValue(null); toast("Brak aplikacji do wyboru pliku.")
                }
                return true
            }
        }
        // PDF i XML z serwera: WebView ich nie pokazuje, więc pobieramy i otwieramy w aplikacji z telefonu
        setDownloadListener { url, _, disposition, mime, _ -> if (isOwn(url, address.orEmpty())) openFile(url, disposition, mime) }
    }

    private fun openOutside(uri: Uri) {
        if (uri.scheme !in setOf("http", "https", "mailto", "tel")) return
        try { startActivity(Intent(Intent.ACTION_VIEW, uri)) } catch (e: ActivityNotFoundException) { toast("Brak aplikacji, która otworzy ten link.") }
    }

    private fun openFile(url: String, disposition: String?, mime: String?) {
        toast("Pobieram plik…")
        val cookie = CookieManager.getInstance().getCookie(url)
        thread {
            val file = try {
                val dir = File(cacheDir, "pobrane").apply { deleteRecursively(); mkdirs() }
                val c = URL(url).openConnection() as HttpURLConnection
                c.instanceFollowRedirects = false; c.connectTimeout = 15_000; c.readTimeout = 60_000
                if (cookie != null) c.setRequestProperty("Cookie", cookie)
                try {
                    check(c.responseCode == 200) { "serwer odpowiedział ${c.responseCode}" }
                    File(dir, fileName(disposition, mime)).also { f -> c.inputStream.use { i -> f.outputStream().use { i.copyTo(it) } } }
                } finally { c.disconnect() }
            } catch (e: Exception) { runOnUiThread { toast("Nie udało się pobrać pliku: ${e.message}") }; return@thread }
            runOnUiThread { if (!isDestroyed) showFile(file, mime?.substringBefore(';') ?: "application/octet-stream") }
        }
    }

    private fun showFile(file: File, mime: String) {
        val uri = FileProvider.getUriForFile(this, "pl.vault.app.files", file)
        val view = Intent(Intent.ACTION_VIEW).setDataAndType(uri, mime).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        try { startActivity(view) } catch (e: ActivityNotFoundException) { // np. XML: zapis albo wysłanie
            val send = Intent(Intent.ACTION_SEND).setType(mime).putExtra(Intent.EXTRA_STREAM, uri).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            startActivity(Intent.createChooser(send, file.name))
        }
    }

    // --- paski systemowe w kolorze nagłówka strony (strona ma własny przełącznik motywu) ---
    private fun matchBars() = web.evaluateJavascript("getComputedStyle(document.documentElement).getPropertyValue('--panel').trim()") { v ->
        try { paintBars(Color.parseColor(v.trim('"').let { if (it.length == 4) "#" + it.drop(1).map { c -> "$c$c" }.joinToString("") else it })) } catch (e: IllegalArgumentException) { }
    }

    private fun paintBars(color: Int) {
        root.setBackgroundColor(color)
        val light = Color.luminance(color) > 0.5
        WindowCompat.getInsetsController(window, root).apply { isAppearanceLightStatusBars = light; isAppearanceLightNavigationBars = light }
    }

    // --- ekrany przykrywające stronę: adres serwera i brak połączenia ---
    private fun closePanel() { panel?.let(root::removeView); panel = null; web.visibility = View.VISIBLE; matchBars() }

    private fun dp(n: Int) = (n * resources.displayMetrics.density).toInt()

    private fun showPanel(tag: String, title: String, text: String, fill: LinearLayout.() -> Unit) {
        panel?.let(root::removeView)
        web.visibility = View.INVISIBLE
        paintBars(getColor(R.color.panel))
        val box = LinearLayout(this).apply {
            this.tag = tag; orientation = LinearLayout.VERTICAL; gravity = Gravity.CENTER_VERTICAL; setPadding(dp(24), dp(24), dp(24), dp(24))
            setBackgroundColor(getColor(R.color.panel)); isClickable = true
            addView(TextView(context).apply { this.text = title; textSize = 24f; setTextColor(getColor(R.color.ink)) })
            addView(TextView(context).apply { this.text = text; textSize = 15f; setTextColor(getColor(R.color.muted)); setPadding(0, dp(8), 0, dp(16)) })
            fill()
        }
        panel = box
        root.addView(box, MATCH_PARENT, MATCH_PARENT)
    }

    private fun LinearLayout.button(label: String, onClick: () -> Unit) =
        addView(Button(context).apply { text = label; isAllCaps = false; setOnClickListener { onClick() } }, MATCH_PARENT, WRAP_CONTENT)

    private fun showError(reason: String) = showPanel("error", "Brak połączenia z Vault", "Adres: $address\n$reason\n\nPoza domem sprawdź, czy działa VPN.") {
        button("Spróbuj ponownie") { failed = false; if (web.url != null) web.reload() else web.loadUrl("$address/pulpit") }
        button(getString(R.string.change_address)) { showAddress() }
    }

    private fun showAddress() = showPanel("address", "Adres Vault", "Ten sam adres, który otwierasz w przeglądarce.") {
        val input = EditText(context).apply {
            setText(address ?: DEFAULT_ADDRESS); setTextColor(getColor(R.color.ink)); isSingleLine = true
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI; imeOptions = EditorInfo.IME_ACTION_GO
        }
        fun save() {
            val a = normalizeAddress(input.text.toString())
            if (a == null) { input.error = "To nie wygląda na adres"; return }
            WindowCompat.getInsetsController(window, input).hide(WindowInsetsCompat.Type.ime())
            address = a; failed = false; closePanel(); web.loadUrl("$a/pulpit")
        }
        input.setOnEditorActionListener { _, _, _ -> save(); true }
        addView(input, MATCH_PARENT, WRAP_CONTENT)
        button("Połącz") { save() }
    }

    private fun toast(text: String) = Toast.makeText(this, text, Toast.LENGTH_SHORT).show()
}
