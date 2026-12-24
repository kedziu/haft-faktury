# Vault na Androida

Mała aplikacja (`pl.vault.app`, Android 10+), która pokazuje Vault z kontenera na pełnym ekranie. Strony, wygląd i funkcje
są po stronie serwera, więc zmiana w kontenerze jest od razu widoczna w telefonie, bez nowej wersji aplikacji.

Aplikacja dokłada tylko to, czego strona w WebView sama nie umie:
- adres serwera (pierwsze uruchomienie; później przytrzymaj ikonę → „Zmień adres” albo z ekranu „Brak połączenia”),
- logowanie zapamiętane po zamknięciu (ciasteczko sesji kontenera, 14 dni od ostatniego użycia),
- PDF i XML z serwera: pobranie z ciasteczkiem i otwarcie w aplikacji z telefonu,
- wybór plików w „＋ Dodaj”; Dysk, arkusze i TradingView otwierają się poza aplikacją,
- przycisk wstecz, ekran braku połączenia, paski systemowe w kolorze motywu strony.

Adres bez `http://` dostaje `http` w sieci prywatnej i Tailscale, a `https` poza nią. Ruch bez szyfrowania jest dozwolony,
bo kontener w domu działa po `http`; poza domem łącz się przez VPN albo adres `https`.

## Budowanie

Wymaga JDK 17+, Gradle 8.13+ i Android SDK (`platforms;android-36`, `build-tools;36.0.0`), `ANDROID_HOME` wskazuje SDK.

```bash
cd android
gradle :app:testReleaseUnitTest :app:assembleRelease   # app/build/outputs/apk/release/app-release.apk
```

Podpis: `android/key.properties` (`file=…/vault.jks`, `password=…`) poza repo. Każda wersja musi mieć ten sam klucz,
inaczej telefon nie przyjmie jej jako aktualizacji. Nowa wersja = większy `versionCode` w `app/build.gradle.kts`.
Serwer jej nie używa: `deploy/install.sh` pomija ten folder.
