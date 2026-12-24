package pl.vault.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class AddressTest {
    @Test fun schemeDependsOnNetwork() {
        assertEquals("http://192.168.123.102:8000", normalizeAddress(" 192.168.123.102:8000 "))
        assertEquals("http://100.101.1.2:8000", normalizeAddress("100.101.1.2:8000"))
        assertEquals("http://invoice:8000", normalizeAddress("invoice:8000"))
        assertEquals("https://vault.example.pl", normalizeAddress("vault.example.pl"))
        assertEquals("https://8.8.8.8", normalizeAddress("8.8.8.8"))
    }

    @Test fun pathAndDefaultPortAreDropped() {
        assertEquals("https://vault.example.pl", normalizeAddress("https://Vault.example.pl:443/pulpit?x=1"))
        assertEquals("http://10.0.0.5", normalizeAddress("http://10.0.0.5:80/"))
    }

    @Test fun notAnAddress() {
        for (t in listOf("", "  ", "ala ma kota", "ftp://10.0.0.5", "javascript:alert(1)", "http://")) assertNull(t, normalizeAddress(t))
    }

    @Test fun onlyOwnServerStaysInside() {
        val a = "http://192.168.123.102:8000"
        assertTrue(isOwn("http://192.168.123.102:8000/invoices/3/pdf", a))
        assertFalse(isOwn("http://192.168.123.102:9000/", a))
        assertFalse(isOwn("https://drive.google.com/file/d/x", a))
        assertFalse(isOwn("http://192.168.123.102:8000@evil.example/", a))
        assertFalse(isOwn("about:blank", a))
    }

    @Test fun fileNames() {
        assertEquals("FV 67-2026.pdf", fileName("inline; filename=\"FV 67/2026.pdf\"", "application/pdf"))
        assertEquals("x.xml", fileName("attachment; filename=x.xml", "application/xml"))
        assertEquals("plik.pdf", fileName(null, "application/pdf"))
        assertEquals("-..-a.pdf", fileName("inline; filename=\"../../a.pdf\"", "application/pdf"))
    }
}
