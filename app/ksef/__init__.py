"""Integracja z KSeF 2.0 — faza 2.

Obecnie gotowe:
  * fa3.build_fa3_xml()  — generuje XML faktury w strukturze FA(3) z modelu Invoice (wersja robocza,
    do walidacji z oficjalnym XSD przed wysyłką produkcyjną)
  * qr.verification_url() — link weryfikacyjny KSeF (kod QR na wydruku)
  * client.KsefClient    — szkielet klienta API (do implementacji w fazie 2)
"""
