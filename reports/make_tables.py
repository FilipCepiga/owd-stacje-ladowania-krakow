"""Generuje tabele i makra LaTeX z eksportów eksperymentów (bez ręcznego przepisywania liczb).

Użycie: python reports/make_tables.py   (po: python -m ev_krakow experiments [--config demo])
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "reports/exports/real"
EXD = ROOT / "reports/exports/demo"
OUT = ROOT / "reports/tex/generated"
OUT.mkdir(parents=True, exist_ok=True)

SC = {"S0_ignoruj": "S0", "S1_naklad": "S1", "S2_limit_niezweryfikowanych": "S2", "S3_tylko_udokumentowane": "S3"}


def n(v, d=0):
    s = f"{v:,.{d}f}".replace(",", "\\,").replace(".", "{,}")
    return s


def pct(v, d=1):
    return n(100 * v, d) + "\\%"


def esc(s: str) -> str:
    return (str(s).replace("\\", "\\textbackslash{}").replace("&", "\\&").replace("%", "\\%").replace("_", "\\_")
            .replace("#", "\\#").replace("„", ",,").replace("”", "''"))


def write(name: str, body: str) -> None:
    (OUT / name).write_text(body, encoding="utf-8")


def main() -> None:
    man = json.loads((ROOT / "data/processed/real/manifest.json").read_text(encoding="utf-8"))
    st = {e["etap"]: e["liczebnosci"] for e in man["etapy"]}
    g = pd.read_csv(EX / "wyniki_siatka.csv")
    m = g[g["metoda"] == "MILP leksykograficzny"]
    summ = json.loads((EX / "podsumowanie.json").read_text(encoding="utf-8"))
    cands = pd.read_parquet(ROOT / "data/processed/real/candidates.parquet")
    cards = pd.read_csv(ROOT / "data/processed/real/screening_cards.csv")
    gpz_meta = json.loads((ROOT / "data/raw/tauron/gpz_malopolskie_odbiorcy_2026.json").read_text(encoding="utf-8"))
    gpz = pd.json_normalize(gpz_meta["matches"])
    gpz_k = gpz[gpz["group_name"].isin(["Kraków 1", "Kraków 2"])]
    mc = pd.read_csv(EX / "porownanie_mcda.csv")
    ex = pd.read_csv(EX / "eksperci_wrazliwosc.csv")
    import geopandas as gpd
    bdot_t = gpd.read_file(ROOT / "data/raw/bdot10k/Krakow_EV.gpkg", layer="transformatory")
    bdot_l = gpd.read_file(ROOT / "data/raw/bdot10k/Krakow_EV.gpkg", layer="linie")
    en_man = json.loads((ROOT / "data/raw/energy/manifest.json").read_text(encoding="utf-8"))["zrodla"]

    # ---------------------------------------------------------------- makra
    mac = {
        "Ludnosc": n(st[5]["ludnosc_w_obszarze"]),
        "Komorki": n(st[3]["komorki_w_Krakowie(centroid)"]),
        "KomorkiGraniczne": n(st[3]["komorki_graniczne_z_centroidem_poza"]),
        "LudnoscGraniczna": n(st[3]["ludnosc_komorek_granicznych_poza"]),
        "KomorkiNaGranicyDzielnic": n(st[5]["komorki_na_granicy_dzielnic"]),
        "KomorkiNieprzypiete": n(st[6]["komorki_nieprzypiete"]),
        "LudnoscNieprzypieta": n(st[6]["ludnosc_komorek_nieprzypietych"]),
        "WezlyGrafu": n(st[6]["wezly"]), "WezlyGlowne": n(st[6]["wezly_w_glownej_skladowej"]),
        "DlugoscSieci": n(st[6]["dlugosc_sieci_km"]), "SkladoweSS": n(st[6]["skladowe_silnie_spojne"]),
        "OSMStacje": n(st[4]["osm_charging_w_prostokacie"]), "StacjeBazowe": n(st[4]["stacje_w_obszarze_z_buforem"]),
        "BIPdodane": n(st[4]["bip_dodane_jako_osobne_lokalizacje"]),
        "BIPdopasowane": n(st[4]["bip_dopasowane_do_istniejacych"]),
        "StacjeRazem": n(st[4]["stacje_w_obszarze_z_buforem"] + st[4]["bip_dodane_jako_osobne_lokalizacje"]),
        "StacjeZnanePunkty": n(st[4]["stacje_z_znana_liczba_punktow"]), "SumaPunktow": n(st[4]["suma_znanych_punktow"]),
        "Kandydaci": n(len(cands)), "KandydaciPR": n(st[4]["kandydaci_PR"]), "KandydaciOSM": n(st[4]["osm_wybrane"]),
        "KandydaciRozbudowa": n(st[4]["kandydaci_rozbudowa"]),
        "OSMParkingi": n(st[4]["osm_parkingi_w_Krakowie"]), "OSMPoDostepie": n(st[4]["osm_po_filtrze_dostepu"]),
        "OSMPoWielkosci": n(st[4]["osm_po_filtrze_wielkosci"]),
        "KlasaA": n((cards["screening_class"] == "A").sum()), "KlasaB": n((cards["screening_class"] == "B").sum()),
        "KlasaC": n((cards["screening_class"] == "C").sum()),
        "ParyStacje": n(st[7]["pary_komorka_stacja"]), "ParyKandydaci": n(st[7]["pary_komorka_kandydat"]),
        "PokrycieBazJeden": pct(st[8]["pokrycie_bazowe_1000m"]), "PokrycieBazPoltora": pct(st[8]["pokrycie_bazowe_1500m"]),
        "PokrycieBazDwa": pct(st[8]["pokrycie_bazowe_2000m"]),
        "PokrycieBazTrzy": pct(st[8]["pokrycie_bazowe_3000m"]), "PokrycieBazPiec": pct(st[8]["pokrycie_bazowe_5000m"]),
        "ZeroPrzyrost": n(st[8]["kandydaci_z_zerowym_przyrostem_3000m"]),
        "ZeroPrzyrostRozb": n(st[8]["rozbudowy_z_zerowym_przyrostem_3000m"]),
        "StacjeDC": n(st[4]["stacje_DC_w_obszarze"]),
        "GPZMalopolska": n(len(gpz)), "GPZZero": n(int((gpz["value_mw"] <= 0).sum())),
        "GPZKrakow": n(len(gpz_k)), "GPZKrakowZero": n(int((gpz_k["value_mw"] <= 0).sum())),
        "GPZDataPobrania": gpz_meta["retrieved_utc"][:10],
        "KandydaciGPZZero": n(int(cards["gpz_bez_wolnej_mocy"].fillna(False).astype(bool).sum())),
        "MCDAPlany": n(summ["mcda_planow"]), "MCDAZdominowane": n(summ["mcda_zdominowanych"]),
        "MCDAMediana": n(summ["mcda_mediana_przewagi_milp_proc"], 1) + "\\%",
        "MCDAMax": n(mc["przewaga_milp_proc"].max(), 1) + "\\%",
        "TauEkspertow": n(mc.loc[mc["prog_m"] == 3000, "tau_ekspertow_srednia"].median(), 2),
        "EkspPlanJakGrupa": n(int(ex["plan_jak_grupa"].sum())), "EkspKonfiguracje": n(len(ex)),
        "OSMEnergiaObiekty": n(en_man["osm_overpass"]["obiekty"]),
        "OSMEnergiaStacje": n(en_man["osm_overpass"]["wg_typu"].get("substation", 0)),
        "OSMEnergiaData": en_man["osm_overpass"]["pobrano_utc"][:10],
        "GESUTObiekty": n(en_man["gesut"]["obiekty"]), "GESUTParkingi": n(en_man["gesut"]["parkingi_z_odpowiedzia"]),
        "GESUTOkno": n(en_man["gesut"]["okno_m"]), "GESUTCzas": n(en_man["gesut"]["czas_s"], 0),
        "KlasaBGESUT": n(int((cards["infrastruktura_typ"] == "przewód SN (GESUT)").sum())),
        "KlasaBBDOT": n(int(cards["infrastruktura_typ"].str.contains("BDOT10k").sum())),
        "BDOTTrafo": n(len(bdot_t)), "BDOTLinieSN": n(int((bdot_l["klasa"] == "SN").sum())),
        "MedianaDistSN": n(cards["dist_sn_m"].median(), 0),
        "PrzebiegiSiatki": n(summ["liczba_przebiegow_siatki"]), "PunktyFrontu": n(summ["punkty_frontu"]),
        "PrzebiegiEps": n(summ["przebiegi_epsilon"]), "CzasCalkowity": n(summ["czas_calkowity_s"], 1),
        "CzasMax": n(g["czas_s"].max(), 3), "DataEksperymentu": summ["wykonano"][:10],
    }
    gg = g.pivot_table(index=["prog_m", "scenariusz", "P", "budzet"], columns="metoda", values="nowo_objeci")
    mac["ZachlannyGorszy"] = n(int((gg["MILP jednocelowy"] - gg["zachłanny"] > 0).sum()))
    mac["KonfiguracjeSiatki"] = n(len(gg))
    ms = g.pivot_table(index=["prog_m", "scenariusz", "P", "budzet"], columns="metoda", values="min_udzial_dzielnicy")
    mac["LeksLepszyZ"] = n(int(((ms["MILP leksykograficzny"] - ms["MILP jednocelowy"]) > 1e-9).sum()))
    ver = pd.read_csv(EX / "weryfikacja_enumeracja.csv")
    mac["EnumZgodne"] = f"{int(ver['zgodne'].sum())}/{len(ver)}"
    write("makra.tex", "\n".join(f"\\newcommand{{\\w{k}}}{{{v}}}" for k, v in mac.items()) + "\n")

    # ---------------------------------------------------------------- tabela wyników (bez limitu nakładu)
    rows = []
    b = m[m["budzet"] == "brak"]
    for R in sorted(b["prog_m"].unique()):
        base = b[b["prog_m"] == R]["pokrycie_bazowe"].iloc[0]
        rows.append(f"\\midrule\\multicolumn{{8}}{{l}}{{\\textbf{{Próg {n(R / 1000, 1 if R % 1000 else 0)} km}} – "
                    f"sieć bazowa: {pct(base)} mieszkańców}}\\\\")
        for P in sorted(b["P"].unique()):
            for sc in SC:
                r = b[(b["prog_m"] == R) & (b["P"] == P) & (b["scenariusz"] == sc)].iloc[0]
                rows.append(f"{P} & {SC[sc]} & {n(r.nowo_objeci)} & {pct(r.pokrycie_calkowite, 2)} & "
                            f"{pct(r.min_udzial_dzielnicy, 1)} & {r.naklad_pkt} & {r.niezweryfikowane_C} & {r.rozbudowy}\\\\")
    write("tab_wyniki.tex", "\\begin{tabular}{rlrrrrrr}\\toprule\n$P$ & scen. & nowo objęci & pokrycie & min. dzielnica & "
          "nakład & C & rozb.\\\\\n" + "\n".join(rows) + "\n\\bottomrule\\end{tabular}\n")

    # ---------------------------------------------------------------- budżet
    rows = []
    bb = m[(m["prog_m"] == 3000) & (m["P"] == 5)]
    for sc in SC:
        for E in ["60", "100", "brak"]:
            r = bb[(bb["scenariusz"] == sc) & (bb["budzet"].astype(str) == E)].iloc[0]
            rows.append(f"{SC[sc]} & {E} & {r.liczba_wybranych} & {n(r.nowo_objeci)} & {r.naklad_pkt} & "
                        f"{r.niezweryfikowane_C} & {pct(r.min_udzial_dzielnicy, 1)}\\\\")
    write("tab_budzet.tex", "\\begin{tabular}{llrrrrr}\\toprule\nscen. & limit nakładu & wybrane & nowo objęci & nakład & C & "
          "min. dzielnica\\\\\\midrule\n" + "\n".join(rows) + "\n\\bottomrule\\end{tabular}\n")

    # ---------------------------------------------------------------- wpływ energetyki: zmiany planu
    c = pd.read_csv(EX / "porownanie_energetyczne.csv")
    c = c[(c["prog_m"] == 3000) & (c["budzet"] == "brak")]
    nm = cands.set_index("cand_id")["name"]
    rows = []
    for _, r in c.iterrows():
        if r["scenariusz"] == "S0_ignoruj":
            continue
        rem = "; ".join(esc(nm[i]) for i in str(r["usuniete_vs_S0"]).split(";") if i and i != "nan") or "–"
        add = "; ".join(esc(nm[i]) for i in str(r["dodane_vs_S0"]).split(";") if i and i != "nan") or "–"
        rows.append(f"{r['P']} & {SC[r['scenariusz']]} & {n(r['roznica_vs_S0'])} & {rem} & {add}\\\\")
    write("tab_energ.tex", "\\begin{tabularx}{\\textwidth}{rlrXX}\\toprule\n$P$ & scen. & $\\Delta$ objętych vs S0 & usunięte "
          "względem S0 & dodane względem S0\\\\\\midrule\n" + "\n".join(rows) + "\n\\bottomrule\\end{tabularx}\n")

    # ---------------------------------------------------------------- częstotliwość
    f = pd.read_csv(EX / "czestotliwosc_wyboru.csv").head(12)
    rows = [f"{esc(r.nazwa)} & {esc(r.dzielnica)} & {esc(r.typ_inwestycji)} & {r.klasa} & {r.liczba_wyborow} & "
            f"{pct(r.udzial_przebiegow, 0)}\\\\" for r in f.itertuples()]
    write("tab_czestosc.tex", "\\begin{tabularx}{\\textwidth}{Xlllrr}\\toprule\nparking & dzielnica & typ & klasa & wybory & "
          "udział\\\\\\midrule\n" + "\n".join(rows) + "\n\\bottomrule\\end{tabularx}\n")

    # ---------------------------------------------------------------- dzielnice
    d = pd.read_csv(EX / "pokrycie_dzielnic.csv")
    d0 = d[(d["scenariusz"] == "S0_ignoruj") & (d["P"] == 5)].set_index("dzielnica")
    d2 = d[(d["scenariusz"] == "S2_limit_niezweryfikowanych") & (d["P"] == 5)].set_index("dzielnica")
    d3 = d[(d["scenariusz"] == "S3_tylko_udokumentowane") & (d["P"] == 5)].set_index("dzielnica")
    rows = [f"{esc(k)} & {n(d0.loc[k, 'ludnosc'])} & {pct(d0.loc[k, 'udzial_bazowy'])} & {pct(d0.loc[k, 'udzial_po'])} & "
            f"{pct(d2.loc[k, 'udzial_po'])} & {pct(d3.loc[k, 'udzial_po'])}\\\\"
            for k in d0.sort_values("udzial_bazowy").index]
    write("tab_dzielnice.tex", "\\begin{tabular}{lrrrrr}\\toprule\ndzielnica & ludność & baza & S0, $P{=}5$ & S2, $P{=}5$ & "
          "S3, $P{=}5$\\\\\\midrule\n" + "\n".join(rows) + "\n\\bottomrule\\end{tabular}\n")

    # ---------------------------------------------------------------- front S1
    fr = pd.read_csv(EX / "front_pareto.csv")
    rows = []
    for sc in ["S1_naklad", "S3_tylko_udokumentowane"]:
        for r in fr[fr["scenariusz"] == sc].itertuples():
            names = "; ".join(esc(nm[x.split("[")[0]]) for x in str(r.wybrane).split(";") if x and x != "nan") or "(brak inwestycji)"
            rows.append(f"{SC[sc]} & {r.naklad_pkt} & {n(r.nowo_objeci)} & {pct(r.min_udzial_dzielnicy, 1)} & "
                        f"{r.niezweryfikowane_C} & {names}\\\\")
    write("tab_front.tex", "\\begin{longtable}{lrrrr>{\\raggedright\\arraybackslash}p{8.4cm}}\n"
          "\\caption{Front (S1 i~S3), $R=3$\\,km, $P\\le5$. Wynik dla przebadanej siatki $(E,\\tau)$.}\\label{tab:front}\\\\\n"
          "\\toprule\nscen. & nakład & nowo objęci & min. dzielnica & C & lokalizacje\\\\\\midrule\\endfirsthead\n"
          "\\toprule\nscen. & nakład & nowo objęci & min. dzielnica & C & lokalizacje\\\\\\midrule\\endhead\n"
          + "\n".join(rows) + "\n\\bottomrule\\end{longtable}\n")

    # ---------------------------------------------------------------- weryfikacja
    rows = [f"{SC[r.scenariusz]} & {r.P} & {r.budzet} & {r.opcje} & {n(r.milp_pokrycie)} & {n(r.enum_pokrycie)} & "
            f"{r.milp_naklad} & {r.enum_naklad} & {'tak' if r.zgodne else 'NIE'}\\\\" for r in ver.itertuples()]
    write("tab_weryfikacja.tex", "\\begin{tabular}{lrrrrrrrl}\\toprule\nscen. & $P$ & limit & opcje & MILP & enum. & nakład MILP & "
          "nakład enum. & zgodne\\\\\\midrule\n" + "\n".join(rows) + "\n\\bottomrule\\end{tabular}\n")

    # ---------------------------------------------------------------- kandydaci (lista)
    cc = cands.merge(cards[["parking_id", "infrastruktura_typ", "gpz_nazwa", "gpz_wolna_moc_sn_mw"]],
                     left_on="cand_id", right_on="parking_id", how="left")
    rows = [f"{esc(r.name)} & {esc(r.district)} & {esc(r.investment_type)} & {r.screening_class} & "
            f"{'' if pd.isna(r.capacity) else int(r.capacity)} & {esc(str(r.gpz_nazwa).split('(')[0].strip())} & "
            f"{n(r.gpz_wolna_moc_sn_mw, 0 if float(r.gpz_wolna_moc_sn_mw).is_integer() else 1)}\\\\"
            for r in cc.itertuples()]
    write("tab_kandydaci.tex", "\\begin{longtable}{>{\\raggedright}p{4.6cm}>{\\raggedright}p{2.6cm}>{\\raggedright}p{1.9cm}lr>{\\raggedright}p{2.2cm}r}\\toprule\nparking & dzielnica & typ & kl. & "
          "miejsca & GPZ & MW\\\\\\midrule\\endhead\n" + "\n".join(rows) + "\n\\bottomrule\\end{longtable}\n")

    # ---------------------------------------------------------------- GPZ przypisane kandydatom
    gg2 = cards.groupby(["gpz_nazwa", "gpz_wolna_moc_sn_mw"]).agg(
        k=("parking_id", "size"), b=("screening_class", lambda x: int((x == "B").sum())),
        dmin=("gpz_odleglosc_m", "min"), dmax=("gpz_odleglosc_m", "max")).reset_index()
    gg2 = gg2.sort_values(["gpz_wolna_moc_sn_mw", "gpz_nazwa"])
    rows = [f"{esc(r.gpz_nazwa)} & {n(r.gpz_wolna_moc_sn_mw, 0)} & {r.k} & {r.b} & {n(r.dmin / 1000, 1)}–{n(r.dmax / 1000, 1)}\\\\"
            for r in gg2.itertuples()]
    write("tab_gpz.tex", "\\begin{tabular}{lrrrr}\\toprule\nGPZ (TAURON) & wolna moc SN [MW] & kand. & kl.~B & odl. [km]"
          "\\\\\\midrule\n" + "\n".join(rows) + "\n\\bottomrule\\end{tabular}\n")

    # ---------------------------------------------------------------- ELECTRE III / RSM (grupa) a MILP (3 km)
    METH = ["ELECTRE III", "RSM"]
    rows = []
    for sc in ["S1_naklad", "S3_tylko_udokumentowane"]:
        rows.append(f"\\midrule\\multicolumn{{6}}{{l}}{{\\textbf{{{SC[sc]}}}}}\\\\")
        for P in range(1, 7):
            tt = mc[(mc["prog_m"] == 3000) & (mc["scenariusz"] == sc) & (mc["P"] == P)].set_index("metoda")
            r0 = tt.iloc[0]
            cells = []
            for meth in METH:
                rr = tt.loc[meth]
                mark = f"+{n(rr.przewaga_milp_proc, 1)}\\%" if rr.zdominowany else "nzd."
                cells.append(f"{n(rr.nowo_objeci)} ({pct(rr.min_udzial, 1)}) & {mark}")
            rows.append(f"{P} & {n(r0.milp_lex_nowo_objeci)} ({pct(r0.milp_lex_min_udzial, 1)}) & " + " & ".join(cells) + "\\\\")
    write("tab_mcda.tex", "\\begin{tabular}{rrrrrr}\\toprule\n$P$ & MILP leks. & ELECTRE III & dominacja & RSM & dominacja\\\\\n"
          + "\n".join(rows) + "\n\\bottomrule\\end{tabular}\n")

    # rok przyłączenia (prognoza GPZ TAURON)
    yd = pd.read_csv(EX / "wrazliwosc_rok_gpz.csv", comment="#")
    rows = []
    for y in sorted(yd["rok"].unique()):
        d = yd[yd["rok"] == y]
        cells = []
        for sc in ["S1_naklad", "S3_tylko_udokumentowane"]:
            rr = d[(d["scenariusz"] == sc) & (d["P"] == 5)].iloc[0]
            cells.append(f"{n(rr.nowo_objeci)} & {rr.wybrane_C}")
        r0 = d.iloc[0]
        rows.append(f"{y} & {r0.klasa_B} & {r0.klasa_C} & " + " & ".join(cells) + "\\\\")
    write("tab_rok_gpz.tex", "\\begin{tabular}{rrrrrrr}\\toprule\n& & & \\multicolumn{2}{c}{S1, $P=5$} & \\multicolumn{2}{c}{S3, $P=5$}\\\\\n"
          "rok & kl.~B & kl.~C & nowo obj. & w~tym C & nowo obj. & w~tym C\\\\\\midrule\n" + "\n".join(rows)
          + "\n\\bottomrule\\end{tabular}\n")

    # wrażliwość na skład grupy ekspertów (3 km, P = 3)
    rows = []
    for sc in ["S1_naklad", "S3_tylko_udokumentowane"]:
        rows.append(f"\\midrule\\multicolumn{{7}}{{l}}{{\\textbf{{{SC[sc]}}}}}\\\\")
        d = ex[ex["scenariusz"] == sc]
        for sk in d["sklad"].unique():
            cells = []
            for meth in METH:
                rr = d[(d["sklad"] == sk) & (d["metoda"] == meth)].iloc[0]
                cells.append(f"{n(rr.nowo_objeci)} & {rr.naklad_pkt} & {'=' if rr.plan_jak_grupa else 'inny'}")
            rows.append(f"{esc(sk)} & " + " & ".join(cells) + "\\\\")
    write("tab_eksperci.tex", "\\begin{tabular}{lrrlrrl}\\toprule\n& \\multicolumn{3}{c}{ELECTRE III} & \\multicolumn{3}{c}{RSM}\\\\\n"
          "skład grupy & nowo obj. & nakład & plan & nowo obj. & nakład & plan\\\\\n" + "\n".join(rows)
          + "\n\\bottomrule\\end{tabular}\n")

    # podsumowanie dominacji dla wszystkich progów
    mcd = mc.assign(pd_=mc["przewaga_milp_proc"].where(mc["zdominowany"].astype(bool)))
    agg = mcd.groupby(["prog_m", "metoda"]).agg(nn=("zdominowany", "size"), d=("zdominowany", "sum"),
                                                 med=("pd_", "median"), mx=("przewaga_milp_proc", "max")).reset_index()
    rows = [f"{n(r.prog_m / 1000, 1 if r.prog_m % 1000 else 0)} km & {r.metoda} & {int(r.d)}/{r.nn} & {n(r.med, 1)}\\% & {n(r.mx, 1)}\\%\\\\"
            for r in agg.itertuples()]
    write("tab_mcda_zbiorczo.tex", "\\begin{tabular}{llrrr}\\toprule\npróg & metoda & zdominowane & mediana przewagi & maks.\\\\\\midrule\n"
          + "\n".join(rows) + "\n\\bottomrule\\end{tabular}\n")

    # ---------------------------------------------------------------- DEMO: wariant mocy
    v = EXD / "wrazliwosc_wariant_mocy.csv"
    if v.exists():
        vd = pd.read_csv(v)
        vd = vd[vd["scenariusz"] == "S1_naklad"]
        rows = [f"{r.wariant} & {r.P} & {r.opcje_dopuszczalne} & {n(r.nowo_objeci)} & {r.naklad_pkt}\\\\" for r in vd.itertuples()]
        write("tab_demo_wariant.tex", "\\begin{tabular}{lrrrr}\\toprule\nwariant & $P$ & opcje dopuszczalne & nowo objęci & "
              "nakład\\\\\\midrule\n" + "\n".join(rows) + "\n\\bottomrule\\end{tabular}\n")
    print("Zapisano:", sorted(p.name for p in OUT.glob("*.tex")))


if __name__ == "__main__":
    main()
