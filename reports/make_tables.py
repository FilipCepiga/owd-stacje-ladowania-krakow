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
        "ZeroPrzyrost": n(st[8]["kandydaci_z_zerowym_przyrostem_1500m"]),
        "ZeroPrzyrostRozb": n(st[8]["rozbudowy_z_zerowym_przyrostem_1500m"]),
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
    bb = m[(m["prog_m"] == 1500) & (m["P"] == 5)]
    for sc in SC:
        for E in ["30", "50", "brak"]:
            r = bb[(bb["scenariusz"] == sc) & (bb["budzet"].astype(str) == E)].iloc[0]
            rows.append(f"{SC[sc]} & {E} & {r.liczba_wybranych} & {n(r.nowo_objeci)} & {r.naklad_pkt} & "
                        f"{r.niezweryfikowane_C} & {pct(r.min_udzial_dzielnicy, 1)}\\\\")
    write("tab_budzet.tex", "\\begin{tabular}{llrrrrr}\\toprule\nscen. & limit nakładu & wybrane & nowo objęci & nakład & C & "
          "min. dzielnica\\\\\\midrule\n" + "\n".join(rows) + "\n\\bottomrule\\end{tabular}\n")

    # ---------------------------------------------------------------- wpływ energetyki: zmiany planu
    c = pd.read_csv(EX / "porownanie_energetyczne.csv")
    c = c[(c["prog_m"] == 1500) & (c["budzet"] == "brak")]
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
            names = "; ".join(esc(nm[x.split("[")[0]]) for x in str(r.wybrane).split(";") if x)
            rows.append(f"{SC[sc]} & {r.naklad_pkt} & {n(r.nowo_objeci)} & {pct(r.min_udzial_dzielnicy, 1)} & "
                        f"{r.niezweryfikowane_C} & {names}\\\\")
    write("tab_front.tex", "\\begin{tabularx}{\\textwidth}{lrrrrX}\\toprule\nscen. & nakład & nowo objęci & min. dzielnica & C & "
          "lokalizacje\\\\\\midrule\n" + "\n".join(rows) + "\n\\bottomrule\\end{tabularx}\n")

    # ---------------------------------------------------------------- weryfikacja
    rows = [f"{SC[r.scenariusz]} & {r.P} & {r.budzet} & {r.opcje} & {n(r.milp_pokrycie)} & {n(r.enum_pokrycie)} & "
            f"{r.milp_naklad} & {r.enum_naklad} & {'tak' if r.zgodne else 'NIE'}\\\\" for r in ver.itertuples()]
    write("tab_weryfikacja.tex", "\\begin{tabular}{lrrrrrrrl}\\toprule\nscen. & $P$ & limit & opcje & MILP & enum. & nakład MILP & "
          "nakład enum. & zgodne\\\\\\midrule\n" + "\n".join(rows) + "\n\\bottomrule\\end{tabular}\n")

    # ---------------------------------------------------------------- kandydaci (lista)
    cc = cands.merge(cards[["parking_id", "infrastruktura_typ"]], left_on="cand_id", right_on="parking_id", how="left")
    rows = [f"{esc(r.name)} & {esc(r.district)} & {esc(r.investment_type)} & {r.screening_class} & "
            f"{'' if pd.isna(r.capacity) else int(r.capacity)} & {esc(str(r.kind).split('(')[0].strip())}\\\\"
            for r in cc.itertuples()]
    write("tab_kandydaci.tex", "\\begin{longtable}{>{\\raggedright}p{5.4cm}>{\\raggedright}p{2.9cm}>{\\raggedright}p{2.1cm}lr>{\\raggedright\\arraybackslash}p{1.9cm}}\\toprule\nparking & dzielnica & typ & kl. & "
          "miejsca & źródło\\\\\\midrule\\endhead\n" + "\n".join(rows) + "\n\\bottomrule\\end{longtable}\n")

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
