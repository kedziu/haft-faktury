"""Szczegolowe opisy wskaznikow na podstawie transkrypcji lekcji (kursu Architekt Kapitalu).

Struktura: pid -> {"what", "meaning", "use", "effects": [..], "levels": [{"t", "c"}], "note"}
Teksty to streszczenie tego, co prowadzacy mowi w lekcjach; wszystko, co jest moim zalozeniem
lub rozszerzeniem, jest oznaczone w polu "note".
"""

G, Y, O, R, B, P, M = "#4CAF50", "#FDD835", "#FF9800", "#F23645", "#2962FF", "#9C27B0", "#787B86"

_SCAN_LEVELS = [
    {"t": "PODWÓJNE DOŁADOWANIE (zielone tło): Fed kupuje (WALCL ↑), rząd wydaje (TGA ↓). Idealne warunki dla hossy.", "c": G},
    {"t": "CICHE WSPARCIE (niebieskie): Fed neutralny, ale TGA spada i płynność przechodzi do rezerw.", "c": B},
    {"t": "PUSTY PRZEBIEG (pomarańczowe): Fed drukuje, ale rząd przechwytuje środki do TGA jeszcze szybciej.", "c": O},
    {"t": "ROZBIEŻNOŚĆ (fioletowe): Fed dostarcza płynność, TGA bez zmian. Rynek zależny od Fed.", "c": P},
    {"t": "ZATORY HYDRAULICZNE (żółte): Fed zabiera, rząd oddaje. Wysoka zmienność, brak jasnego trendu.", "c": Y},
    {"t": "WIELKIE ODKURZANIE (czerwone): Fed wyciąga gotówkę (WALCL ↓) i TGA rośnie. Najgorszy możliwy układ niedźwiedzi.", "c": R},
    {"t": "BRAK JASNEGO KIERUNKU (szare): siły się znoszą; w lekcji tak opisano stan z czasu nagrania.", "c": M},
]

_SCAN_COMMON = {
    "what": "Skaner zestawia trzy wielkości z bilansu systemu: WALCL (bilans Fed – czy Fed „pompuje”, czy „wysysa wodę z basenu”), "
            "TGA (konto rządu w Fed – czy skarb państwa wpuszcza pieniądze do gospodarki, czy je zabiera) oraz WRESBAL (rezerwy banków – "
            "„paliwo”, które banki mogą wrzucić na rynek). Z kierunku WALCL i TGA w oknie 13 tygodni składa gotowy scenariusz płynności.",
    "meaning": "Płynność systemowa jest paliwem rynków. Gdy bilans Fed rośnie, a TGA spada, rezerwy rosną i na rynku przybywa pieniądza; "
               "gdy jest odwrotnie, rynek traci paliwo. Rząd (TGA) ma największe bezpośrednie przełożenie na gospodarkę, Fed – na system bankowy.",
    "use": "To „duża strefa popytowa” z lekcji 1: wiemy, w jakim środowisku płynności jesteśmy, ale informacje zbieramy dopiero w tej strefie "
           "(w analizie technicznej). Wskaźnik nie przewiduje jutra – pokazuje tło. Prowadzący pokazuje też, że trzeba zerknąć pod "
           "powierzchnię (rezerwy, TGA), a nie tylko na wykres bilansu.",
    "effects": [
        "WALCL ↑ i TGA ↓ → rezerwy rosną → więcej paliwa dla akcji, kredytu i ryzykownych aktywów.",
        "WALCL ↓ i TGA ↑ → podwójne wysysanie płynności; prowadzący nazywa to najgorszym scenariuszem niedźwiedzim.",
        "Ważne jest okno analizy: najlepiej 13 tygodni (ok. kwartał), bo mniej więcej co kwartał pojawiają się większe akcje płynnościowe.",
        "Skala ruchu ma znaczenie: delikatny wzrost (jak w czasie lekcji) to nie to samo co wielkie drukowanie z 2020 r.",
    ],
    "levels": _SCAN_LEVELS,
}

DESC = {
    "scanner": dict(_SCAN_COMMON, note="Wersja 1 odwzorowuje skrypt z lekcji 1: jeden próg neutralności 0,1% bilansu Fed sprzed okna dla obu serii. "
                                       "Oś Y to mld USD; kolor tła to scenariusz na dany tydzień."),
    "scanner_v2": dict(_SCAN_COMMON, note="Wersja 2: osobne progi neutralności (0,1%) dla Fed i TGA oraz dodatkowe scenariusze „Dodruk częściowo pochłaniany” "
                                           "i „Odpływ z TGA / z Fed”. Tło i opis w etykiecie to scenariusz bieżącego tygodnia."),
    "effr_iorb": {
        "what": "Różnica IORB − EFFR w punktach bazowych. IORB to stopa, którą Fed płaci bankom za rezerwy, EFFR – średnia stopa, po jakiej banki "
                "pożyczają sobie rezerwy. Gdy rezerw jest dużo, EFFR jest wyraźnie poniżej IORB; im bliżej siebie, tym mniej „luzu” w systemie.",
        "meaning": "Bank nie pożyczy rezerw taniej, niż sam dostaje od Fed. Jeśli EFFR zbliża się do IORB, banki nie mają nadwyżek i zaczynają płacić "
                   "tyle, co Fed płaci za zostawienie gotówki. To wczesny sygnał, że rezerwy robią się „na styk”.",
        "use": "Z lekcji 7: jeden z indeksów pokazujących, czy płynność w systemie jest bezpieczna. Czytamy go razem z WRESBAL i SOFR vs EFFR; "
               "prowadzący zwraca uwagę, że liczy się dynamika, nie pojedynczy odczyt.",
        "effects": [
            "Zbliżanie się do zera → rezerwy niewystarczające → ryzyko turbulencji na rynku repo i interwencji Fed (jak jesienią 2019).",
            "Gdy rezerw wystarcza, rynek ma spokój i wyższą skłonność do ryzyka.",
        ],
        "levels": [
            {"t": "≥ 7 bp – super (system luźny)", "c": G},
            {"t": "4–7 bp – jeszcze okej", "c": Y},
            {"t": "2–4 bp – wystarczająco, ale wąsko", "c": O},
            {"t": "< 2 bp – alarmująco; ≤ 0 – krytyczne (stopy się zrównały)", "c": R},
        ],
        "note": "Poziomy 7/4/2/0 bp to skala prowadzącego z lekcji 7, nie standard rynkowy. W transkrypcji luka 1–2 bp nie ma osobnej nazwy – zaliczyłem ją do alarmu.",
    },
    "effr_iorb_script": {
        "what": "Dokładna kopia skryptu z lekcji 7: spread (IORB − EFFR) w bp, linia zmienia kolor wg dwóch progów.",
        "meaning": "To samo zjawisko co panel „EFFR vs IORB”, ale na progach ze skryptu (10 i 5 bp) zamiast skali z wypowiedzi prowadzącego (7/4/2/0).",
        "use": "Szybki sygnał kolorem: limonkowy – bezpiecznie, pomarańczowy – uwaga, czerwony – poniżej progu alarmowego.",
        "effects": ["Czerwony odczyt = rezerwy zbliżają się do niedoboru, co historycznie poprzedza napięcia płynnościowe i działania Fed."],
        "levels": [{"t": "≥ 10 bp – bezpieczny (limonkowy)", "c": "#00E676"},
                   {"t": "5–10 bp – pomarańczowy (pośredni)", "c": O},
                   {"t": "< 5 bp – alarmowy (czerwony)", "c": R},
                   {"t": "0 – zrównanie IORB i EFFR", "c": M}],
        "note": "Progi 10 i 5 bp są ze skryptu; w transkrypcji prowadzący mówi o innej skali, stąd dwa panele.",
    },
    "sofr_effr": {
        "what": "Spread SOFR − EFFR (słupki) oraz odległość do sufitu SRF (niebieska linia). SOFR to stawka pożyczek pod zastaw obligacji (repo), "
                "EFFR – pożyczek niezabezpieczonych między bankami, SRF – awaryjne okienko Fed (Standing Repo Facility), z którego korzystają uprawnione instytucje.",
        "meaning": "Pożyczka pod zastaw obligacji jest bezpieczniejsza, więc w normalnych warunkach SOFR trzyma się blisko EFFR lub niżej. "
                   "Gdy SOFR ucieka w górę i dotyka EFFR lub go przebija, w systemie brakuje gotówki. Fed ma wtedy „automat z gotówką” (SRF) po górnej granicy stopy.",
        "use": "Wczesne ostrzeżenie przed napięciem w sektorze międzyinstytucjonalnym. Z lekcji 2: wskaźnik zaświeca się zanim będzie interwencja Fed, "
               "a takie zachowanie często poprzedza większą zmienność lub kryzys płynnościowy. W zarządzaniu ryzykiem to sygnał, że warto uwzględnić większą zmienność.",
        "effects": [
            "Okres 2021–2023: słupki poniżej zera – dużo gotówki (rewers repo pełne), tanie pieniądze.",
            "Od 2024: coraz częściej przy zerze i powyżej – wysychanie rewersów repo i rezerw, turbulencje; potem Fed zmienia kurs (zakup krótkich obligacji, luzowanie).",
            "Niebieska linia spadająca poniżej zera = SOFR przekracza sufit SRF, interwencja Fed jest bliska lub już trwa. Im wyżej, tym banki bezpieczniejsze.",
        ],
        "levels": [{"t": "SOFR − EFFR < −0,05 p.p. – zielony (luz)", "c": G},
                   {"t": "−0,05 do 0 – pomarańczowy (SOFR zbliża się do EFFR)", "c": O},
                   {"t": "> 0 – czerwony, tło czerwone (SOFR powyżej EFFR, brak gotówki)", "c": R},
                   {"t": "Niebieska linia < 0 – SOFR powyżej sufitu SRF, interwencja Fed", "c": B}],
        "note": "Progi kolorów odwzorowują skrypt z lekcji 2. W lekcji 6 prowadzący dodaje, że spadek SOFR sam w sobie nie jest problemem – problemem jest SOFR rosnący ponad FFR.",
    },
    "repo_regime": {
        "what": "Dzienny wolumen SOFR (ile gotówki przepływa codziennie przez rynek repo, ok. 3 bln USD) wraz z kosztem finansowania SOFR − EFFR. "
                "Pokazuje „pieniądz widmo” – płynność tworzoną na papierach (obligacje, MBS), czyli shadow banking.",
        "meaning": "Duża część płynności świata nie pochodzi z bilansu Fed, tylko z łańcuszków repo opartych na papierze. Rosnący wolumen to więcej papieru, "
                   "większe dźwignie funduszy i więcej pozycji dealerów; spadający – mniej dźwigni i mniej aktywności.",
        "use": "Kluczowe pytanie z lekcji 6: czy spadek wolumenu jest chwilowym spadkiem aktywności, czy początkiem problemu z płynnością. "
               "Spadek jest okej, gdy SOFR nie przekracza FFR (a rezerwy i WALCL rosną). Problem, gdy SOFR zbliża się do FFR i go przebija – "
               "zabezpieczenia są wtedy finansowane niechętnie, a zdobycie gotówki drożeje.",
        "effects": [
            "Rośnie wolumen i koszt pozostaje niski → zdrowa ekspansja shadow bankingu, sprzyja rynkom ryzykownym.",
            "Rośnie wolumen, ale SOFR drożeje względem EFFR → ekspansja z napięciem.",
            "Spada wolumen z napięciem w cenie → delewarowanie / stres systemu: fundusze zamykają pozycje, ceny aktywów są zagrożone.",
        ],
        "levels": [{"t": "ZDROWA EKSPANSJA (zielone): wolumen rośnie, koszt niski", "c": G},
                   {"t": "EKSPANSJA Z NAPIĘCIEM (żółte)", "c": Y},
                   {"t": "MNIEJSZA AKTYWNOŚĆ (szare)", "c": M},
                   {"t": "DELEWAROWANIE (pomarańczowe)", "c": O},
                   {"t": "STRES SYSTEMU (czerwone)", "c": R}],
        "note": "W lekcji 6 nie było skryptu; reżimy zbudowałem z opisu. Progi (5 bp „napięcia”, −3% „spada”, ≤ −10% razem z napięciem = stres) to moje założenia.",
    },
    "curve": {
        "what": "Różnica rentowności 10-latek i 2-latek USA (10Y − 2Y), czyli krzywa rentowności, wraz z oceną stanu w 4 fazach i średnią SMA 60.",
        "meaning": "Dwulatki to oczekiwania wobec Fed (stóp w krótkim terminie), dziesięciolatki to oczekiwania wobec gospodarki, inflacji i stóp w długim terminie. "
                   "Krzywa normalna (10Y > 2Y) oznacza zdrowy wzrost; krzywa odwrócona (2Y > 10Y) oznacza zbyt wysokie stopy krótkoterminowe i ryzyko spowolnienia.",
        "use": "Z lekcji 5: „prorok z papierowych kwitów” – rentowności wyceniają przyszłość przed danymi makro. Ważniejszy niż sam kierunek jest tempo zbliżania się do zera "
               "i punkty skrajne. Krzywa razem z Fed i innymi wskaźnikami umacnia przekonanie, że w średnim terminie coś się wydarzy.",
        "effects": [
            "Spłaszczanie krzywej przed kryzysem jest historycznie widoczne (m.in. przed 2020 r.) – spowolnienie.",
            "Zbliżanie się do zera → rośnie ryzyko recesji; zejście poniżej zera → sytuacja krytyczna, krótkie obligacje mają wyższe oczekiwania niż dziesięcioletnie.",
            "Interpretacja dotyczy wykresów dziennych.",
        ],
        "levels": [{"t": "≥ 0 – krzywa normalna", "c": G}, {"t": "0 – granica odwrócenia (krytyczne zero)", "c": M},
                   {"t": "< 0 – krzywa odwrócona, krytyczne", "c": R}],
        "note": "Cztery stany i SMA 60 pochodzą ze skryptu „Krzywa Rentowności USA – Interpretacja”; z transkrypcji wynika głównie znaczenie zera i spowolnienie widoczne od początku roku.",
    },
    "macro_pro": {
        "what": "Indeks otoczenia makro: z-score Russella 2000 − z-score dolara DXY + z-score krzywej rentowności (okno 252, wygładzenie EMA 20), z podziałem na 5 stanów.",
        "meaning": "Łączy trzy rzeczy: kondycję szerokiego rynku małych spółek (Russell), siłę dolara (silny dolar zaciska płynność) i krzywą rentowności (oczekiwania co do gospodarki).",
        "use": "Z lekcji 5: czytamy go na wykresach dziennych (na tygodniowych przeliczałby się z 5 lat i pokazywał błędnie). Głębsze problemy zawsze zaczynają się wcześniej – "
               "pomarańczowe pole bywało widoczne przed dużymi spadkami (np. przed covidem, w 2022 r.). „Faza przejściowa” znaczy: albo wrócimy do zielonego, albo wjedziemy w czerwony.",
        "effects": [
            "Sygnał spadkowy na indeksie pojawia się z wyprzedzeniem – dni, tygodnie przed korektą giełdy.",
            "Wzrost napędzany „gorącym pieniądzem” (np. AI) bez fundamentu wskazuje, że rynek wzrostu może nie być zdrowy – tak ocenia to prowadzący.",
        ],
        "levels": [{"t": "≥ 2 – silny wzrost gospodarczy", "c": G}, {"t": "1 do 2 – wzrost wspierany płynnością", "c": "#00E676"},
                   {"t": "−1 do 1 – faza przejściowa (neutralnie 0)", "c": Y}, {"t": "−2 do −1 – zacieśnianie finansowe", "c": O},
                   {"t": "< −2 – ryzyko recesji", "c": R}],
        "note": "Wartości progów i wzór są ze skryptu z lekcji 5.",
    },
    "move": {
        "what": "MOVE Index – indeks zmienności rynku obligacji skarbowych USA (odpowiednik VIX dla obligacji).",
        "meaning": "Obligacje (rentowności) są zabezpieczeniem na rynku repo, leżą w bilansach banków, funduszy emerytalnych i ubezpieczeniowych. "
                   "Problemem nie jest to, gdzie są rentowności, tylko jaka jest ich dynamika – gwałtowne ruchy rozregulowują cały system, bo „wszystko jest na tym postawione”.",
        "use": "Z lekcji 7: sprawdzamy, czy rynek obligacji jest spokojny. Podczas paniki płynności gotówka jest królem, papier się sprzedaje, rentowności rosną. "
               "Wejście MOVE w niepokój lub panikę zmusza banki i instytucje do ograniczania ryzyka.",
        "effects": [
            "Wysoki MOVE → zaostrzenie warunków finansowych, delewarowanie, presja na akcje i kredyt.",
            "Niski MOVE → rentowności mogą spokojnie rosnąć lub spadać, brak ryzyka dla systemu.",
        ],
        "levels": [{"t": "> 150 – kryzys", "c": R}, {"t": "118 – panika", "c": "#880E4F"}, {"t": "100 – wyraźny niepokój", "c": O},
                   {"t": "< 79 – wszystko okej", "c": G}],
        "note": "Poziomy to własne wyliczenie prowadzącego względem zachowania giełdy, nie oficjalna skala.",
    },
    "gt_macro": {
        "what": "Zbiorczy wskaźnik presji na Fed: NFCI (warunki finansowe), HYG/IEF i LQD/IEF (apetyt na ryzyko kredytowe), DXY, MOVE + rentowność 2Y, VIX i 10Y, "
                "ważone 20/20/15/10/10/10/10/5. Wynik 0–100 (GT Macro Score), EMA 10/30, przyspieszenie, dywergencja oraz prawdopodobieństwo wymuszonego pivotu Fed.",
        "meaning": "Fed idzie za rynkiem, nie odwrotnie. Rynek wycenia decyzję z wyprzedzeniem, więc po decyzji nie patrzymy, co robi rynek – on już wycenił. "
                   "Ważny jest nie sam ruch stóp, ale zmiana narracji w statementach i minutkach Fed.",
        "use": "Z lekcji 8: wskaźnik „czy jest presja na Fed”. Presja powyżej 50 jest wysoka; 60–70 oznacza, że rynek odjechał, a Fed został w tyle. "
               "Prawdopodobieństwo pivotu ma sens, gdy i presja, i szansa są powyżej 50. Dwulatki odzwierciedlają oczekiwania wobec Fed. Pozwala złapać zmianę wyceny zanim Fed cokolwiek zrobi.",
        "effects": [
            "Wysoki wynik: napięte warunki finansowe, mocny dolar, szerokie spready – Fed bliżej obniżek lub dostarczania płynności.",
            "Niska presja: normalny cykl, bez paniki; w skrypcie „BEARISH” oznacza, że presja na Fed maleje.",
            "Fazy: Liquidity Expansion, Normal, Early/Late Tightening, Financial Stress, Pivot Risk.",
        ],
        "levels": [{"t": "80–100 – strefa wysokiej presji (czerwona)", "c": R}, {"t": "60 – podwyższona", "c": O},
                   {"t": "40 – umiarkowana", "c": G}, {"t": "0–20 – strefa luźnych warunków (zielona)", "c": "#089981"},
                   {"t": "Wynik > 50 – wzrost presji; pivot rzeczywiście możliwy tylko gdy i prawdopodobieństwo > 50", "c": M}],
        "note": "Wagi i progi są autorskie (prowadzącego). Wartości NFCI i MOVE pobieram z FRED/Yahoo, co może dawać drobne różnice względem TradingView.",
    },
    "multiplier": {
        "what": "Tempo zmian (ROC 12 mies.) mnożnika pieniężnego, czyli M2 podzielonego przez bazę monetarną.",
        "meaning": "Baza monetarna (rezerwy + gotówka) to pieniądz systemowy tworzony przez Fed; M2 to głównie pieniądz bankowy tworzony przez kredyt. "
                   "Mnożnik pokazuje, czy banki transmitują rezerwy do gospodarki jako kredyt.",
        "use": "Z lekcji 3: odczytujemy przyspieszenie lub spowolnienie transmisji kredytu. Wzrost = banki tworzą więcej pieniądza bankowego względem systemowego. "
               "W 2008–2009 Fed zalał system rezerwami, a mnożnik gwałtownie spadł; banki zaczęły przekazywać kredyt dopiero po maju 2009. "
               "Przy spadających rezerwach i silnym kredycie (2015–2016) powstało ryzyko kryzysu repo z 2019 r.",
        "effects": [
            "Dodatni ROC (zielony) → szybsza transmisja kredytu, więcej pieniądza w obiegu, ryzyko inflacji.",
            "Ujemny ROC (czerwony) → spowolnienie transmisji, mniej kredytu.",
            "Spadek mnożnika przy niskich rezerwach to ostrzeżenie dla płynności.",
        ],
        "levels": [{"t": "> 0 – akceleracja transmisji kredytu", "c": G}, {"t": "0 – linia zero", "c": M},
                   {"t": "< 0 – spowolnienie", "c": R}],
        "note": "Prowadzący wspomina także relację rezerw i gotówki do M2; używam M2SL i BOGMBASE z FRED.",
    },
    "hp_index": {
        "what": "Indeks wyprzedzający dla inflacji: ROC 12 z M2 (0,35), Nasdaq-100 (0,25), DXY (−0,20), rentowności 10Y (0,10) i Core PCE (0,10); EMA 5. Cienka linia = czuły, gruba = wygładzony trend.",
        "meaning": "Nie pokazuje dzisiejszej inflacji (od tego jest CPI, „gorączka”), tylko czy system finansowy zaczyna pompować przyszłą inflację, "
                   "czyli czy płynność wraca i czy rynek dyskontuje ożywienie lub spowolnienie.",
        "use": "Z lekcji 3: wyprzedza CPI. W 2021 i 2023 dołki wskaźnika pojawiały się, gdy inflacja konsumencka jeszcze rosła, a rynek już dyskontował ochłodzenie. "
               "Cienka linia przebijająca grubą sygnalizuje możliwe odwrócenie trendu. Prowadzący użył go do sprzedaży Bitcoina w lipcu 2021 i do potwierdzenia dołków w 2020 r.",
        "effects": [
            "Wzrost indeksu → rynek dyskontuje wyższą inflację i ożywienie.",
            "Spadek → rynek dyskontuje spowolnienie i chłodzenie inflacji, zanim to pokaże CPI.",
            "Inflacja trwa miesiącami (kwartał, pół roku, nawet 18 miesięcy), więc wczesny sygnał daje przewagę.",
        ],
        "levels": [{"t": "0 – linia neutralna (niebieska)", "c": B}],
        "note": "Wykres tygodniowy to moje założenie (skrypt nie podaje interwału). Wagi pochodzą ze skryptu. Konsumenta, PKB i stopy trzeba oceniać obok – wskaźnik nie zastępuje szerszego obrazu.",
    },
    "eurodollar": {
        "what": "Eurodollar Liquidity Stress Index: znormalizowane tempo zmian (ROC 20) DXY, spreadu HY i SOFR, zsumowane i wygładzone EMA 5.",
        "meaning": "Eurodolar to dolar ulokowany poza USA; ogromny rynek kredytu dolarowego tworzony przez banki całego świata, poza kontrolą Fed. "
                   "Dolar to „krew systemu”: handel, surowce, energia i długi są rozliczane w dolarach, a zapotrzebowanie rośnie wraz z PKB świata. Alternatywy (euro, juan, won, złoto) nie istnieją na tę skalę.",
        "use": "Z lekcji 4: sprawdzamy, czy łatwo zdobyć dolara. Wskaźnik pokrywa się z kryzysem repo 2019 i z okresem inflacji oraz wysokich stóp 2021–2022, "
               "a także z korektami po nich. Daleko do alarmu, dopóki jest poniżej zera i poniżej progu 2.",
        "effects": [
            "Wzrost > 0 (czerwony) → niedobór dolarów, stres w systemie eurodolarowym, ryzyko korekt i zmienności.",
            "Wybicie wysoko ponad zero i tło czerwone (> 2) → alarm: świat panicznie potrzebuje dolarów.",
            "Poniżej zera (zielony) → dolary łatwo dostępne.",
        ],
        "levels": [{"t": "> 2 – alarm, czerwone tło", "c": R}, {"t": "0 – linia neutralna", "c": M}, {"t": "< 0 – zielony, płynność dolara dostępna", "c": G}],
        "note": "Wzór i próg tła (2) są ze skryptu; interpretacja progów jest z lekcji w skrócie. Dane od 2019 r., jak w lekcji.",
    },
    "credit_destr": {
        "what": "Wskaźnik „Tempo niszczenia kredytu i popytu na USD”: średnia znormalizowanych (0–100) wartości spreadu HY i DXY, wygładzona sygnałem EMA 9 (pomarańczowa linia).",
        "meaning": "Dane o tempie niszczenia kredytu są niedostępne (Bloomberg, BlackRock, płatne), więc prowadzący użył „z przymrużeniem oka” spreadu obligacji rządowych względem korporacyjnych (śmieciowych) i dolara. "
                   "Kredyt niszczony oznacza mniej nowych kredytów i zamykanie starych, czyli wymazywanie pieniądza z gospodarki.",
        "use": "Z lekcji 4: niebieska linia powyżej pomarańczowej = tempo niszczenia kredytu przyspiesza, dolar drożeje, rynek odczuwa głód dolarów; przecięcie w dół = „jest okej”. "
               "Poziomy skrajne często są punktami zwrotnymi. Przydaje się do potwierdzeń walutowych i wczesnych sygnałów risk-on / risk-off oraz do zarządzania ryzykiem, "
               "np. strefy podażowe przy ekspansji dolara.",
        "effects": [
            "80 i wyżej (czerwona strefa) → ekstremalny stres, kredyt niszczony szybko, ucieczka do dolara; po takim skrajnym odczycie spodziewamy się odwrotu i spadku dolara.",
            "20 i niżej (zielona) → dolar mocno tanieje, spready spadają, kredyt płynie szerokim strumieniem – możliwe odbicie dolara, a stąd korekta na rynku.",
            "Wskaźnik informacyjny – bez zaglądania w fundamenty płynnościowe.",
        ],
        "levels": [{"t": "≥ 80 – strefa krytyczna (destrukcja kredytu), tło czerwone", "c": R},
                   {"t": "przecięcie linii sygnałowej w górę – głód dolarów", "c": B},
                   {"t": "≤ 20 – strefa luzu kredytowego", "c": G}],
        "note": "Poziomy 80 i 20 są wprost z lekcji i skryptu. „Tempo niszczenia kredytu” to przybliżenie, jak sam zaznacza prowadzący.",
    },
    "carry": {
        "what": "Carry Trade & Unwind Monitor: trend USDJPY (SMA 20 vs 50: ±40), pęd (ROC 14 ×10, w ±40) i VIX (<15: +20, >20: −20); wynik od −100 do +100.",
        "meaning": "Carry trade: fundusze (np. z USA) pożyczają tanie jeny (stopa BoJ ok. 1%), sprzedają je za dolary i kupują aktywa w USA (obligacje, akcje, kredyt). "
                   "Zysk daje różnica oprocentowania (np. 1% vs 3,5%) plus osłabiający się jen. To „największy dostawca taniego kapitału na świecie”. "
                   "Bank Japonii bywa „świętą krową” – jego mechanizm został skopiowany przez Fed w QE z 2008 r.",
        "use": "Z lekcji 9: sprawdzamy środowisko do carry trade na wykresach tygodniowych – różnica stóp Japonia–USA, kurs jena i oczekiwania rynku (rentowności JP2Y ok. 1,5%). "
               "Wskaźnik dodaje kontekst do stref popytowych: wartości skrajne (−100 w strefie popytowej) dają dodatkowe paliwo, ale w skrajnościach wpływ jest mniejszy – "
               "na +100 bywały korekty. Gdy nie ma środowiska carry, nie ma też dodatkowego wsparcia.",
        "effects": [
            "Carry aktywny: większy popyt na obligacje USA (niższe rentowności), akcje (wyższe wyceny), dolar zależy od fazy cyklu; surowce.",
            "Unwind (Bank Japonii podnosi stopy lub jen się umacnia): koszt pożyczki rośnie, fundusze sprzedają aktywa w USA, płynność ucieka, ceny aktywów spadają – tąpnięcia na spółkach i indeksach.",
            "Pozostałe banki: EBC patrzymy jak na Fed (stopy, luz); Chiny – czy rząd odpala programy kredytowe (popyt na stal, miedź, ropę).",
        ],
        "levels": [{"t": "> 50 – silny carry trade (zielone tło)", "c": G}, {"t": "> 30 – status „CARRY TRADE AKTYWNY”", "c": G},
                   {"t": "−30 … 30 – neutralny / konsolidacja", "c": O}, {"t": "< −30 – status „UNWIND”", "c": R},
                   {"t": "< −50 – ryzyko unwindu (czerwone tło)", "c": R}],
        "note": "USDJPY z Yahoo (JPY=X), VIX z Yahoo. W lekcji nie ma dodatkowych progów liczbowych; ±20 (kolor linii) i ±30 (status) pochodzą ze skryptu.",
    },
}
