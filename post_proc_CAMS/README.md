# Postprocessing CAMS pre CMAQ

Tento adresár obsahuje samostatné postprocessingové nástroje pre PM2.5
a NMVOC:

1. `create_pm_speciation_geopackage.py` vytvorí GeoPackage s PM2.5 profilmi podľa štátu alebo morskej oblasti a kategórie GNFR.
2. `speciate_pm25_netcdf.py` použije GeoPackage na rozdelenie pôvodných emisií CAMS PM2.5 na päť nových inventárov: `PEC`, `POC`, `PSO4`, `PNA` a `PMOTHR`.
3. `create_nmvoc_cb6r3_profiles.py` prepočíta detailné CAMS NMVOC
   profily na emisné surrogate látky mechanizmu CMAQ
   `cb6r3_ae7_aq`.

Skripty nemenia pôvodný CAMS NetCDF. Nové NetCDF súbory sa zapisujú do odvodeného dátového adresára projektu.

## Prostredie a pracovný adresár

Všetky príkazy spúšťaj z koreňového adresára emPY:

```bash
cd /data/oko/dusan/emPY_v2
```

Používa sa existujúce Mamba prostredie `geo`:

```bash
mamba run -n geo python --version
```

Nie je potrebné inštalovať ďalšie balíky.

## 1. Vytvorenie GeoPackage

Základné spustenie:

```bash
mamba run -n geo python post_proc_CAMS/create_pm_speciation_geopackage.py
```

Predvolené vstupy a nastavenia:

- tabuľka profilov:
  `/data/oko/dusan/CAMS_DATA/emis_CAMS-REG-ANT_v8.1/cams_profiles/PM/CAMS-REG-v8_1_PM_speciation_fine.csv`;
- rok profilov: `2020`;
- geografický rozsah: zemepisná dĺžka `-29.95 až 59.95` a šírka `30.025 až 71.975`;
- vrstva GeoPackage: `pm_fine_2020`;
- výstup:
  `/data/oko/dusan/emPY_v2/data/cmaq_CAMS/CAMS-REG-v8_1_PM_speciation_fine_2020.gpkg`.

Skript používa hranice štátov Natural Earth, morské oblasti IHO a osobitnú geometriu Kaspického mora. Ak lokálne archívy hraníc neexistujú, pokúsi sa ich stiahnuť. Morské geometrie sú aproximáciou, pretože archív profilov CAMS neposkytuje vlastné priestorové masky morí.

Existujúci GeoPackage sa bez povolenia neprepíše. Ak ho chceš vedome vytvoriť znova:

```bash
mamba run -n geo python post_proc_CAMS/create_pm_speciation_geopackage.py --overwrite
```

Vlastný rok, vstup a výstup možno zadať napríklad takto:

```bash
mamba run -n geo python post_proc_CAMS/create_pm_speciation_geopackage.py \
  --year 2020 \
  --input-csv /cesta/k/CAMS-REG-v8_1_PM_speciation_fine.csv \
  --output /cesta/k/PM_speciation_2020.gpkg \
  --layer pm_fine_2020
```

Zoznam všetkých argumentov:

```bash
mamba run -n geo python post_proc_CAMS/create_pm_speciation_geopackage.py --help
```

## 2. Vytvorenie piatich NetCDF inventárov

Po vytvorení GeoPackage spusti:

```bash
mamba run -n geo python post_proc_CAMS/speciate_pm25_netcdf.py
```

Predvolený zdrojový súbor je:

```text
/data/oko/dusan/CAMS_DATA/emis_CAMS-REG-ANT_v8.1/CAMS-REG-ANT_EUR_0.05x0.1_anthro_pm2_5_v8.1_yearly/CAMS-REG-ANT_EUR_0.05x0.1_anthro_pm2_5_v8.1_yearly_2022.nc
```

Skript používa:

- GeoPackage `data/cmaq_CAMS/CAMS-REG-v8_1_PM_speciation_fine_2020.gpkg`;
- vrstvu `pm_fine_2020`;
- profily pre rok `2020`;
- staré numerické PM2.5 profily z `configurations_CAMS/spec_file.csv` iba ako náhradu pre bunky bez vhodného priestorového profilu.

Výsledky sa zapíšu pod:

```text
/data/oko/dusan/emPY_v2/data/cmaq_CAMS/CAMS-REG-ANT_v8.1_PM_speciated_2022/
```

Vznikne päť CAMS-štýlových adresárov a NetCDF súborov:

| Výstupná látka | Stĺpec v GeoPackage | Token v názve NetCDF |
|---|---|---|
| `PEC` | `EC_fine` | `pec` |
| `POC` | `OC_fine` | `poc` |
| `PSO4` | `SO4_fine` | `pso4` |
| `PNA` | `Na_fine` | `pna` |
| `PMOTHR` | `OthMin_fine` | `pmothr` |

Každý nový NetCDF zachová rozmery, súradnice, 12 sektorových premenných GNFR, dátový typ, kompresiu a jednotky pôvodného PM2.5 súboru. Premenná `SumAllSectors` sa pre každú novú látku vypočíta znova zo sektorových premenných.

Ak chceš použiť vlastné cesty:

```bash
mamba run -n geo python post_proc_CAMS/speciate_pm25_netcdf.py \
  --input /cesta/k/povodnemu_pm2_5_2022.nc \
  --profiles /cesta/k/PM_speciation_2020.gpkg \
  --profile-layer pm_fine_2020 \
  --profile-year 2020 \
  --fallback-spec-file /data/oko/dusan/emPY_v2/configurations_CAMS/spec_file.csv \
  --output-root /cesta/k/novym_vystupom
```

Existujúce odvodené NetCDF súbory sa bez povolenia neprepíšu. Na vedomé opakované vytvorenie predvolených výsledkov použi:

```bash
mamba run -n geo python post_proc_CAMS/speciate_pm25_netcdf.py --overwrite
```

Zoznam všetkých argumentov:

```bash
mamba run -n geo python post_proc_CAMS/speciate_pm25_netcdf.py --help
```

## Ako sa vyberá profil

Pre každú sektorovú premennú NetCDF je pevne určená kategória GNFR, napríklad `A_PublicPower → A` a `G_Shipping → G`. V bunke, pre ktorú existuje kombinácia `ISO3 + GNFR_Category` v GeoPackage, sa použije priestorový profil z GeoPackage.

Ak vhodná kombinácia neexistuje, použije sa starý numerický profil:

| GNFR | Numerický profil | GNFR | Numerický profil |
|---|---:|---|---:|
| A | 1 | G | 8 |
| B | 4 | H | 8 |
| C | 2 | I | 8 |
| D | 5 | J | 9 |
| E | 6 | K | 10 |
| F | 7 | L | 10 |

Týmto postupom sa nestratí PM2.5 v bunkách, ktoré nemajú vhodný polygón alebo profil. Skript pred použitím normalizuje validované podiely na súčet `1` a kontroluje zachovanie celkovej hmotnosti.

### Agregovaný profil kategórie F

Tabuľka CAMS obsahuje profily `F1`, `F2`, `F3` a `F4`, zatiaľ čo ročný emisný NetCDF obsahuje spoločnú premennú `F_RoadTransport`. Skript preto pre každý región vytvorí syntetický profil `F`: pre každú z piatich výstupných látok vypočíta medián hodnôt F1–F4 a výsledných päť hodnôt normalizuje na súčet `1`.

Výpočet sa ukončí s chybou, ak región s cestnými profilmi nemá kompletnú štvoricu F1–F4. Numerický profil `7` sa pre sektor `F_RoadTransport` použije iba v bunkách, ktoré nemajú zodpovedajúci región so syntetickým profilom F.

## Kontrola po výpočte

Skript po skončení vypíše pre každý sektor:

- použitú kategóriu GNFR;
- počet zodpovedajúcich profilov v GeoPackage;
- percento emisií, pri ktorých sa použil náhradný numerický profil;
- cesty ku všetkým piatim vytvoreným NetCDF súborom.

Pri chybe vstupných stĺpcov, duplicitnom priestorovom priradení, záporných emisiách alebo nezachovaní hmotnosti sa výpočet ukončí bez nahradenia existujúcich výsledkov.

## 3. Prepojenie CAMS NMVOC na CMAQ cb6r3_ae7_aq

Mapovanie jednotlivých látok je uložené v
`cams_nmvoc_to_cb6r3_ae7.csv`. Jeden CAMS kód môže vytvoriť viac
Carbon Bond surrogate látok. Napríklad 1-butén vytvorí jeden mol
`OLE` a dva moly `PAR` na mol 1-buténu.

Mapovanie rozlišuje:

- `exact`: explicitná látka mechanizmu;
- `rule`: priamo použité pravidlo EPA pre Carbon Bond;
- `group_assumption`: CAMS uvádza iba skupinu alebo priemernú látku,
  preto je predpoklad zapísaný v stĺpcoch `mapping_basis` a `note`;
- `unreactive`: nízko reaktívna skupina uložená iba diagnosticky ako
  `UNR`;
- `unresolved`: z názvu CAMS nie je možné spoľahlivo určiť chemickú
  štruktúru.

Vytvorenie profilov pre rok 2022:

```bash
mamba run -n geo python post_proc_CAMS/create_nmvoc_cb6r3_profiles.py \
  --year 2022
```

Predvolený výstup je:

```text
data/cmaq_CAMS/CAMS-REG-v8_1_NMVOC_cb6r3_ae7_profiles_2022.csv
```

Každý riadok výstupu zodpovedá kombinácii
`Year + ISO3 + GNFR_Category`. Stĺpce látok majú jednotku
`mol surrogate / g celkového NMVOC`. Teda pre emisný tok NMVOC
v gramoch za sekundu sa príslušný stĺpec priamo vynásobí týmto tokom
a výsledok je v moloch za sekundu.

Diagnostické stĺpce `*_source_mass_fraction` uvádzajú, aká časť
pôvodnej hmotnosti NMVOC patrí do jednotlivých tried istoty mapovania.
`UNR` sa štandardne do výstupu nezapisuje, pretože nejde o
transportovanú látku mechanizmu CMAQ `cb6r3_ae7_aq`. Pre audit ju možno
zahrnúť:

```bash
mamba run -n geo python post_proc_CAMS/create_nmvoc_cb6r3_profiles.py \
  --year 2022 \
  --include-unr \
  --output /cesta/k/profilom.csv
```

Existujúci výstup sa bez voľby `--overwrite` neprepíše. Kompletný
zoznam argumentov:

```bash
mamba run -n geo python post_proc_CAMS/create_nmvoc_cb6r3_profiles.py --help
```

### Dôležité obmedzenia NMVOC mapovania

- `BENZ` je názov emisnej látky v štandardnom súbore CMAQ DESID;
  CMAQ ho mapuje na modelovú látku `BENZENE`.
- `PACD` vzniká z vyšších a nešpecifikovaných kyselín podľa pravidla
  EPA S2S. Pred jeho použitím treba doplniť `PACD` do konfigurácie
  emPY a overiť príslušné pravidlo v CMAQ DESID.
- CAMS kód 931 (`other others`) nemá chemickú identitu potrebnú na
  mechanistické mapovanie. Zostáva ako `UNR` so stavom
  `unresolved`.
- Pri nešpecifikovaných alkénoch sa predpokladá rovnaký podiel
  terminálnych a vnútorných dvojitých väzieb. Ide o explicitne označený
  pracovný predpoklad.
- Molekulové hmotnosti kódov 311, 312 a 314 v zošite nezodpovedajú
  bežnej molekulovej hmotnosti C6H12. Skript zachováva hodnoty zo
  zdrojového zošita a upozornenie je uvedené v mapovacej tabuľke.
- Profily `F1` až `F4` zostávajú oddelené. Skript bez explicitnej
  požiadavky nevytvára spoločný profil `F_RoadTransport`.
- Tento krok vytvára kontrolovateľnú tabuľku koeficientov. Zatiaľ
  nevytvára nové NetCDF súbory a nie je automaticky zapojený do
  `speciate/run_spec.py`.
