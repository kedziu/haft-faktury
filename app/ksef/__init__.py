"""Integracja z KSeF 2.0.

  * fa3.build_fa3_xml()/validate() — XML FA(3) walidowany oficjalnym XSD (app/ksef/schema/, z SDK ksef2)
  * qr.verification_url()          — link weryfikacyjny / kod QR na wydruk
  * client.SdkGateway              — wysyłka przez oficjalne SDK ksef2 (token KSeF, sesja interaktywna)
  * services/ksef_sync.py          — kolejka, ponawianie, rozliczanie statusu, UPO
"""
