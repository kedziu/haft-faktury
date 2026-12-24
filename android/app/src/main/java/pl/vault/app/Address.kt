package pl.vault.app

import java.net.URI

const val DEFAULT_ADDRESS = "http://192.168.123.102:8000"

/** Adresy, które nie wychodzą do internetu: sieć domowa, Tailscale (100.64.0.0/10), nazwy lokalne. */
fun isPrivateHost(host: String): Boolean {
    if ('.' !in host || host.endsWith(".local") || host.endsWith(".lan")) return true
    val p = host.split('.').map { it.toIntOrNull() ?: return false }
    if (p.size != 4) return false
    return p[0] == 10 || p[0] == 127 || (p[0] == 192 && p[1] == 168) || (p[0] == 172 && p[1] in 16..31) || (p[0] == 100 && p[1] in 64..127)
}

/** Wpisany adres → „schemat://host[:port]” albo null, gdy to nie jest adres. Bez schematu: http w sieci prywatnej, https poza nią. */
fun normalizeAddress(text: String): String? {
    val t = text.trim()
    if (t.isEmpty()) return null
    val hasScheme = "://" in t
    val uri = try { URI(if (hasScheme) t else "x://$t") } catch (e: Exception) { return null }
    val host = uri.host?.lowercase() ?: return null
    val scheme = if (hasScheme) uri.scheme.lowercase() else if (isPrivateHost(host)) "http" else "https"
    if (scheme != "http" && scheme != "https") return null
    val port = uri.port.takeIf { it != -1 && it != if (scheme == "http") 80 else 443 }
    return "$scheme://$host" + (port?.let { ":$it" } ?: "")
}

/** Czy strona należy do serwera Vault. Wszystko inne (Dysk, arkusze, TradingView) otwieramy poza aplikacją. */
fun isOwn(url: String, address: String): Boolean = "://" in url && normalizeAddress(url) == address

/** Nazwa pliku z nagłówka Content-Disposition (inline albo attachment), bez ścieżek i znaków niedozwolonych. */
fun fileName(disposition: String?, mime: String?): String {
    val ext = when (mime?.substringBefore(';')?.trim()) { "application/pdf" -> ".pdf"; "application/xml", "text/xml" -> ".xml"; else -> "" }
    val raw = Regex("filename=\"([^\"]+)\"").find(disposition.orEmpty())?.groupValues?.get(1)
        ?: Regex("filename=([^;\\s]+)").find(disposition.orEmpty())?.groupValues?.get(1) ?: "plik$ext"
    return raw.replace(Regex("[\\\\/:*?\"<>|\\p{Cntrl}]"), "-").trimStart('.', ' ').take(120).ifBlank { "plik$ext" }
}
